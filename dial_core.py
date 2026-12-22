"""Data model + calculations shared by the UI and the Excel report."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import json
import logging
import math
import os
import re
import sys

# key, short label (UI), long label (Excel), dosage key
REGISTERS = [
    ("kwh_imp",    "kWh Imp",    "Hr Active Energy Imp. (kWh)",    "kwh"),
    ("kvah_imp",   "kVAh Imp",   "Hr Apparent Energy Imp. (kVAh)", "kvah"),
    ("kvarh_q1",   "kVArh Q1",   "Hr Reactive Energy Q1 (kVArh)",  "kvarh"),
    ("kvarh_q4",   "kVArh Q4",   "Hr Reactive Energy Q4 (kVArh)",  "kvarh"),
    ("md_kw_imp",  "MD kW Imp",  "MD Imp(kW)",                     "md_kw"),
    ("md_kva_imp", "MD kVA Imp", "MD Imp(kVA)",                    "md_kva"),
    ("kwh_exp",    "kWh Exp",    "Hr Active Energy Exp. (kWh)",    "kwh"),
    ("kvah_exp",   "kVAh Exp",   "Hr Apparent Energy Exp. (kVAh)", "kvah"),
    ("kvarh_q3",   "kVArh Q3",   "Hr Reactive Energy Q3 (kVArh)",  "kvarh"),
    ("kvarh_q2",   "kVArh Q2",   "Hr Reactive Energy Q2 (kVArh)",  "kvarh"),
    ("md_kw_exp",  "MD kW Exp",  "MD Exp. (kW)",                   "md_kw"),
    ("md_kva_exp", "MD kVA Exp", "MD Exp. (kVA)",                  "md_kva"),
]
REG_KEYS = [r[0] for r in REGISTERS]
REG_DOSAGE = {r[0]: r[3] for r in REGISTERS}
DOSAGE_KEYS = ["kwh", "kvah", "kvarh", "md_kw", "md_kva"]
DOSAGE_LABELS = {"kwh": "kWh", "kvah": "KVAh", "kvarh": "KVarh",
                 "md_kw": "MD kW", "md_kva": "MD kVA"}

# Folder of the tool's files. As a PyInstaller .exe, __file__ is in the temporary _MEIxxxx folder -> use the .exe's folder.
BASE_DIR = (os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False)
            else os.path.dirname(os.path.abspath(__file__)))
APP_VERSION = "1.1"   # tool version: shown in the title bar and the header, written to the log (builds so far: dial_1.1 - dial_1.4)
REPORT_DIR = "Reports"   # Excel reports are saved here (folder next to the tool)
# There is no default DIP: it is read from the meter at the COM port check (Session.dip).
# Without it no MD value (reference or measured) can be calculated -> NA.


def load_json(name):
    """config.json is plain, the test point .enc files are encrypted - see config.py."""
    import config
    return config.load_json(name)


def _first_number(text):
    m = re.search(r"\d+(?:\.\d+)?", str(text))
    if not m:
        raise ValueError(f"no number in {text!r}")
    return float(m.group())


def compute_dosage(tp, dip=None, minutes=None):
    """Expected dosage from the test point's voltage, current, pf and the test time
    (`minutes`, default = the test point's test_minutes, the time set by the user).
        kVAh  = V * I / 1000 * hours          (Lag and Lag+Lead; for a Lead pf, kVAh = kWh)
        kWh   = kVAh * pf
        kVArh = kVAh * sin(acos(pf))
        MD    = energy * 60 / dip              (same formula the measured MD uses)
    `dip` = the DIP (minutes) read from the meter. Without it the MD values are None (NA).
    """
    volts, amps = _first_number(tp["voltage"]), _first_number(tp["current"])
    pf = _first_number(tp["pf"])
    pf_text = str(tp["pf"]).lower().replace(" ", "")
    lag_lead = "lag+lead" in pf_text          # meter in Lag+Lead mode: kVAh is V*I*h for either direction
    lead = "lead" in pf_text and not lag_lead  # check Lag+Lead first: its text also contains "lead"
    hours = float(tp["test_minutes"] if minutes is None else minutes) / 60.0
    kvah_app = volts * amps / 1000.0 * hours
    kwh = kvah_app * pf
    kvarh = kvah_app * math.sqrt(max(0.0, 1 - pf * pf))
    kvah = kwh if lead else kvah_app
    has_dip = is_num(dip) and dip > 0
    return {"kwh": round(kwh, 4), "kvah": round(kvah, 4), "kvarh": round(kvarh, 4),
            "md_kw": round(kwh * 60 / dip, 4) if has_dip else None,
            "md_kva": round(kvah * 60 / dip, 4) if has_dip else None}


def detect_com_ports(fallback=()):
    """All COM ports currently present on this PC, in number order (COM3, COM10, COM157...).
    `fallback` (the ports of config.json) is only used when the ports cannot be listed at all."""
    try:
        from serial.tools import list_ports
        names = [p.device for p in list_ports.comports()]
    except Exception:
        logging.exception("could not list the COM ports - using the ports of config.json")
        return list(fallback)

    def key(name):
        digits = "".join(ch for ch in name if ch.isdigit())
        return (int(digits) if digits else 10 ** 9, name)
    return sorted(set(names), key=key)


@dataclass
class Meter:
    port: str
    connected: bool = None
    on: bool = None
    serial: str = None        # PCBA serial
    meter_serial: str = None
    mode: str = None          # "Forward" / "Net"
    dip: float = None         # DIP in minutes, read from this meter at the COM port check
    dip_read: bool = False    # True once the DIP read has finished (dip is None -> it failed)
    relay_mode: int = None    # relay control mode read from this meter at the COM port check (e.g. 5)
    relay_read: bool = False  # True once the relay mode read has finished (relay_mode is None -> it failed)
    error: str = ""
    selected: bool = True     # ticked on the Meter check page: only selected ports are checked / used

    @property
    def ready(self):
        return bool(self.selected and self.connected and self.on and self.serial and self.mode)

    @property
    def complete(self):
        """Ready AND every data item of the COM port check was read (PCBA serial, meter serial, mode, DIP, relay mode).
        Only complete meters are used in the test point execution; a partial meter is not."""
        return bool(self.ready and self.meter_serial and self.dip and self.relay_mode is not None)

    def reset(self):
        self.connected = self.on = self.serial = self.meter_serial = self.mode = self.dip = self.relay_mode = None
        self.dip_read = self.relay_read = False
        self.error = ""


@dataclass
class TPResult:
    initial: dict = field(default_factory=dict)   # serial -> {reg: value|None}
    final: dict = field(default_factory=dict)
    read_errors: dict = field(default_factory=dict)  # serial -> message
    t_from: datetime = None
    t_to: datetime = None
    early: bool = False
    status: str = "Pending"   # Pending / Running / Done / Stopped
    minutes: float = None     # test time set by the user (test_minutes): only used for the reference values; the timer runs for the DIP
    dosage: dict = None       # reference values for this run (energy for `minutes`, MD from the session DIP); None until the test has started


@dataclass
class Session:
    operator: str
    bench: str
    bench_type: str
    test_points: list
    limits: dict
    meters: list = field(default_factory=list)
    results: dict = field(default_factory=dict)   # tp index -> TPResult
    started: datetime = field(default_factory=datetime.now)
    dip: float = None         # DIP (minutes) of the first ready meter, read at the COM port check; used for every MD value

    def ready_meters(self):
        return [m for m in self.meters if m.ready]

    def test_meters(self):
        """The meters that take part in the tests: only the ones whose COM port check passed completely."""
        return [m for m in self.meters if m.complete]

    def limit(self, reg):
        return float(self.limits.get(reg, self.limits.get("default", 1.0)))


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def md_uses_final(tp):
    """True when the test point has MD reset disabled: the MD registers then use the FINAL MD (not Final - Initial),
    because the initial MD is a left-over from earlier tests."""
    return not tp.get("md_reset")


def difference(ini, fin, dip, md_final=False):
    """Final - Initial per register. With md_final=True (test point without MD reset) the MD registers
    (md_*) take the final MD itself instead, so the difference shown and the % error use the same MD value."""
    d = {k: (fin.get(k) - ini.get(k)) if is_num(ini.get(k)) and is_num(fin.get(k)) else None
         for k in REG_KEYS}
    if md_final:
        for k in REG_KEYS:
            if k.startswith("md_"):
                d[k] = fin.get(k) if is_num(fin.get(k)) else None
    d["dip_minutes"] = float(dip) if is_num(dip) and dip > 0 else None
    return d


def dip_window(now, dip_minutes):
    """The DIP interval containing `now`, aligned to the clock (DIP 15 -> 12:30-12:45).
    From / To in the report are the start and end of this window."""
    secs = max(1.0, float(dip_minutes) * 60.0)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = midnight + timedelta(seconds=((now - midnight).total_seconds() // secs) * secs)
    return start, start + timedelta(seconds=secs)


# DIP values the user may type to set in the meters: whole minutes 1-60 that divide 60 (same list as scripts/meter_energy/energy.py)
ALLOWED_DIP_MINUTES = (15, 30, 60)
RELAY_MODES = (0, 5)          # relay modes the operator can write into the meters (same as scripts/meter_energy/energy.py)
BENCH_READY_MARGIN_MIN = 1      # extra minute that must remain in the DIP period after the user's test time


def bench_ready_check(now, dip_minutes, test_minutes):
    """Rule for pressing "Bench ready" at `now`. Returns (ok, period_start, period_end, latest).
    The current DIP period is [period_start, period_end). The user's test time plus 1 minute must still fit in it:
        latest  = period_end - (test time + 1 minute)
        invalid when  now >= latest
        valid   when  now <  latest"""
    start, end = dip_window(now, dip_minutes)
    latest = end - timedelta(minutes=float(test_minutes) + BENCH_READY_MARGIN_MIN)
    return now < latest, start, end, latest


def test_fits_dip(dip_minutes, test_minutes):
    """False when test time + 1 minute is not shorter than the DIP: Bench ready could then never be valid."""
    return float(test_minutes) + BENCH_READY_MARGIN_MIN < float(dip_minutes)


def checked_regs(tp, mode):
    return tp["check"].get(mode, [])


def errors(tp, mode, diff, dosage=None):
    """% error only for registers checked for this mode; others -> None (NA).
    `dosage` = the reference values of this run (TPResult.dosage), default the test point's own dosage.
    The expected MD (dosage md_kw / md_kva) needs the session DIP; without it it is None -> error None."""
    out = {}
    dosage = dosage or tp["dosage"]
    for k in checked_regs(tp, mode):
        dz = dosage.get(REG_DOSAGE[k])
        out[k] = (diff[k] - dz) / dz * 100 if is_num(diff.get(k)) and dz else None
    return out


def meter_verdict(session, tp, res, meter):
    """Returns (passed: bool|None, failed_regs: list). None = not tested."""
    s = meter.serial
    if s in res.read_errors:
        return False, ["read failed"]
    if s not in res.initial or s not in res.final:
        return None, []
    errs = errors(tp, meter.mode, difference(res.initial[s], res.final[s], session.dip, md_uses_final(tp)), res.dosage)
    failed = [k for k, e in errs.items() if e is None or abs(e) > session.limit(k)]
    return (not failed), failed
