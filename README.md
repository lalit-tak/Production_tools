# Secure JSON Tool

A Tkinter desktop app (`enc_try.py`) for viewing, editing and saving meter/tool
configuration files as encrypted `.enc` files.

## Features

- Select **Meter Type** (`1P`, `3P`) and **Tool Type** (`PCT`, `SINGLE_UI`, `FTT`) from the top bar.
- Load an encrypted `.enc` config or a plain `.json` file and edit it in a form.
- Only the fields allowed for the selected meter/tool combination are editable
  (defined in `RULES` in `enc_try.py`); all other fields are read-only.
- Save the edited config back to an encrypted `.enc` file.
- Convert an `.enc` file back to plain `.json`.
- Integrity check: a SHA-256 checksum is verified on load.

## Requirements

- Python 3.8+
- `tkinter` (bundled with the standard Windows Python installer)
- Packages in `requirements.txt` (`cryptography`)

## Installation

```bash
python -m venv venv
venv\Scripts\activate        # Windows
pip install -r requirements.txt
```

## Usage

```bash
python enc_try.py
```

| Button        | Action                                                                 |
|---------------|------------------------------------------------------------------------|
| **Save**      | Encrypts the current form data and writes a `.enc` file.               |
| **Load ENC**  | Opens a `.enc` file and shows its contents in the form.                |
| **Load JSON** | Opens a plain `.json` file in the form.                                |
| **ENC → JSON**| Decrypts a `.enc` file and saves it as a plain `.json` file.           |
| **Clear**     | Clears the form and re-enables the Meter/Tool dropdowns.               |

**Important:** choose the correct Meter Type and Tool Type *before* loading or
converting an `.enc` file. They are used to derive the inner encryption key, so a
mismatch shows "Wrong Config File Selected".

## How the encryption works

Files use two layers of Fernet (AES-128-CBC + HMAC) encryption:

1. **Inner layer** – the JSON data is encrypted with a key derived from
   `SHA-256(<TOOL_TYPE><METER_TYPE>)` (e.g. `PCT1P`). A SHA-256 checksum of the
   data is stored alongside it: `{"encrypted_data": ..., "checksum": ...}`.
2. **Outer layer** – that wrapper is encrypted again with a key derived via
   PBKDF2-HMAC-SHA256 (390,000 iterations) from a fixed application password and a
   random 16-byte salt. The file layout is `salt (16 bytes) + Fernet token`.

## Security note

The outer password is hard-coded in `enc_try.py` (`self.PASSWORD`), so anyone with
the source can decrypt the files. Treat this as obfuscation/integrity protection
rather than strong secrecy, and consider loading the secret from an environment
variable or secure store.
