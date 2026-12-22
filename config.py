"""config.json (plain, edit it in any editor) + encrypted test point files (test_points_1p.enc, ...).

config.json is NOT encrypted. The test point .enc files are encrypted: the software opens
them WITHOUT any password, the password is only needed to open them by hand
(python config.py view test_points_1p.enc).

How: each file holds one random data key, stored twice - wrapped with a built-in app key
(used by the software) and wrapped with a key derived from the password (PBKDF2-SHA256,
used for manual opening). When the software saves a file it keeps the password wrap as is.

Command line (run from this folder):
    python config.py encrypt                  encrypt the test point .json files listed in config.json into .enc files,
                                              set the password (plain copies -> config_backup_plain/)
    python config.py view <file>              ask the password, print the decrypted file
    python config.py edit <file>              ask the password, open the file in an editor, encrypt it again when you save and close
    python config.py decrypt <file> <out>     ask the password, write the decrypted file to <out>
    python config.py change-password          set a new password on every file

NOTE: the app key is inside this file, so this protects against casual opening only,
not against someone who has this source code.
"""
import base64
import getpass
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

# Folder of the tool's files (config.json, *.enc, assets, Log, Reports). As a PyInstaller .exe, __file__ points into
# the temporary _MEIxxxx folder, so the folder of the .exe itself is used.
BASE_DIR = (os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False)
            else os.path.dirname(os.path.abspath(__file__)))
MAIN_CONFIG = "config.json"       # plain (not encrypted) - benches, COM ports, limits, test point file names
BACKUP_DIR = "config_backup_plain"
ITERATIONS = 600_000
MIN_PASSWORD = 8

# key the software uses to open the files by itself (no password prompt)
_APP_KEY = base64.urlsafe_b64encode(hashlib.sha256(b"Polaris Grids Dial Test Tool config key v2").digest())


class ConfigError(Exception):
    pass


class WrongPassword(ConfigError):
    pass


class NotEncrypted(ConfigError):
    pass


def _path(name):
    return name if os.path.isabs(name) else os.path.join(BASE_DIR, name)


def _is_plain(name):
    """.json files are plain text, everything else (.enc) is encrypted."""
    return name.lower().endswith(".json")


def _load_plain(name):
    with open(_path(name), "rb") as f:
        return json.loads(f.read().decode("utf-8"))


def _save_plain(name, data):
    path = _path(name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def _pw_fernet(password, salt):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS)
    return Fernet(base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8"))))


def _b64(b):
    return base64.b64encode(b).decode("ascii")


def _unb64(s):
    return base64.b64decode(s.encode("ascii"))


# ------------------------------------------------------------------ container
def _make_container(raw, password, data_key=None):
    data_key = data_key or Fernet.generate_key()
    salt = os.urandom(16)
    return {"v": 2, "salt": _b64(salt),
            "pw_wrap": _pw_fernet(password, salt).encrypt(data_key).decode("ascii"),
            "app_wrap": Fernet(_APP_KEY).encrypt(data_key).decode("ascii"),
            "data": Fernet(data_key).encrypt(raw).decode("ascii")}


def _read_container(name):
    with open(_path(name), "rb") as f:
        blob = f.read()
    try:
        c = json.loads(blob.decode("utf-8"))
    except ValueError:
        raise NotEncrypted(f"{name} is not encrypted - run: python config.py encrypt") from None
    if not (isinstance(c, dict) and c.get("v") == 2):
        raise NotEncrypted(f"{name} is not encrypted - run: python config.py encrypt")
    return c


def _write_container(name, c):
    path = _path(name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(c, f)
    os.replace(tmp, path)


def _data_key_app(c):
    try:
        return Fernet(_APP_KEY).decrypt(c["app_wrap"].encode("ascii"))
    except InvalidToken:
        raise ConfigError("config file was not created for this software") from None


def _data_key_pw(c, password):
    try:
        return _pw_fernet(password, _unb64(c["salt"])).decrypt(c["pw_wrap"].encode("ascii"))
    except InvalidToken:
        raise WrongPassword("wrong password") from None


def _decrypt_data(c, data_key):
    try:
        return json.loads(Fernet(data_key).decrypt(c["data"].encode("ascii")).decode("utf-8"))
    except InvalidToken:
        raise ConfigError("config file is damaged or was modified") from None


# ------------------------------------------------------------------ used by the software (no password)
def load_json(name):
    if _is_plain(name):
        return _load_plain(name)
    c = _read_container(name)
    return _decrypt_data(c, _data_key_app(c))


def save_json(name, data):
    """Plain .json: written as is. .enc: re-encrypted with the same data key, so the password keeps working."""
    if _is_plain(name):
        _save_plain(name, data)
        return
    c = _read_container(name)
    key = _data_key_app(c)
    c["data"] = Fernet(key).encrypt(json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")).decode("ascii")
    _write_container(name, c)


# ------------------------------------------------------------------ manual access (password)
def open_with_password(name, password):
    if _is_plain(name):                                  # plain file - no password
        return _load_plain(name)
    c = _read_container(name)
    return _decrypt_data(c, _data_key_pw(c, password))


def config_files():
    """The encrypted test point files listed in config.json."""
    cfg = load_json(MAIN_CONFIG)
    return [n for n in cfg.get("test_points", {}).values() if not _is_plain(n)]


def _enc_name(name):
    return os.path.splitext(name)[0] + ".enc"


def encrypt_files(password):
    """Encrypts the test point .json files listed in config.json into .enc files.
    Plain copies go to BACKUP_DIR, the plain files are removed, and config.json is changed to list the .enc files.
    config.json itself stays plain."""
    cfg = _load_plain(MAIN_CONFIG)
    listed = cfg.get("test_points", {})
    plain = [n for n in listed.values() if _is_plain(n)]
    if not plain:
        raise ConfigError("nothing to encrypt - config.json lists no test point .json files")
    for name in plain:                                   # validate everything before touching anything
        _load_plain(name)
    backup = _path(BACKUP_DIR)
    os.makedirs(backup, exist_ok=True)
    shutil.copy2(_path(MAIN_CONFIG), os.path.join(backup, MAIN_CONFIG))
    done = []
    for name in plain:
        data = _load_plain(name)
        shutil.copy2(_path(name), os.path.join(backup, name))
        _write_container(_enc_name(name), _make_container(
            json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8"), password))
        os.remove(_path(name))
        done.append(_enc_name(name))
    cfg["test_points"] = {k: (_enc_name(v) if _is_plain(v) else v) for k, v in listed.items()}
    _save_plain(MAIN_CONFIG, cfg)
    return done


def edit_with_password(name, password):
    """Decrypts to a temp file, opens an editor, validates the JSON and saves it encrypted again."""
    data = open_with_password(name, password)
    fd, tmp = tempfile.mkstemp(suffix=".json", prefix="dialtest_edit_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        editor = os.environ.get("EDITOR") or ("notepad" if os.name == "nt" else "vi")
        subprocess.call([editor, tmp])
        with open(tmp, encoding="utf-8") as f:
            try:
                new = json.load(f)
            except ValueError as e:
                raise ConfigError(f"not saved - the edited file is not valid JSON: {e}") from None
        if new == data:
            return False
        save_json(name, new)
        return True
    finally:
        try:
            os.remove(tmp)                       # never leave the plain copy behind
        except OSError:
            pass


def change_password(old, new):
    names = config_files()
    for name in names:
        c = _read_container(name)
        key = _data_key_pw(c, old)                       # proves the old password
        salt = os.urandom(16)
        c["salt"] = _b64(salt)
        c["pw_wrap"] = _pw_fernet(new, salt).encrypt(key).decode("ascii")
        _write_container(name, c)
    return names


# ------------------------------------------------------------------ CLI
def _new_password():
    a = getpass.getpass("New password: ")
    if len(a) < MIN_PASSWORD:
        sys.exit(f"Password must be at least {MIN_PASSWORD} characters.")
    if a != getpass.getpass("Repeat password: "):
        sys.exit("Passwords do not match.")
    return a


def _ask_password(name):
    return None if _is_plain(name) else getpass.getpass("Password: ")


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    try:
        if cmd == "encrypt":
            done = encrypt_files(_new_password())
            print("Encrypted:", ", ".join(done))
            print(f"Plain copies are in {BACKUP_DIR}/ - delete that folder once you have checked the tool starts.")
        elif cmd == "view" and len(argv) > 2:
            data = open_with_password(argv[2], _ask_password(argv[2]))
            print(json.dumps(data, indent=2, ensure_ascii=False))
        elif cmd == "edit" and len(argv) > 2:
            changed = edit_with_password(argv[2], _ask_password(argv[2]))
            print("Saved (encrypted)." if changed else "No changes.")
        elif cmd == "decrypt" and len(argv) > 3:
            data = open_with_password(argv[2], _ask_password(argv[2]))
            with open(argv[3], "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            print("Written", argv[3])
        elif cmd == "change-password":
            names = change_password(getpass.getpass("Current password: "), _new_password())
            print("Password changed on:", ", ".join(names))
        else:
            print(__doc__)
    except ConfigError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main(sys.argv)
