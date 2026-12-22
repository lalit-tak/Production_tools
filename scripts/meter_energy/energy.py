import calendar
import logging
import datetime
import time
import threading
from threading import Thread
import struct
import datetime
import logging
import serial

from scripts.utils.communication import Communication


# How many times to automatically re-check a port that failed before
# giving up on it for this run.
MAX_RETRY_ROUNDS = 1

# Default device/port id previously supplied via --id on the CLI. Wire
# this up to a real per-bench config value if you need it configurable.
DEFAULT_PORT_ID = 4

# TODO: set this to your real expected PCB prefix (was previously passed
# in as the Main_PCB_SFG_Prefix argument to run_com_check). Since run()'s
# signature is fixed to (mode, ports) to match every other script in the
# suite, this now lives here as a constant - move it to config.json and
# read it in main.py if you need it to vary per bench/mode.
# MAIN_PCB_SFG_PREFIX = "R161"

CHECK_FAIL_MESSAGES = {
    "port_open": "Port is not open",
    "pcba_serial": "Could not read PCB serial number",
}


class StoppableThread(Thread):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._stop_event = threading.Event()

    def stop(self):
        self._stop_event.set()

    def stopped(self):
        return self._stop_event.is_set()


# Use your existing list (same one the original parser uses)
# liveTamper = [...]

def _u16(b): return struct.unpack(">H", b)[0]
def _u32(b): return struct.unpack(">I", b)[0]
def _i32(b): return struct.unpack(">i", b)[0]


def parse_dip_minutes(raw):
    """DIP bytes from get_meter_dip_1p (big-endian uint32) -> minutes.
    A value up to 60 is taken as minutes (e.g. 15), a larger one as seconds (e.g. 900 -> 15).
    NOTE: confirm the unit on a real meter."""
    if raw is None or len(raw) < 4:
        return None
    v = _u32(bytes(raw[:4]))
    if v <= 0:
        return None
    return float(v) if v <= 60 else v / 60.0


# def get_meter_energy_1p(com_port, com):
#     """
#     Returns a dict of metering data from the meter on `com_port`.
#     Returns None if the data could not be read.
#     """
#     logging.info(f"PORT {com_port}: Starting process for metering data fetch")
#     retryCnt = 3
#     liveTamper = ['OVER_VOLTAGE','LOW_VOLTAGE','CURRENT_REVERSE','OVER_CURRENT', 'EARTH','MAGNET','NEUTRAL_DISTURBANCE','NEUTRAL_MISSING','OVERLOAD', 'C-OPEN','FREQ_MALFUNCTION','LOW_PF','NO_BAL','PLUG_OUT_COMM_MODULE']
#     while retryCnt:
#         try:
#             if not com.open():
#                 return None

#             # Frame to send the command to get metering data
#             body = bytes([
#                 0xaa, 0x1, 0xcb, 0x67, 0xc9,
#                 0xff, 0xff, 0xff, 0xff,
#                 0x4, 0x4, 0x3, 0xcb, 0x67, 0x1, 0xcc, 0x1b
#             ])

#             logging.debug(f"Send Command to get Metering Data for com {com_port}, attempt: {4-retryCnt}, body: {body.hex(' ')}")
#             com.send_data(body, expected_payload_len=2)

#             response = bytes(com.read_response(timeout=5))
#             logging.debug(f"Reading response for com {com_port}, attempt: {4-retryCnt}, response: {response.hex(' ')}")

#             # Frame: 12-byte header (byte 11 = payload length) + payload + 2-byte CRC
#             if len(response) < 14:
#                 raise ValueError(f"Short response ({len(response)} bytes)")
#             plen = response[11]
#             buf = response[12:12 + plen]
#             if len(buf) < 70:
#                 raise ValueError(f"Payload too short ({len(buf)} bytes), need at least 70")

#             # tamper bits
#             temp = _u16(buf[64:66])
#             live = []
#             for name in liveTamper:
#                 if temp % 2:
#                     live.append(name)
#                 temp //= 2

#             # battery voltage (only in longer payloads)
#             battery = None
#             if 86 < len(buf) <= 88:
#                 battery = _u16(buf[86:88])
#                 battery = battery + 1 if 0 <= battery <= 2 else battery / 1000.0
#             elif 88 < len(buf) <= 90:
#                 battery = _u32(buf[86:90]) / 1000.0

#             has_exp = len(buf) >= 86
#             data = {
#                 "battery_voltage":       battery,
#                 "voltage":               _u32(buf[0:4])   / 1000.0,
#                 "phase_current":         _u32(buf[4:8])   / 1000.0,
#                 "neutral_current":       _u32(buf[8:12])  / 1000.0,
#                 "active_power":          _i32(buf[12:16]) / 1000000.0,
#                 "apparent_power":        _u32(buf[16:20]) / 1000000.0,
#                 "reactive_power":        _i32(buf[20:24]) / 1000000.0,
#                 "frequency":             _u32(buf[24:28]) / 100.0,
#                 "power_factor":          _i32(buf[28:32]) / 1000.0,
#                 "active_energy_imp":     _u32(buf[32:36]) / 100.0,
#                 "apparent_energy_imp":   _u32(buf[36:40]) / 100.0,
#                 "reactive_energy_imp":   _u32(buf[40:44]) / 100.0,
#                 "reactive_energy_exp":   _u32(buf[44:48]) / 100.0,
#                 "activeHr_energy_imp":   _u32(buf[48:52]) / 10000.0,
#                 "apparentHr_energy_imp": _u32(buf[52:56]) / 10000.0,
#                 "reactiveHr_energy_imp": _u32(buf[56:60]) / 10000.0,
#                 "reactiveHr_energy_exp": _u32(buf[60:64]) / 10000.0,
#                 "tamper_event":          live,
#                 "factory_init_time":     datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=_u32(buf[66:70])),
#                 "active_energy_exp":     _u32(buf[70:74]) / 100.0   if has_exp else None,
#                 "apparent_energy_exp":   _u32(buf[74:78]) / 100.0   if has_exp else None,
#                 "activeHr_energy_exp":   _u32(buf[78:82]) / 10000.0 if has_exp else None,
#                 "apparentHr_energy_exp": _u32(buf[82:86]) / 10000.0 if has_exp else None,
#             }

#             logging.info(f"PORT {com_port}: Metering data fetched, attempt: {4-retryCnt}: {data}")
#             return data

#         except Exception as e:
#             retryCnt -= 1
#             logging.error(f"PORT {com_port}: Error during Metering Data fetch, attempt: {3-retryCnt}, {e}")
#     return None

METERING_MODE_1P = {0: "Forward", 1: "Net"}   # verify on one known Net meter

def get_meter_dip_1p(com_port, com, meter_type="1P"):
    """
    Returns a dict of high-resolution energy data from the meter on `com_port`.
    Returns None if the data could not be read.
    """
    logging.info(f"PORT {com_port}: Starting process for meter DIP fetch")
    retryCnt = 3
    while retryCnt:
        try:
            if not com.open():
                return None

            body = build_tap_frame(GET_MD_AVG_PERIOD, src=tap_src(meter_type))     # 1P: aa 01 4e 58 c9 ..., 3P: aa 01 4e 47 c9 ...

            logging.debug(f"Send Command to get Meter DIP for com {com_port}, attempt: {4-retryCnt}, body: {body.hex(' ')}")
            com.send_data(body, expected_payload_len=2)

            response = bytes(com.read_response(timeout=5))
            logging.debug(f"Reading response for com {com_port}, attempt: {4-retryCnt}, response: {response.hex(' ')}")

            start_idx = 12
            end_idx = 16
            if len(response) < end_idx:
                raise ValueError(f"Short response ({len(response)} bytes)")
            data = response[start_idx:end_idx]


            logging.info(f"PORT {com_port}: Meter DIP fetched, attempt: {4-retryCnt}: {data}")
            return data

        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {com_port}: Error during Meter DIP fetch, attempt: {3-retryCnt}, {e}")
    return None

def get_meter_energy_1p(com_port, com):
    """
    Returns a dict of high-resolution energy data from the meter on `com_port`.
    Returns None if the data could not be read.
    """
    logging.info(f"PORT {com_port}: Starting process for metering data fetch")
    retryCnt = 3
    while retryCnt:
        try:
            if not com.open():
                return None

            # Frame to send the command to get metering data
            body = bytes([
                0xaa, 0x1, 0xcb, 0x67, 0xc9,
                0xff, 0xff, 0xff, 0xff,
                0x4, 0x4, 0x3, 0xcb, 0x67, 0x1, 0xcc, 0x1b
            ])

            logging.debug(f"Send Command to get Metering Data for com {com_port}, attempt: {4-retryCnt}, body: {body.hex(' ')}")
            com.send_data(body, expected_payload_len=2)

            response = bytes(com.read_response(timeout=5))
            logging.debug(f"Reading response for com {com_port}, attempt: {4-retryCnt}, response: {response.hex(' ')}")

            # Frame: 12-byte header (byte 11 = payload length) + payload + 2-byte CRC
            if len(response) < 14:
                raise ValueError(f"Short response ({len(response)} bytes)")
            plen = response[11]
            buf = response[12:12 + plen]
            if len(buf) < 41:                       # 1 byte mode + 10 x uint32
                raise ValueError(f"Payload too short ({len(buf)} bytes), need 41")

            mode_raw = buf[0]
            pos = 1

            def next_u32(div):
                nonlocal pos
                v = _u32(buf[pos:pos + 4]) / div
                pos += 4
                return v

            data = {
                "metering_mode":         METERING_MODE_1P.get(mode_raw, f"Unknown({mode_raw})"),
                "metering_mode_raw":     mode_raw,
                "activeHr_energy_imp":   next_u32(1000000.0),
                "activeHr_energy_exp":   next_u32(1000000.0),
                "apparentHr_energy_imp": next_u32(1000000.0),
                "apparentHr_energy_exp": next_u32(1000000.0),
                "reactiveHr_energy_q1":  next_u32(1000000.0),
                "reactiveHr_energy_q2":  next_u32(1000000.0),
                "reactiveHr_energy_q3":  next_u32(1000000.0),
                "reactiveHr_energy_q4":  next_u32(1000000.0),
                "nmHR_energy":           next_u32(10000.0),
                "defraudHR_energy":      next_u32(10000.0),
            }

            logging.info(f"PORT {com_port}: Metering data fetched, attempt: {4-retryCnt}: {data}")
            return data

        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {com_port}: Error during Metering Data fetch, attempt: {3-retryCnt}, {e}")
    return None

# ---------------------------------------------------------------- MD read (1P, no DLMS / Gurux)
# Command GET_UI_DATA = 52071 (0xCB67), no argument. Example:
#   Tx aa 01 cb 67 c9 ff ff ff ff 04 04 02 cb 67 aa 8e                    (= build_tap_frame(52071))
#   Rx aa 00 01 e2 40 01 cb 67 c9 13 04 <len> | payload | crc16
# payload (big endian) = mode (1) + 8 energies (uint32) + NM / defraud energies (uint32 each) + 4 MD records of
# 6 bytes (uint16 value + uint32 timestamp). The meter in the field answers with 65 bytes = 1 + 32 + 8 + 24:
#   UI_HIGH_RES_CUMM_IMP_KWH, _IMP_KVAH, _IMP_LG_KVARH, _IMP_LD_KVARH, _EXP_KWH, _EXP_KVAH, _EXP_LG_KVARH,
#   _EXP_LD_KVARH                                                            (offset 1 .. 32)
#   UI_HIGH_RES_NM_CUMM_KWH, UI_HIGH_RES_DEFRAUD_CUMM_KWH                    (offset 33 .. 40)
#   UI_MD_KW_IMP, _TS, UI_MD_KW_EXP, _TS, UI_MD_KVA_IMP, _TS, UI_MD_KVA_EXP, _TS   (offset 41 .. 64, 6 bytes each)
# The MD block is always the LAST 24 bytes of the payload, so
# it is located from the end - this also works for a longer frame that carries more energy fields.
# MD values are W / VA (/ 1000 -> kW / kVA, same scale as the 3P MD); _TS = seconds since 1970.
UI_ENERGY_FIELDS = ("UI_HIGH_RES_CUMM_IMP_KWH", "UI_HIGH_RES_CUMM_IMP_KVAH", "UI_HIGH_RES_CUMM_IMP_LG_KVARH",
                    "UI_HIGH_RES_CUMM_IMP_LD_KVARH", "UI_HIGH_RES_CUMM_EXP_KWH", "UI_HIGH_RES_CUMM_EXP_KVAH",
                    "UI_HIGH_RES_CUMM_EXP_LG_KVARH", "UI_HIGH_RES_CUMM_EXP_LD_KVARH")
UI_EXTRA_FIELDS = ("UI_HIGH_RES_NM_CUMM_KWH", "UI_HIGH_RES_DEFRAUD_CUMM_KWH")
UI_ENERGY_SCALE = 1000000.0          # same scale as the high resolution energies of the metering command
UI_NM_SCALE = 10000.0                # same scale as nmHR_energy / defraudHR_energy
GET_UI_DATA = 52071
UI_MD_REC = 6                                # one MD record = uint16 value (W / VA) + uint32 timestamp (6 bytes)
UI_MD_BLOCK = 4 * UI_MD_REC                  # 24 bytes: KW_IMP, KW_EXP, KVA_IMP, KVA_EXP (each value + ts)
UI_MD_NEEDED = 1 + UI_MD_BLOCK               # at least mode + the MD block
MD_SCALE = 1000.0


def get_meter_md_1p(com_port, com):
    """Maximum demand of the meter on `com_port` read with the 0xCB67 command (no DLMS).
    Returns {"md_kw_imp", "md_kw_exp", "md_kva_imp", "md_kva_exp"} in kW / kVA, or None if it could not be read."""
    logging.info(f"PORT {com_port}: Starting MD fetch")
    frame = build_tap_frame(GET_UI_DATA)
    retryCnt = 3
    while retryCnt:
        try:
            if not com.open():
                return None
            logging.debug(f"Send Command to get MD for com {com_port}, attempt: {4-retryCnt}, body: {frame.hex(' ')}")
            com.send_data(frame, expected_payload_len=2)
            response = com.read_response(timeout=5)
            if response is None:
                raise ValueError("no response")
            response = bytes(response)
            logging.debug(f"MD response for com {com_port}, attempt: {4-retryCnt}: {response.hex(' ')}")
            if len(response) < 14:
                raise ValueError(f"Short response ({len(response)} bytes)")
            plen = response[11]
            buf = response[12:12 + plen]
            if len(buf) < UI_MD_NEEDED:             # length byte too small for the MD block: use the whole frame body
                buf = response[12:-2]
            if len(buf) < UI_MD_NEEDED:
                raise ValueError(f"Payload too short ({len(buf)} bytes), need {UI_MD_NEEDED}")

            def md(i):                              # value of the i-th MD record (0 = KW_IMP, 1 = KW_EXP, 2 = KVA_IMP, 3 = KVA_EXP)
                p = len(buf) - UI_MD_BLOCK + UI_MD_REC * i      # the MD block is the last 4 x 6 bytes
                return int.from_bytes(buf[p:p + 2], "big")

            def md_ts(i):
                p = len(buf) - UI_MD_BLOCK + UI_MD_REC * i + 2
                return _u32(buf[p:p + 4])

            def ts(v):                              # seconds since 1970 -> "1970-01-01 00:00:00"
                return (datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=v)).strftime("%Y-%m-%d %H:%M:%S")

            data = {
                "md_kw_imp":  md(0) / MD_SCALE,
                "md_kw_exp":  md(1) / MD_SCALE,
                "md_kva_imp": md(2) / MD_SCALE,
                "md_kva_exp": md(3) / MD_SCALE,
            }
            # everything else of the UI frame (the same fields the meter terminal prints), kept in the same dict
            mode_raw = buf[0]
            ui = {"UI_METERING_MODE": METERING_MODE_1P.get(mode_raw, f"Unknown({mode_raw})")}
            for i, name in enumerate(UI_ENERGY_FIELDS):          # energies right after the mode byte
                p = 1 + 4 * i
                if p + 4 <= len(buf) - UI_MD_BLOCK:
                    ui[name] = _u32(buf[p:p + 4]) / UI_ENERGY_SCALE
            p = 1 + 4 * len(UI_ENERGY_FIELDS)
            for name in UI_EXTRA_FIELDS:                         # NM / defraud: only in a longer frame
                if p + 4 <= len(buf) - UI_MD_BLOCK:
                    ui[name] = _u32(buf[p:p + 4]) / UI_NM_SCALE
                    p += 4
            for i, name in enumerate(("UI_MD_KW_IMP", "UI_MD_KW_EXP", "UI_MD_KVA_IMP", "UI_MD_KVA_EXP")):
                ui[name] = md(i) / MD_SCALE
                ui[name + "_TS"] = ts(md_ts(i))
            data["ui"] = ui
            logging.info(f"PORT {com_port}: MD fetched, attempt: {4-retryCnt}: {data}")
            for k, v in ui.items():
                logging.debug(f"PORT {com_port}:   {k:<34}: {v}")
            return data
        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {com_port}: Error during MD fetch, attempt: {3-retryCnt}, {e}")
    return None


def get_meter_md_3p(com_port, com):
    """MD of a 3P meter, same dict as get_meter_md_1p ({"md_kw_imp", "md_kw_exp", "md_kva_imp", "md_kva_exp"} in kW / kVA).
    Import MD is the real MD of the 3P metering frame (get_meter_energy_3p). Export MD is TODO_3P_DUMMY (0.0) until the
    3P frame that carries it is shared."""
    d = get_meter_energy_3p(com_port, com)
    if d is None:
        return None
    return {"md_kw_imp": d.get("MD_active_power_import"), "md_kva_imp": d.get("MD_apparent_power_import"),
            "md_kw_exp": 0.0, "md_kva_exp": 0.0}      # TODO_3P_DUMMY: export MD


def read_port_md(com_port, meter_type="1P"):
    """Opens `com_port`, reads the MD of the meter and closes the port. Raises RuntimeError on failure."""
    if str(meter_type).lower() not in ("1p", "3p"):
        raise NotImplementedError(f"MD read not implemented for meter type {meter_type}")
    ser = Communication(com_port)
    try:
        data = (get_meter_md_3p if str(meter_type).lower() == "3p" else get_meter_md_1p)(com_port, ser)
        if data is None:
            raise RuntimeError(f"{com_port}: could not fetch MD")
        return data
    finally:
        try:
            ser.close()
        except Exception as e:
            logging.error(f"Error occurred while closing port {com_port}: {e}")


def get_meter_energy_3p(com_port, com):
    """
    Returns a dict of metering data from the meter on `com_port`.
    Returns None if the data could not be read.
    """
    LIVE_TAMPER_3P = [
        "OVERVOLTAGE", "LOWVOLTAGE", "R_PHASE_MISSING", "Y_PHASE_MISSING", "B_PHASE_MISSING",
        "VOLTAGE_UNBALANCE", "VOLTAGE_PHASE_REVERSE", "R_CUR_REVERSE", "Y_CUR_REVERSE",
        "B_CUR_REVERSE", "CURRENT_UNBALANCE", "CT_BYPASS", "R_CTOPEN", "Y_CTOPEN", "B_CTOPEN",
        "OVERCURRENT", "HIGH_NEUTRAL_CUR", "MAGNET", "NDIST", "LOWPF", "COPEN", "OVERLOAD",
        "LOW_BALANCE", "PLUG_IN_OUT", "FREQ_MALFUN", "SWITCH_WELD", "N_CUR_REVERSE",
    ]

    EPOCH = datetime.datetime(1970, 1, 1)
    logging.info(f"PORT {com_port}: Starting process for metering data fetch")
    retryCnt = 3
    while retryCnt:
        try:
            if not com.open():
                return None

            # Frame to send the command to get metering data
            body = bytes([
                0xaa, 0x1, 0x4e, 0x47, 0xc9,
                0xff, 0xff, 0xff, 0xff,
                0x4, 0x4, 0x2, 0x4e, 0xb5, 0x92, 0xaf
            ])

            logging.debug(f"Send Command to get Metering Data for com {com_port}, attempt: {4-retryCnt}, body: {body.hex(' ')}")
            com.send_data(body, expected_payload_len=2)

            response = bytes(com.read_response(timeout=5))
            logging.debug(f"Reading response for com {com_port}, attempt: {4-retryCnt}, response: {response.hex(' ')}")

            # Frame: 12-byte header (byte 11 = payload length) + payload + 2-byte CRC
            if len(response) < 14:
                raise ValueError(f"Short response ({len(response)} bytes)")
            plen = response[11]
            buf = response[12:12 + plen]
            if len(buf) < 136:
                raise ValueError(f"Payload too short ({len(buf)} bytes), need 136")

            # live tampers (32-bit bit mask)
            temp = _u32(buf[132:136])
            live = []
            if temp == 0:
                live.append("None")
            else:
                for name in LIVE_TAMPER_3P:
                    if temp % 2:
                        live.append(name)
                    temp //= 2

            data = {
                "meter_serial_number":      _u32(buf[0:4]),
                "meter_datetime":           EPOCH + datetime.timedelta(seconds=_u32(buf[4:8])),
                "frequency":                _u32(buf[8:12])   / 1000.0,
                "R_voltage":                _u32(buf[12:16])  / 1000.0,
                "Y_voltage":                _u32(buf[16:20])  / 1000.0,
                "B_voltage":                _u32(buf[20:24])  / 1000.0,
                "R_phase_current":          _i32(buf[24:28])  / 1000.0,
                "Y_phase_current":          _i32(buf[28:32])  / 1000.0,
                "B_phase_current":          _i32(buf[32:36])  / 1000.0,
                "neutral_current":          _u32(buf[36:40])  / 1000.0,
                "active_power":             _i32(buf[56:60])  / 1000000.0,
                "apparent_power":           _u32(buf[64:68])  / 1000000.0,
                "reactive_power":           _i32(buf[60:64])  / 1000000.0,
                "R_power_factor":           _i32(buf[40:44])  / 1000.0,
                "Y_power_factor":           _i32(buf[44:48])  / 1000.0,
                "B_power_factor":           _i32(buf[48:52])  / 1000.0,
                "avg_power_factor":         _i32(buf[52:56])  / 1000.0,
                "active_energy_imp":        _u32(buf[68:72])  / 100.0,
                "active_energy_exp":        _u32(buf[72:76])  / 100.0,
                "apparent_energy_imp":      _u32(buf[92:96])  / 100.0,
                "apparent_energy_exp":      _u32(buf[96:100]) / 100.0,
                "reactive_energy_q1":       _u32(buf[76:80])  / 100.0,
                "reactive_energy_q2":       _u32(buf[80:84])  / 100.0,
                "reactive_energy_q3":       _u32(buf[84:88])  / 100.0,
                "reactive_energy_q4":       _u32(buf[88:92])  / 100.0,
                "power_failure_count":      _u32(buf[100:104]),
                "power_failure_duration":   _u32(buf[104:108]),
                "tamper_count":             _u32(buf[108:112]),
                "billing_count":            _u32(buf[112:116]),
                "programming_count":        _u32(buf[116:120]),
                "billing_date":             EPOCH + datetime.timedelta(seconds=_u32(buf[120:124])),
                "MD_active_power_import":   _u32(buf[124:128]) / 1000.0,
                "MD_apparent_power_import": _u32(buf[128:132]) / 1000.0,
                "live_tampers":             live,
            }

            logging.info(f"PORT {com_port}: Metering data fetched, attempt: {4-retryCnt}: {data}")
            return data

        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {com_port}: Error during Metering Data fetch, attempt: {3-retryCnt}, {e}")
    return None


# def get_meter_energy_3p(com_port, com):
#     """
#     Returns the metering data from the meter on `com_port`.
#     Returns None if the data could not be read.
#     """
#     logging.info(f"PORT {com_port}: Starting process for metering data fetch")
#     retryCnt = 3
#     while (retryCnt):
#         try:
#             if not com.open():
#                 return None

#             # Frame to send the command to get metering data
#             body = bytes([
#                 0xaa, 0x1, 0x4e, 0x47, 0xc9,
#                 0xff, 0xff, 0xff, 0xff,
#                 0x4, 0x4, 0x2, 0x4e, 0xb5, 0x92, 0xaf
#             ])

#             # Send the data
#             logging.debug(f"Send Command to get Metering Data for com {com_port}, attempt: {4-retryCnt}, body: {body}")
#             com.send_data(body, expected_payload_len=2)
#             logging.debug(f"send data to get Metering Data for com {com_port}, attempt: {4-retryCnt}")

#             # Wait for response
#             response = com.read_response(timeout=5)
#             logging.debug(f"Reading response for com {com_port}, attempt: {4-retryCnt}, response: {response}")
#             start_index = 12
#             end_index = 39

#             # Extract serial bytes
#             serial_bytes = response[start_index:end_index]
#             logging.debug(f"Successfully fetched Metering Data for com {com_port}, attempt: {4-retryCnt}, serial_bytes: {serial_bytes}")
#             serial_num = serial_bytes.replace(b'\x00', b'').decode('ascii')
#             logging.info(f"Metering Data: {serial_num}, for com {com_port}, attempt: {4-retryCnt}")
#             return serial_num

#         except Exception as e:
#             retryCnt -= 1
#             logging.error(f"PORT {com_port}: Error during Metering Data fetch, {e}")        
#     return None


def check_port_connectivity(serial_port, com):
    """
    Returns True if the port is open and responding, False otherwise.
    """
    logging.info(f"PORT {serial_port}: Starting process for Meter Live Version fetch to check com port connectivity")
    retryCnt = 3
    while (retryCnt):
        try:
            if not com.open():
                return None

            # Frame to send the command to check com port connectivity using the Meter Live Version fetch command
            body = bytes([
                0xaa, 0x01, 0x4e, 0x47, 0xc9,
                0xff, 0xff, 0xff, 0xff,
                0x04, 0x04, 0x02, 0x4e, 0x47, 0xe7, 0x0c
            ])

            # Send the data
            com.send_data(body, expected_payload_len=2)
            logging.debug(f"send data to check com port connectivity: {body}, attempt: {4-retryCnt}, com: {serial_port}")

            # Wait for response
            response = com.read_response(timeout=5)

            # Extract serial bytes
            logging.debug(f"Check com port connectivity response: {response}, attempt: {4-retryCnt}, com: {serial_port}")
            live_version = int.from_bytes(response[14:16], 'big')
            logging.info(f"Meter Live Version: {live_version} for com: {serial_port}, attempt: {4-retryCnt}")
            return live_version

        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {serial_port}: Error during Meter Live Version fetch, {e}")
    return None

# ---------------------------------------------------------------- set the DIP in the meter
# Command SET_MD_AVG_PERIOD = 30021 (gp_node: network_api.set_MD_avg_period -> simpleterm.set_param, UINT32, minutes).
# The DIP is typed by the user: whole minutes, 1-60, and it must divide 60 (clock aligned periods, same rule as
# network_api.non_dlms_set_MD_avg_period). The meter is read back afterwards, so a value the firmware refuses is reported.
SET_MD_AVG_PERIOD = 30021
GET_MD_AVG_PERIOD = 20056
ALLOWED_DIP_MINUTES = tuple(m for m in range(1, 61) if 60 % m == 0)      # 1 2 3 4 5 6 10 12 15 20 30 60
ACK_OK = 1000            # stringMappingContainer[1000] = "ok": the meter's answer to a set command


def _crc16_xmodem(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


TAP_SRC_3P = 0x4E47     # 3P meters: the source address of every command frame is 01 4E 47 C9 (the 1P meter carries the command number there)


def tap_src(meter_type):
    """Source address field of the command frame: None = the command number (1P), 0x4E47 for 3P."""
    return TAP_SRC_3P if str(meter_type).lower() == "3p" else None


def build_tap_frame(param_number, value=None, value_size=4, src=None):
    """Serial frame of a 1P simpleterm command, same layout as gp_node TAPPacket.serialize / simpleterm:
        AA | src addr (4) | dest addr (4) | src port | dest port | data length | data | CRC16 (xmodem, big endian)
    src addr = 01 <param_number> C9 (the command number is carried in the source address), dest addr = broadcast,
    ports 4 / 4, data = param_number (uint16) [+ value (uint32, big endian)].
    The CRC covers everything after the AA and is calculated on an even length (a 0 is added for the CRC if odd).
    build_tap_frame(20056) is the "get DIP" frame and build_tap_frame(20056 / 30021) the same way as in simpleterm."""
    # value_size: 4 (uint32, the DIP) or 1 (uint8, the relay mode)
    data = struct.pack(">H", param_number) + (b"" if value is None else int(value).to_bytes(value_size, "big"))
    body = bytes([0x01]) + struct.pack(">H", param_number if src is None else src) + bytes([0xC9]) + bytes([0xFF] * 4) \
        + bytes([0x04, 0x04, len(data)]) + data
    crc_in = body + (b"\x00" if len(body) % 2 else b"")
    return bytes([0xAA]) + body + struct.pack(">H", _crc16_xmodem(crc_in))


def set_meter_dip_1p(com_port, com, minutes, meter_type="1P"):
    """Writes the DIP (minutes) into the meter on `com_port`. Returns True when the meter answered "ok"."""
    logging.info(f"PORT {com_port}: Setting meter DIP to {minutes} min")
    frame = build_tap_frame(SET_MD_AVG_PERIOD, minutes, src=tap_src(meter_type))
    retryCnt = 3
    while retryCnt:
        try:
            if not com.open():
                return False
            logging.debug(f"Send Command to set Meter DIP for com {com_port}, attempt: {4-retryCnt}, body: {frame.hex(' ')}")
            com.send_data(frame, expected_payload_len=2)
            response = com.read_response(timeout=5)
            if response is None:
                raise ValueError("no response")
            response = bytes(response)
            logging.debug(f"Set DIP response for com {com_port}, attempt: {4-retryCnt}: {response.hex(' ')}")
            if len(response) < 14:
                raise ValueError(f"Short response ({len(response)} bytes)")
            ack = response[12:14]
            code = int.from_bytes(ack, "big"), int.from_bytes(ack, "little")
            if ACK_OK in code:
                logging.info(f"PORT {com_port}: Meter DIP set to {minutes} min (meter answered ok)")
                return True
            logging.error(f"PORT {com_port}: meter did not accept the DIP {minutes} min, answer {ack.hex(' ')}")
            return False            # the meter answered but refused: do not retry
        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {com_port}: Error during Meter DIP set, attempt: {3-retryCnt}, {e}")
    return False


def set_port_dip(com_port, minutes, meter_type="1P"):
    """
    Opens `com_port`, writes the DIP into the meter, reads it back to confirm and closes the port.
    Returns (ok, dip_now, message): ok only when the meter accepted the value AND reads back the same DIP;
    dip_now = the DIP read back from the meter (minutes, None if it could not be read).
    1P and 3P (the 3P frame differs only in the source address).
    """
    if str(meter_type).lower() not in ("1p", "3p"):
        return False, None, f"setting the DIP is not implemented for meter type {meter_type}"
    if int(minutes) != minutes or int(minutes) not in ALLOWED_DIP_MINUTES:
        return False, None, f"DIP must be one of {', '.join(str(x) for x in ALLOWED_DIP_MINUTES)} minutes"
    ser = Communication(com_port)
    try:
        accepted = set_meter_dip_1p(com_port, ser, int(minutes), meter_type)

        dip_now = parse_dip_minutes(get_meter_dip_1p(com_port, ser, meter_type))
        if not accepted:
            return False, dip_now, "the meter did not accept the new DIP"
        if dip_now is None:
            return False, None, "DIP set, but it could not be read back to confirm"
        if abs(dip_now - minutes) > 1e-9:
            return False, dip_now, f"the meter reads back DIP {dip_now:g} min, not {minutes:g} min"
        logging.info(f"[{com_port}] meter DIP is now {dip_now:g} min (confirmed by read back)")
        return True, dip_now, "ok"
    except Exception as e:
        logging.exception(f"[{com_port}] DIP set failed")
        return False, None, f"DIP set failed: {e}"
    finally:
        try:
            ser.close()
        except Exception as e:
            logging.error(f"Error occurred while closing port {com_port}: {e}")


def read_port_dip(com_port, meter_type="1P"):
    """
    Opens `com_port`, reads the meter's DIP and closes the port again.
    Called by the COM port check right after the port check passed (so the port is known to respond).
    Returns the DIP in minutes (float), or None if it could not be read.
    1P and 3P.
    """
    if str(meter_type).lower() not in ("1p", "3p"):
        logging.warning(f"[{com_port}] DIP read not implemented for meter type {meter_type}")
        return None
    ser = Communication(com_port)
    try:
        raw_dip = get_meter_dip_1p(com_port, ser, meter_type)
        dip = parse_dip_minutes(raw_dip)
        if dip is None:
            logging.error(f"[{com_port}] could not read the DIP from the meter (raw: {raw_dip})")
        else:
            logging.info(f"[{com_port}] meter DIP = {dip:g} min")
        return dip
    except Exception:
        logging.exception(f"[{com_port}] DIP read failed")
        return None
    finally:
        try:
            ser.close()
        except Exception as e:
            logging.error(f"Error occurred while closing port {com_port}: {e}")


# ---------------------------------------------------------------- relay status (control mode)
# Command GET_RELAY_STATUS = 11000 (0x2AF8). Example, same layout as the DIP read:
#   Tx aa 01 2a f8 c9 ff ff ff ff 04 04 02 2a f8 3c 33
#   Rx aa 00 c2 dc 8f 01 2a f8 c9 13 04 04 | 05 01 01 00 | 00 c6      (data = 4 bytes, then CRC)
#   data = control mode (5), control state (1 = CONNECTED), output state (1 = ON), off reason (0 = none)
GET_RELAY_STATUS = 11000
RELAY_DATA_START = 12


def get_meter_relay_1p(com_port, com, meter_type="1P"):
    """Relay status of the meter on `com_port`: {"control_mode", "control_state", "output_state", "off_reason"}
    (the 4 data bytes as numbers), or None if it could not be read."""
    logging.info(f"PORT {com_port}: Starting process for meter relay mode fetch")
    frame = build_tap_frame(GET_RELAY_STATUS, src=tap_src(meter_type))
    retryCnt = 3
    while retryCnt:
        try:
            if not com.open():
                return None
            logging.debug(f"Send Command to get relay mode for com {com_port}, attempt: {4-retryCnt}, body: {frame.hex(' ')}")
            com.send_data(frame, expected_payload_len=4)
            response = com.read_response(timeout=5)
            if response is None:
                raise ValueError("no response")
            response = bytes(response)
            logging.debug(f"Relay mode response for com {com_port}, attempt: {4-retryCnt}: {response.hex(' ')}")
            end = RELAY_DATA_START + 4
            if len(response) < end:
                raise ValueError(f"Short response ({len(response)} bytes)")
            cm, cs, out, off = response[RELAY_DATA_START:end]
            logging.info(f"PORT {com_port}: relay mode fetched: control mode {cm}, control state {cs}, "
                         f"output state {out}, off reason {off}")
            return {"control_mode": cm, "control_state": cs, "output_state": out, "off_reason": off}
        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {com_port}: Error during relay mode fetch, attempt: {3-retryCnt}, {e}")
    return None


# ---------------------------------------------------------------- set the relay mode in the meter
# Command SET_RELAY_MODE = 52303 (0xCC4F), data = command (uint16) + mode (uint8). Example (mode 5):
#   Tx aa 01 cc 4f c9 ff ff ff ff 04 04 03 cc 4f 05 39 40
#   Rx aa 00 c2 dc 8f 01 cc 4f c9 13 04 02 | e8 03 | 00 de        (e8 03 = 1000 = "ok", same answer as the DIP set)
SET_RELAY_MODE = 52303
RELAY_MODES = (0, 5)         # the modes the operator may choose


def set_meter_relay_1p(com_port, com, mode, meter_type="1P"):
    """Writes the relay control mode into the meter on `com_port`. Returns True when the meter answered "ok"."""
    logging.info(f"PORT {com_port}: Setting meter relay mode to {mode}")
    frame = build_tap_frame(SET_RELAY_MODE, mode, value_size=1, src=tap_src(meter_type))
    retryCnt = 3
    while retryCnt:
        try:
            if not com.open():
                return False
            logging.debug(f"Send Command to set relay mode for com {com_port}, attempt: {4-retryCnt}, body: {frame.hex(' ')}")
            com.send_data(frame, expected_payload_len=2)
            response = com.read_response(timeout=5)
            if response is None:
                raise ValueError("no response")
            response = bytes(response)
            logging.debug(f"Set relay mode response for com {com_port}, attempt: {4-retryCnt}: {response.hex(' ')}")
            if len(response) < 14:
                raise ValueError(f"Short response ({len(response)} bytes)")
            ack = response[12:14]
            code = int.from_bytes(ack, "big"), int.from_bytes(ack, "little")
            if ACK_OK in code:
                logging.info(f"PORT {com_port}: relay mode set to {mode} (meter answered ok)")
                return True
            logging.error(f"PORT {com_port}: meter did not accept relay mode {mode}, answer {ack.hex(' ')}")
            return False            # the meter answered but refused: do not retry
        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {com_port}: Error during relay mode set, attempt: {3-retryCnt}, {e}")
    return False


def set_port_relay_mode(com_port, mode, meter_type="1P"):
    """
    Opens `com_port`, writes the relay mode into the meter, reads it back to confirm and closes the port.
    Returns (ok, mode_now, message): ok only when the meter accepted the value AND reads back the same mode.
    1P and 3P.
    """
    if str(meter_type).lower() not in ("1p", "3p"):
        return False, None, f"setting the relay mode is not implemented for meter type {meter_type}"
    if mode not in RELAY_MODES:
        return False, None, f"relay mode must be one of {', '.join(str(x) for x in RELAY_MODES)}"
    ser = Communication(com_port)
    try:
        accepted = set_meter_relay_1p(com_port, ser, int(mode), meter_type)
        time.sleep(1.0)                      # give the meter a moment to apply the mode before reading it back
        status = get_meter_relay_1p(com_port, ser, meter_type)
        now = status["control_mode"] if status else None
        if not accepted:
            return False, now, "the meter did not accept the new relay mode"
        if now is None:
            return False, None, "relay mode set, but it could not be read back to confirm"
        if now != mode:
            return False, now, f"the meter reads back relay mode {now}, not {mode}"
        logging.info(f"[{com_port}] meter relay mode is now {now} (confirmed by read back)")
        return True, now, "ok"
    except Exception as e:
        logging.exception(f"[{com_port}] relay mode set failed")
        return False, None, f"relay mode set failed: {e}"
    finally:
        try:
            ser.close()
        except Exception as e:
            logging.error(f"Error occurred while closing port {com_port}: {e}")


def read_port_relay_mode(com_port, meter_type="1P"):
    """
    Opens `com_port`, reads the relay control mode of the meter and closes the port again.
    Returns the control mode as a number (e.g. 5), or None if it could not be read.
    1P and 3P.
    """
    if str(meter_type).lower() not in ("1p", "3p"):
        logging.warning(f"[{com_port}] relay mode read not implemented for meter type {meter_type}")
        return None
    ser = Communication(com_port)
    try:
        status = get_meter_relay_1p(com_port, ser, meter_type)
        if status is None:
            logging.error(f"[{com_port}] could not read the relay mode from the meter")
            return None
        return status["control_mode"]
    except Exception:
        logging.exception(f"[{com_port}] relay mode read failed")
        return None
    finally:
        try:
            ser.close()
        except Exception as e:
            logging.error(f"Error occurred while closing port {com_port}: {e}")


# ---------------------------------------------------------------- set the RTC (meter clock)
# Command SET_RTC = 44112 (0xAC50), data = command (uint16) + time (uint32, seconds since 1970 of the PC's local
# wall-clock time, i.e. the meter shows the same date / time as this PC). Example (2026-12-15 16:09:47):
#   Tx aa 01 ac 50 c9 ff ff ff ff 04 04 06 ac 50 6b 21 66 4b 97 75
#   Rx aa 00 98 96 81 01 ac 50 c9 13 04 02 | e8 03 | 00 0d        (e8 03 = 1000 = "ok")
SET_RTC = 44112


def set_meter_rtc_1p(com_port, com, meter_type="1P"):
    """Writes the PC's current date / time into the meter on `com_port`. Returns True when the meter answered "ok"."""
    retryCnt = 3
    while retryCnt:
        try:
            if not com.open():
                return False
            now = datetime.datetime.now()                    # fresh on every attempt
            frame = build_tap_frame(SET_RTC, calendar.timegm(now.timetuple()), src=tap_src(meter_type))
            logging.info(f"PORT {com_port}: Setting meter RTC to {now:%Y-%m-%d %H:%M:%S}")
            logging.debug(f"Send Command to set RTC for com {com_port}, attempt: {4-retryCnt}, body: {frame.hex(' ')}")
            com.send_data(frame, expected_payload_len=2)
            response = com.read_response(timeout=5)
            if response is None:
                raise ValueError("no response")
            response = bytes(response)
            logging.debug(f"Set RTC response for com {com_port}, attempt: {4-retryCnt}: {response.hex(' ')}")
            if len(response) < 14:
                raise ValueError(f"Short response ({len(response)} bytes)")
            ack = response[12:14]
            code = int.from_bytes(ack, "big"), int.from_bytes(ack, "little")
            if ACK_OK in code:
                logging.info(f"PORT {com_port}: meter RTC set (meter answered ok)")
                return True
            logging.error(f"PORT {com_port}: meter did not accept the RTC, answer {ack.hex(' ')}")
            return False            # the meter answered but refused: do not retry
        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {com_port}: Error during RTC set, attempt: {3-retryCnt}, {e}")
    return False


def set_port_rtc(com_port, meter_type="1P"):
    """Opens `com_port`, sets the meter RTC to the PC time and closes the port. Returns (ok, message)."""
    if str(meter_type).lower() not in ("1p", "3p"):
        return False, f"setting the RTC is not implemented for meter type {meter_type}"
    ser = Communication(com_port)
    try:
        if set_meter_rtc_1p(com_port, ser, meter_type):
            return True, "ok"
        return False, "the meter did not accept the RTC"
    except Exception as e:
        logging.exception(f"[{com_port}] RTC set failed")
        return False, f"RTC set failed: {e}"
    finally:
        try:
            ser.close()
        except Exception as e:
            logging.error(f"Error occurred while closing port {com_port}: {e}")


# ---------------------------------------------------------------- MD reset
# Command MD_RESET = 53102 (0xCF6E), data = command (uint16) + 0 (uint8). Example:
#   Tx aa 01 cf 6e c9 ff ff ff ff 04 04 03 cf 6e 00 a7 12
#   Rx aa 00 01 e2 40 01 cf 6e c9 13 04 02 | e8 03 | 00 de        (e8 03 = 1000 = "ok")
MD_RESET = 53102


def md_reset_1p(com_port, com, meter_type="1P"):
    """Sends the MD reset to the meter on `com_port`. Returns True when the meter answered "ok"."""
    logging.info(f"PORT {com_port}: Sending MD reset")
    frame = build_tap_frame(MD_RESET, 0, value_size=1, src=tap_src(meter_type))   # 3P: TODO_3P_DUMMY - same command number, to be confirmed with the real 3P frame
    retryCnt = 3
    while retryCnt:
        try:
            if not com.open():
                return False
            logging.debug(f"Send MD reset for com {com_port}, attempt: {4-retryCnt}, body: {frame.hex(' ')}")
            com.send_data(frame, expected_payload_len=2)
            response = com.read_response(timeout=5)
            if response is None:
                raise ValueError("no response")
            response = bytes(response)
            logging.debug(f"MD reset response for com {com_port}, attempt: {4-retryCnt}: {response.hex(' ')}")
            if len(response) < 14:
                raise ValueError(f"Short response ({len(response)} bytes)")
            ack = response[12:14]
            code = int.from_bytes(ack, "big"), int.from_bytes(ack, "little")
            if ACK_OK in code:
                logging.info(f"PORT {com_port}: MD reset done (meter answered ok)")
                return True
            logging.error(f"PORT {com_port}: meter did not accept the MD reset, answer {ack.hex(' ')}")
            return False            # the meter answered but refused: do not retry
        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {com_port}: Error during MD reset, attempt: {3-retryCnt}, {e}")
    return False


def md_reset_port(com_port, meter_type="1P"):
    """Opens `com_port`, resets the MD of the meter and closes the port. Returns True on success."""
    if str(meter_type).lower() not in ("1p", "3p"):
        logging.warning(f"[{com_port}] MD reset not implemented for meter type {meter_type}")
        return False
    ser = Communication(com_port)
    try:
        return md_reset_1p(com_port, ser, meter_type)
    except Exception:
        logging.exception(f"[{com_port}] MD reset failed")
        return False
    finally:
        try:
            ser.close()
        except Exception as e:
            logging.error(f"Error occurred while closing port {com_port}: {e}")


def read_port_energy(com_port, meter_type="1P"):
    """
    Opens `com_port`, reads the metering data and closes the port again.
    Flow: check port connectivity first, then fetch metering data.
    Returns the data dict from get_meter_energy_1p; raises RuntimeError on failure.
    (The DIP is not read here - it is read once at the COM port check, see read_port_dip.)
    1P and 3P (3P: get_meter_energy_3p, mapped to the same keys as the 1P data).
    """
    if str(meter_type).lower() not in ("1p", "3p"):
        raise NotImplementedError(f"Energy read not implemented for meter type {meter_type}")
    is3p = str(meter_type).lower() == "3p"
    logging.info(f"[{com_port}] energy read started (meter type {meter_type})")
    ser = Communication(com_port)
    try:
        # Step 1: check the port is open and the meter responds
        if check_port_connectivity(com_port, ser) is None:
            logging.error(f"[{com_port}] port check failed: port not open / meter not responding")
            raise RuntimeError(f"{com_port}: port not open / meter not responding")
        logging.info(f"[{com_port}] port check passed")
        # Step 2: fetch the metering data
        data = (get_meter_energy_3p if is3p else get_meter_energy_1p)(com_port, ser)
        if data is None:
            logging.error(f"[{com_port}] metering data fetch failed")
            raise RuntimeError(f"{com_port}: could not fetch metering data")
        if is3p:                       # same keys as the 1P data, so meter_io.ENERGY_MAP works for both
            data = dict(data, **{
                "activeHr_energy_imp": data.get("active_energy_imp"), "apparentHr_energy_imp": data.get("apparent_energy_imp"),
                "activeHr_energy_exp": data.get("active_energy_exp"), "apparentHr_energy_exp": data.get("apparent_energy_exp"),
                "reactiveHr_energy_q1": data.get("reactive_energy_q1"), "reactiveHr_energy_q2": data.get("reactive_energy_q2"),
                "reactiveHr_energy_q3": data.get("reactive_energy_q3"), "reactiveHr_energy_q4": data.get("reactive_energy_q4")})
        logging.info(f"[{com_port}] energy read finished OK")
        logging.debug(f"[{com_port}] fetched energy data: {data}")
        return data
    finally:
        try:
            ser.close()
        except Exception as e:
            logging.error(f"Error occurred while closing port {com_port}: {e}")
            pass
