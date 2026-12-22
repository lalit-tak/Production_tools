import logging
import datetime
import time
import threading
from threading import Thread

import serial

from scripts.utils.communication import Communication

# from Test_cases_verificationClass import TestCase
from scripts.Test_cases_verificationClass import TestCase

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


def check_meter_mode(com_port, com, meter_mode='3p'):
    """
    Returns the metering mode of the meter on `com_port`: "Forward" or "Net".
    meter_type: "1P" or "3P".
    TODO: read the real mode from the meter. For now every port is "Forward".
    """
    logging.info(f"PORT {com_port}: Starting process for Meter mode fetch")
    retryCnt = 3
    while (retryCnt):
        try:
            if not com.open():
                return None

            # Frame to send the command to get meter mode
            if meter_mode.lower() == '1p':
                body = bytes([
                    0xaa, 0x1, 0xcb, 0x4d, 0xc9,
                    0xff, 0xff, 0xff, 0xff,
                    0x4, 0x4, 0x2, 0xcb, 0x4d, 0x30, 0x41
                ])
            else:
                body = bytes([
                    0xaa, 0x1, 0x4e, 0x47, 0xc9,
                    0xff, 0xff, 0xff, 0xff,
                    0x4, 0x4, 0x2, 0xcb, 0x4d, 0xd8, 0x6d
                ])


            # Send the data
            logging.debug(f"Send Command to get Meter Mode for com {com_port}, attempt: {4-retryCnt}, body: {body}")
            com.send_data(body, expected_payload_len=2)
            logging.debug(f"send data to get Meter Mode for com {com_port}, attempt: {4-retryCnt}")

            # Wait for response
            response = com.read_response(timeout=5)
            logging.debug(f"Reading response for get Meter Mode for com {com_port}, attempt: {4-retryCnt}, response: {response}")
            MODE_INDEX = 12

            resp = bytes(response)
            if len(resp) <= MODE_INDEX:
                raise ValueError(f"Short response ({len(resp)} bytes): {resp.hex(' ')}")

            mode_value = resp[MODE_INDEX]          # int -> 0 for 0x00
            meter_mode = {0: "Forward", 1: "Net"}.get(mode_value, f"Unknown({mode_value})")
            logging.info(f"Meter Mode for com {com_port}, attempt: {4-retryCnt}, raw: 0x{mode_value:02x}, decimal:{mode_value}, mode: {meter_mode}")

            return meter_mode

        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {com_port}: Error during Meter Mode fetch, {e}")        
    return None


def get_pcb_serial_number(com_port, com, meter_mode = '3p'):
    """
    Returns the PCB serial number read from the meter on `com_port`.
    Returns None if the serial number could not be read.
    """
    logging.info(f"PORT {com_port}: Starting process for Main PCB Serial number fetch")
    retryCnt = 3
    while (retryCnt):
        try:
            if not com.open():
                return None

            # Frame to send the command to get main pcb number
            if meter_mode.lower() == '1p':
                body = bytes([
                    0xaa, 0x1, 0xc7, 0x52, 0xc9,
                    0xff, 0xff, 0xff, 0xff,
                    0x4, 0x4, 0x8, 0xc7, 0x52, 0x0,
                    0x0, 0x5, 0x60, 0x0, 0x1e, 0x20, 0x8f
                ])
            else:
                body = bytes([
                    0xaa, 0x1, 0x4e, 0x47, 0xc9,
                    0xff, 0xff, 0xff, 0xff,
                    0x4, 0x4, 0x8, 0xc7, 0x52, 0x0,
                    0x0, 0xc, 0x7, 0x0, 0x1e, 0xae, 0x8d
                ])

            # Send the data
            logging.debug(f"Send Command to get Main PCB Serial Number for com {com_port}, attempt: {4-retryCnt}, body: {body}")
            com.send_data(body, expected_payload_len=2)
            logging.debug(f"send data to get Main PCB Serial Number for com {com_port}, attempt: {4-retryCnt}")

            # Wait for response
            response = com.read_response(timeout=5)
            logging.debug(f"Reading response for com {com_port}, attempt: {4-retryCnt}, response: {response}")
            start_index = 12
            end_index = 39

            # Extract serial bytes
            serial_bytes = response[start_index:end_index]
            logging.debug(f"Successfully fetched Main PCB Serial number for com {com_port}, attempt: {4-retryCnt}, serial_bytes: {serial_bytes}")
            serial_num = serial_bytes.replace(b'\x00', b'').decode('ascii')
            logging.info(f"Main PCB Serial Number: {serial_num}, for com {com_port}, attempt: {4-retryCnt}")
            return serial_num

        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {com_port}: Error during Main PCB Serial number fetch, {e}")        
    return None

def get_meter_serial_number(serial_port, com, meter_mode = '3p'):
    logging.info(f"PORT {serial_port}: Starting process for Meter Serial number fetch")
    retryCnt = 3
    while (retryCnt):
        try:
            if not com.open():
                return None

            # Frame to send the command to get meter serial number
            if meter_mode.lower() == '1p':
                body = bytes([
                    0xaa, 0x1, 0x4e, 0xb8, 0xc9,
                    0xff, 0xff, 0xff, 0xff,
                    0x4, 0x4, 0x2, 0x4e, 0xb8, 0xd9, 0x1 
                ])
            else:
                body = bytes([
                    0xaa, 0x1, 0x4e, 0x47, 0xc9,
                    0xff, 0xff, 0xff, 0xff,
                    0x4, 0x4, 0x2, 0x4e, 0xb8, 0xe4, 0xf3
                ])

            # Send the data
            logging.debug(f"Send Command to get Meter Serial Number, attempt: {4-retryCnt}, body: {body}, com: {serial_port}")
            com.send_data(body, expected_payload_len=2)
            logging.debug(f"\nSend Command to get Meter Serial Number, attempt: {4-retryCnt}, com: {serial_port}")
            # Wait for response
            response = com.read_response(timeout=5)
            logging.debug(f"\nReading response, attempt: {4-retryCnt}, com: {serial_port}, response: {response}")
            serial_bytes = response[12:16]
            logging.debug(f"\nSuccessfully fetched Meter Serial Number, attempt: {4-retryCnt}, com: {serial_port}, serial_bytes: {serial_bytes}")

            decimal_values = int.from_bytes(serial_bytes, byteorder='big')
            logging.info(f"PORT {serial_port}, Meter Serial Number: {decimal_values} for com: {serial_port}, attempt: {4-retryCnt}")
            return decimal_values
        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {serial_port}: Error during Meter Serial number fetch, {e}")
    return None
    
def check_port_connectivity(serial_port, com):
    """
    Returns True if the port is open and responding, False otherwise.
    """
    logging.info(f"PORT {serial_port}: Starting process for Meter Live Version fetch to check com port connectivity")
    retryCnt = 3
    while (retryCnt):
        try:
            if not com.open():
                com.fail_kind = "port"            # the COM port itself could not be opened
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
            if response is None:                      # nothing came back: the meter is silent (not a port problem)
                com.fail_kind = "no_response"
                raise ValueError("no response from the meter (timeout 5 s)")

            # Extract serial bytes
            logging.debug(f"Check com port connectivity response: {response}, attempt: {4-retryCnt}, com: {serial_port}")
            live_version = int.from_bytes(response[14:16], 'big')
            logging.info(f"Meter Live Version: {live_version} for com: {serial_port}, attempt: {4-retryCnt}")
            return live_version

        except Exception as e:
            retryCnt -= 1
            logging.error(f"PORT {serial_port}: Error during Meter Live Version fetch, {e}")
    return None

def _check_one_port(com_port, results, abort_flag, main_pcb_sfg_prefix, meter_type=None):
    """
    Runs the connectivity + serial-number check for a single port and
    writes into the shared `results` dict:

        results[com_port] = {
            "checks": {"port_open": "pass"/"fail", "pcba_serial": "<serial or ''>"},
            "status": "PASS" / "FAIL",
            "reason": "..."   # only set on fail
        }
    """
    results[com_port] = {"checks": {}, "status": "UNKNOWN", "reason": ""}

    try:
        ser = Communication(com_port)
        logging.info(f"[{com_port}] meter type: {meter_type}")  # "1P" / "3P"
        if not ser:
            results[com_port]["status"] = "FAIL"
            results[com_port]["reason"] = "unable to open port"
            return

        start_time = datetime.datetime.now()
        logging.info(f"[{com_port}] check started at {start_time}")

        
        # --- Check port connectivity ---
        check_port = check_port_connectivity(com_port, ser)
        if check_port is None:
            results[com_port]["status"] = "fail"
            if getattr(ser, "fail_kind", "") == "port":
                results[com_port]["kind"] = "port"
                results[com_port]["reason"] = "COM port could not be opened (in use by another program, or unplugged)"
            else:
                results[com_port]["kind"] = "no_response"
                results[com_port]["reason"] = "COM port is available, but no meter is connected to it (no data received) - check the meter cable and power"
            abort_flag.set()
            logging.info(f"[{com_port}] closing serial port")
            ser.close()
            return

        # --- Get PCBA serial number ---
        pcb_serial_number = get_pcb_serial_number(com_port, ser, meter_type)
        if pcb_serial_number is None:
            results[com_port]["checks"]["pcba_serial"] = ""
            results[com_port]["status"] = "fail"
            results[com_port]["kind"] = "pcb_serial"
            results[com_port]["reason"] = "Meter answered, but the PCBA serial number could not be read"
            abort_flag.set()
            logging.info(f"[{com_port}] closing serial port")
            ser.close()
            return
        else:
            # no prefix check: any PCBA serial that could be read is accepted
            results[com_port]["checks"]["pcba_serial"] = str(pcb_serial_number)

        # --- Get Meter serial number ---
        meter_serial_number = get_meter_serial_number(com_port, ser, meter_type)
        if meter_serial_number is None:
            results[com_port]["checks"]["meter_serial"] = ""
            results[com_port]["status"] = "fail"
            results[com_port]["kind"] = "meter_serial"
            results[com_port]["reason"] = "Meter answered, but the meter serial number could not be read"
            abort_flag.set()
            logging.info(f"[{com_port}] closing serial port")
            ser.close()
            return
        else:
            results[com_port]["checks"]["meter_serial"] = str(meter_serial_number)

        # Get meter mode (Forward / Net) - currently hardcoded to "Forward" for all ports
        meter_mode = check_meter_mode(com_port, ser, meter_type)
        if meter_mode is None:
            results[com_port]["status"] = "fail"
            results[com_port]["kind"] = "mode"
            results[com_port]["reason"] = "Meter answered, but the meter mode (Forward / Net) could not be read"
            abort_flag.set()
            logging.info(f"[{com_port}] closing serial port")
            ser.close()
            return
        else:
            results[com_port]["checks"]["meter_mode"] = meter_mode
            results[com_port]["status"] = "pass"

        end_time = datetime.datetime.now()
        logging.info(f"[{com_port}] check finished at {end_time} (took {end_time - start_time})")

        checks = results[com_port]["checks"]
        if any(v == "fail" for v in checks.values()):
            reason = "; ".join(
                CHECK_FAIL_MESSAGES.get(name, name)
                for name, v in checks.items() if v == "fail"
            )
            results[com_port]["status"] = "fail"
            results[com_port]["reason"] = reason
        elif results[com_port]["status"].lower() != "fail":
            results[com_port]["status"] = "pass"

    except serial.SerialException as e:
        results[com_port]["status"] = "fail"
        results[com_port]["kind"] = "port"
        results[com_port]["reason"] = f"COM port could not be opened ({com_port} not found or in use)"
        logging.error(f"[{com_port}] SerialException: {e}")
    except Exception as e:
        logging.error(f"[{com_port}] Exception in _check_one_port: {e}")
        results[com_port]["status"] = "fail"
        results[com_port]["kind"] = "exception"
        results[com_port]["reason"] = f"Communication error: {e}"

def _test_ports(pending_ports, port_id, main_pcb_sfg_prefix, meter_type=None):
    """
    pending_ports: dict of {com_port: True} - the ports to check this round.

    Returns: {com_port: {"checks": {...}, "status": "PASS"/"FAIL", "reason": "..."}}
    """
    results = {}
    abort_flag = threading.Event()
    threads = {}

    logging.info(f"Starting COM Port Testing on ports: {list(pending_ports.keys())}")

    for port in pending_ports:
        t = StoppableThread(
            target=_check_one_port,
            args=(port, results, abort_flag, main_pcb_sfg_prefix, meter_type),
        )
        threads[port] = t

    for t in threads.values():
        t.start()
    for t in threads.values():
        t.join()

    logging.info(f"COM Port Testing round completed with results: {results}")
    return results

def run_com_check(ports, MAIN_PCB_SFG_PREFIX, meter_type=None):
    """
    Entry point called directly by the Smart Manufacturing Suite GUI.
    See module docstring for the calling contract and return shape.
    """
    port_id = DEFAULT_PORT_ID
    main_pcb_sfg_prefix = MAIN_PCB_SFG_PREFIX

    # dict-based "still needs checking" tracking, replacing the old
    # retry_list / current_ports list juggling
    pending_ports = {p: True for p in ports}

    # com_port -> {"status": "pass"/"fail", "pcb_serial": "..."}
    final_status = {}

    round_num = 0
    while pending_ports and round_num < MAX_RETRY_ROUNDS:
        round_num += 1
        raw_results = _test_ports(pending_ports, port_id, main_pcb_sfg_prefix, meter_type)

        still_failing = {}
        for port in pending_ports:
            info = raw_results.get(
                port, {"status": "fail", "reason": "no result returned", "checks": {}}
            )
            status = "pass" if info.get("status") == "pass" else "fail"
            pcb_serial = info.get("checks", {}).get("pcba_serial", "") or ""

            checks = info.get("checks", {})
            final_status[port] = {
                "status": status,
                "pcb_serial": pcb_serial,
                "meter_serial": checks.get("meter_serial", "") or "",
                "meter_mode": checks.get("meter_mode", "") or "",
                "reason": info.get("reason", "") if status == "fail" else "",
                "kind": info.get("kind", "") if status == "fail" else "",
            }
            if status == "fail":
                still_failing[port] = True

        if still_failing:
            logging.info(
                f"Round {round_num}/{MAX_RETRY_ROUNDS}: "
                f"{len(still_failing)} port(s) still failing: {list(still_failing.keys())}"
            )
        pending_ports = still_failing

    # anything still pending after MAX_RETRY_ROUNDS is a final fail
    for port in pending_ports:
        final_status[port]["status"] = "fail"       # keeps pcb_serial / meter_serial / meter_mode

    return final_status

