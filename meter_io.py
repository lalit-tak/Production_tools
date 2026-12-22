"""Meter access layer.
DlmsMeterIO - real meters. Plug your existing DLMS/HDLC read code into the
              marked TODOs; the UI only calls the 5 methods below.
All methods are called from worker threads (one thread per COM port).
"""
import logging
import random
import threading
import time

from dial_core import REG_KEYS, REG_DOSAGE


class MeterIO:
    def open_port(self, port, meter_type="1P") -> bool: ...    # meter_type: "1P" / "3P"
    def is_on(self, port) -> bool: ...
    def read_serial(self, port, meter_type="1P") -> str: ...
    def read_meter_serial(self, port, meter_type="1P") -> str: ...
    def read_mode(self, port, meter_type="1P") -> str: ...   # "Forward" or "Net"
    def read_dip(self, port, meter_type="1P") -> float: ...  # DIP in minutes, None if it could not be read
    def read_relay_mode(self, port, meter_type="1P") -> int: ...  # relay control mode, None if it could not be read
    def set_dip(self, port, minutes, meter_type="1P"): ...   # -> (ok, dip read back, message)
    def set_relay_mode(self, port, mode, meter_type="1P"): ...  # -> (ok, mode read back, message)
    def set_rtc(self, port, meter_type="1P"): ...   # -> (ok, message): meter clock = PC time
    def md_reset(self, port) -> bool: ...   # reset the MD of the meter, True when accepted
    def read_registers(self, port, mode, with_md=False, md_keys=None) -> dict: ...  # {reg_key: float or None}
    def begin_run(self, tp): """Called when bench is ready (sim uses it)."""
    def cancel_run(self): """Called when a test is stopped (sim uses it)."""
    def close_all(self): ...


# ----------------------------------------------------------------- real meters
class DlmsMeterIO(MeterIO):
    """Real meters. Port check, PCBA serial and mode come from scripts/check_com/check_ports.py.
    Registers are still a TODO."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.prefix = cfg.get("main_pcb_sfg_prefix", "R161")
        self.clients = {}
        self.results = {}          # port -> {"status": "pass"/"fail", "pcb_serial": "..."}
        self.types = {}            # port -> "1P" / "3P"

    def open_port(self, port, meter_type="1P"):
        self.types[port] = meter_type
        # check_ports opens the port, checks connectivity and reads the PCBA serial in one go
        from scripts.check_com import check_ports
        res = check_ports.run_com_check([port], self.prefix, meter_type).get(port, {})
        self.results[port] = res
        return res.get("status") == "pass"

    def is_on(self, port):
        return self.results.get(port, {}).get("status") == "pass"

    def fail_reason(self, port):
        """Why the COM port check failed (no response / port not opened / ...), "" when it passed."""
        return self.results.get(port, {}).get("reason", "")

    def read_serial(self, port, meter_type="1P"):
        return self.results.get(port, {}).get("pcb_serial", "")

    def read_meter_serial(self, port, meter_type="1P"):
        return self.results.get(port, {}).get("meter_serial", "")

    def read_mode(self, port, meter_type="1P"):
        return self.results.get(port, {}).get("meter_mode", "")

    def read_dip(self, port, meter_type="1P"):
        """Reads the meter's DIP (minutes) - done once per meter, in the COM port check, right after the port check."""
        from scripts.meter_energy import energy
        dip = energy.read_port_dip(port, meter_type)
        if dip is None:
            logging.error(f"[{port}] DIP not read from the meter - MD cannot be calculated for it")
        return dip

    def read_relay_mode(self, port, meter_type="1P"):
        """Reads the relay control mode of the meter (e.g. 5) - done in the COM port check, after the DIP."""
        from scripts.meter_energy import energy
        return energy.read_port_relay_mode(port, meter_type)

    def set_relay_mode(self, port, mode, meter_type="1P"):
        """Writes the relay mode (0 or 5) into the meter and reads it back. Returns (ok, mode_now, message)."""
        from scripts.meter_energy import energy
        return energy.set_port_relay_mode(port, mode, meter_type)

    def set_dip(self, port, minutes, meter_type="1P"):
        """Writes the DIP (minutes) into the meter and reads it back. Returns (ok, dip_now, message)."""
        from scripts.meter_energy import energy
        return energy.set_port_dip(port, minutes, meter_type)

    # register key -> field in scripts.meter_energy.energy.get_meter_energy_1p data
    # (Hr values, matching the "Hr ... Energy" labels). MD registers are not
    # provided by the meter -> None (shows NA). The meter now reports each
    # quadrant directly, so no lag/lead logic is needed here.
    ENERGY_MAP = {
        "kwh_imp":   "activeHr_energy_imp",
        "kvah_imp":  "apparentHr_energy_imp",
        "kvarh_q1":  "reactiveHr_energy_q1",
        "kvarh_q4":  "reactiveHr_energy_q4",
        "kwh_exp":   "activeHr_energy_exp",
        "kvah_exp":  "apparentHr_energy_exp",
        "kvarh_q3":  "reactiveHr_energy_q3",
        "kvarh_q2":  "reactiveHr_energy_q2",
    }

    def set_rtc(self, port, meter_type="1P"):
        """Sets the meter clock (RTC) to the PC date / time. Returns (ok, message)."""
        from scripts.meter_energy import energy
        return energy.set_port_rtc(port, meter_type)

    def md_reset(self, port):
        """Resets the MD of the meter. Returns True when the meter accepted it."""
        from scripts.meter_energy import energy
        return energy.md_reset_port(port, self.types.get(port, "1P"))

    def read_registers(self, port, mode, with_md=False, md_keys=None):
        """Energy registers; with_md=True also reads the MD of the meter and stores the MD registers in `md_keys`
        (the md_kw_imp / md_kva_imp / md_kw_exp / md_kva_exp the test point checks); None = import only."""
        from scripts.meter_energy import energy
        # port check, then metering fetch; raises RuntimeError on either failure
        try:
            data = energy.read_port_energy(port, self.types.get(port, "1P"))
        except Exception:
            logging.exception(f"[{port}] read_registers failed")
            raise
        regs = {k: data.get(self.ENERGY_MAP[k]) if k in self.ENERGY_MAP else None for k in REG_KEYS}
        # MD is read from the meter itself (not derived from the energy): command 0xCB67, see energy.get_meter_md_1p
        if with_md:
            md = self.read_md(port)
            for k in (md_keys if md_keys is not None else ("md_kw_imp", "md_kva_imp")):
                regs[k] = md.get(k)
        return regs

    def read_md(self, port):
        """MD of the meter {"md_kw_imp", "md_kva_imp", "md_kw_exp", "md_kva_exp"} (kW / kVA); None for a value that could not be read.
        Read with the meter's own command 0xCB67 over the serial port (no DLMS / Gurux)."""
        from scripts.meter_energy import energy
        try:
            md = energy.read_port_md(port, self.types.get(port, "1P"))
        except Exception:
            logging.exception(f"[{port}] MD read failed")
            md = {}
        logging.info(f"[{port}] MD read: {md}")
        return {k: md.get(k) for k in ("md_kw_imp", "md_kva_imp", "md_kw_exp", "md_kva_exp")}

    def close_all(self):
        for c in self.clients.values():
            try:
                c.close()
            except Exception:
                pass
        self.clients.clear()


def make_io(cfg):
    return DlmsMeterIO(cfg)
