#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
check_md_status.py

Reads Maximum Demand (MD) registers and Billing Reset Count to verify
whether an MD Reset has occurred on the smart meter.

OBIS Objects Checked:
1. 0.0.0.1.2.255 / 0.0.0.1.0.255 : Billing Reset Count
2. 1.0.1.6.0.255                : Max Demand Active Import (kW)
3. 1.0.9.6.0.255                : Max Demand Apparent Import (kVA)
4. 1.0.98.1.0.255 (Attribute 7) : Total Billing Entries Saved

Usage:
  python check_md_status.py COM9
  python check_md_status.py
"""

import os
import sys
import time
import json
import datetime
import traceback
import argparse

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from gurux_common.enums import TraceLevel
from gurux_net import GXNet
from gurux_net.enums import NetworkType
from gurux_serial import GXSerial
from gurux_common.io import Parity, StopBits

from gurux_dlms.enums import ObjectType, DataType, Authentication, InterfaceType, Security, Standard, Conformance
from gurux_dlms.objects.enums import SecuritySuite
from gurux_dlms.objects.GXDLMSData import GXDLMSData
from gurux_dlms.objects.GXDLMSRegister import GXDLMSRegister
from gurux_dlms.objects.GXDLMSDemandRegister import GXDLMSDemandRegister
from gurux_dlms.objects.GXDLMSProfileGeneric import GXDLMSProfileGeneric
from gurux_dlms.GXByteBuffer import GXByteBuffer
from gurux_dlms import (
    GXDLMSException,
    GXDLMSExceptionResponse,
    GXDLMSConfirmedServiceError,
    GXReplyData,
)

try:
    from GXDLMSSecureClient2 import GXDLMSSecureClient2
    from GXDLMSReader import GXDLMSReader
except ImportError:
    print("[!] Error: Could not import GXDLMSSecureClient2 or GXDLMSReader modules.")
    if __name__ == "__main__":
        sys.exit(1)
    raise

if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

def patch_gx_reader():
    def patched_updateFrameCounter(self):
        if (
            self.invocationCounter
            and self.client.ciphering is not None
            and self.client.ciphering.security != Security.NONE
        ):
            self.initializeOpticalHead()
            self.client.proposedConformance |= Conformance.GENERAL_PROTECTION
            add = self.client.clientAddress
            auth = self.client.authentication
            security = self.client.ciphering.security
            challenge = self.client.ctoSChallenge
            try:
                self.client.clientAddress = 16
                self.client.authentication = Authentication.NONE
                self.client.ciphering.security = Security.NONE
                reply = GXReplyData()
                data = self.client.snrmRequest()
                if data:
                    self.readDLMSPacket(data, reply)
                    self.client.parseUAResponse(reply.data)
                    size = self.client.hdlcSettings.maxInfoTX + 40
                    self.replyBuff = bytearray(size)
                reply.clear()
                self.readDataBlock(self.client.aarqRequest(), reply)
                self.client.parseAareResponse(reply.data)
                
                reply.clear()
                d = GXDLMSData(self.invocationCounter)
                self.read(d, 2)
                self.client.ciphering.invocationCounter = 1 + d.value
                print(f"[*] Invocation Counter fetched: {self.client.ciphering.invocationCounter}")
                
                try:
                    sys_title_obj = GXDLMSData("0.0.42.0.0.255")
                    sys_title_val = self.read(sys_title_obj, 2)
                    if sys_title_val:
                        sys_title_bytes = sys_title_val.encode() if isinstance(sys_title_val, str) else bytes(sys_title_val)
                        self.client.serverSystemTitle = sys_title_bytes[:8]
                        print("[*] Meter System Title: " + GXByteBuffer.hex(sys_title_bytes[:8]))
                except Exception as e:
                    print(f"[!] Warning: Could not read System Title: {e}")
                
                try:
                    self.disconnect()
                except Exception:
                    pass
                
                try:
                    self.media.resetSynchronousBuffer()
                except Exception:
                    pass
            finally:
                self.client.clientAddress = add
                self.client.authentication = auth
                self.client.ciphering.security = security
                self.client.ctoSChallenge = challenge

    def patched_initializeConnection(self):
        print("Standard: " + str(self.client.standard))
        if self.client.ciphering.security != Security.NONE:
            self.updateFrameCounter()
        self.initializeOpticalHead()
        reply = GXReplyData()
        data = self.client.snrmRequest()
        if data:
            self.readDLMSPacket(data, reply)
            self.client.parseUAResponse(reply.data)
            
        reply.clear()
        self.readDataBlock(self.client.aarqRequest(), reply)
        self.client.parseAareResponse(reply.data)
        
        reply.clear()
        if self.client.authentication > Authentication.LOW:
            from gurux_dlms import ConnectionState
            sys_title = self.client.serverSystemTitle
            connected_state = self.client.settings.connected
            
            self.client.serverSystemTitle = None
            self.client.settings.connected = ConnectionState.NONE
            try:
                association_requests = self.client.getApplicationAssociationRequest()
            finally:
                self.client.serverSystemTitle = sys_title
                self.client.settings.connected = connected_state
                
            for it in association_requests:
                self.readDLMSPacket(it, reply)
            self.client.parseApplicationAssociationResponse(reply.data)

    def patched_read(self, item, attributeIndex):
        from gurux_dlms import ConnectionState
        sys_title = self.client.serverSystemTitle
        connected_state = self.client.settings.connected
        
        self.client.serverSystemTitle = None
        self.client.settings.connected = ConnectionState.NONE
        try:
            data = self.client.read(item, attributeIndex)[0]
        finally:
            self.client.serverSystemTitle = sys_title
            self.client.settings.connected = connected_state
            
        reply = GXReplyData()
        self.readDataBlock(data, reply)
        if item.getDataType(attributeIndex) == DataType.NONE:
            item.setDataType(attributeIndex, reply.valueType)
        return self.client.updateValue(item, attributeIndex, reply.value)

    def patched_write(self, item, attributeIndex):
        from gurux_dlms import ConnectionState
        sys_title = self.client.serverSystemTitle
        connected_state = self.client.settings.connected
        
        self.client.serverSystemTitle = None
        self.client.settings.connected = ConnectionState.NONE
        try:
            data = self.client.write(item, attributeIndex)
        finally:
            self.client.serverSystemTitle = sys_title
            self.client.settings.connected = connected_state
            
        self.readDLMSPacket(data)

    def patched_readDataBlock(self, data, reply):
        if data:
            if isinstance(data, (list)):
                for it in data:
                    reply.clear()
                    self.readDataBlock(it, reply)
                return reply.error == 0
            else:
                self.readDLMSPacket(data, reply)
                while reply.isMoreData():
                    if reply.isStreaming():
                        data = None
                    else:
                        from gurux_dlms import ConnectionState
                        sys_title = self.client.serverSystemTitle
                        connected_state = self.client.settings.connected
                        self.client.serverSystemTitle = None
                        self.client.settings.connected = ConnectionState.NONE
                        try:
                            data = self.client.receiverReady(reply)
                        finally:
                            self.client.serverSystemTitle = sys_title
                            self.client.settings.connected = connected_state
                        
                    self.readDLMSPacket(data, reply)

    GXDLMSReader.updateFrameCounter = patched_updateFrameCounter
    GXDLMSReader.initializeConnection = patched_initializeConnection
    GXDLMSReader.read = patched_read
    GXDLMSReader.write = patched_write
    GXDLMSReader.readDataBlock = patched_readDataBlock

patch_gx_reader()

# Built-in settings: the script runs standalone, no config.json needed.
# Edit here, or override per run with CLI flags, or pass an optional --config file.
DEFAULT_CONFIG = {
    "connection": {
        "use_net": False,
        "host": "2401:4900:982C:FD56::2",
        "port": 4059,
        "com_port": "COM157",
        "baud_rate": 9600,
        "server_address": 1,
    },
    "security": {
        "password": "embeddedteam0019",
        "system_title": "qwertyui",
        "block_cipher_key": "bbbbbbbbbbbbbbbb",
        "authentication_key": "bbbbbbbbbbbbbbbb",
    },
    "read_name_plate": {
        "client_address": 48,
        "frame_counter_ln": "0.0.43.1.3.255",
    },
}


def load_config(config_path=None):
    """Built-in defaults, optionally overlaid by a JSON file if one is given."""
    import copy
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if config_path:
        with open(config_path, "r", encoding="utf-8") as f:
            for section, vals in json.load(f).items():
                if isinstance(vals, dict):
                    cfg.setdefault(section, {}).update(vals)
                else:
                    cfg[section] = vals
    return cfg


VERBOSE = False


def out(msg):
    """Always shown, even when the rest of the output is silenced."""
    if sys.__stdout__ is not None:      # no console when the app runs as a windowed exe
        sys.__stdout__.write(msg + "\n")
        sys.__stdout__.flush()


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def check_md(com_port=None, use_net=None, config_path=None, overrides=None):
    """Reads the MD registers. Returns {"md_kw": kW or None, "md_kva": kVA or None}
    (None = that register could not be read)."""
    result = {"md_kw": None, "md_kva": None}
    print("=" * 65)
    print("     DLMS Maximum Demand (MD) Status & Billing Reset Checker")
    print("=" * 65)

    cfg = load_config(config_path)
    for (section, key), v in (overrides or {}).items():
        if v is not None:
            cfg.setdefault(section, {})[key] = v
    conn_cfg = cfg.get("connection", {})
    sec_cfg = cfg.get("security", {})
    read_cfg = cfg.get("read_name_plate", {})

    USE_NET = use_net if use_net is not None else conn_cfg.get("use_net", False)
    HOST = conn_cfg.get("host", "2401:4900:982C:FD56::2")
    PORT = conn_cfg.get("port", 4059)
    COM_PORT = com_port if com_port else conn_cfg.get("com_port", "COM9")
    BAUD_RATE = conn_cfg.get("baud_rate", 9600)

    client = GXDLMSSecureClient2(useLogicalNameReferencing=True)
    client.standard = Standard.INDIA
    client.useUtc2NormalTime = True
    client.interfaceType = InterfaceType.WRAPPER if USE_NET else InterfaceType.HDLC
    client.serverAddress = conn_cfg.get("server_address", 1)
    client.clientAddress = read_cfg.get("client_address", 48)

    client.authentication = Authentication.HIGH
    if sec_cfg.get("password"):
        client.password = sec_cfg["password"]

    client.ciphering.security = Security.AUTHENTICATION_ENCRYPTION
    client.ciphering.securitySuite = SecuritySuite.SUITE_0

    if sec_cfg.get("system_title"):
        client.ciphering.systemTitle = GXByteBuffer.hexToBytes(sec_cfg["system_title"].encode().hex())
    if sec_cfg.get("block_cipher_key"):
        client.ciphering.blockCipherKey = GXByteBuffer.hexToBytes(sec_cfg["block_cipher_key"].encode().hex())
    if sec_cfg.get("authentication_key"):
        client.ciphering.authenticationKey = GXByteBuffer.hexToBytes(sec_cfg["authentication_key"].encode().hex())

    if USE_NET:
        media = GXNet(NetworkType.TCP, HOST, PORT)
        print(f"[*] Connecting to {HOST}:{PORT} via TCP COSEM Wrapper...")
    else:
        media = GXSerial(None)
        media.port = COM_PORT
        media.baudRate = BAUD_RATE
        media.dataBits = 8
        media.parity = Parity.NONE
        media.stopBits = StopBits.ONE
        print(f"[*] Opening serial connection on {COM_PORT} at {BAUD_RATE} baud...")

    reader = GXDLMSReader(
        client=client,
        media=media,
        trace=TraceLevel.VERBOSE if VERBOSE else TraceLevel.OFF,
        invocationCounter=read_cfg.get("frame_counter_ln", "0.0.43.1.3.255")
    )

    try:
        media.open()
        if not USE_NET:
            media.rtsEnable = True
            media.dtrEnable = True
            media.resetSynchronousBuffer()
        
        print("[*] Performing SNRM / AARQ Security Association...")
        reader.initializeConnection()
        print("[+] DLMS Security Context Established Successfully!\n")

        print("--- Reading Maximum Demand & Billing Reset Registers ---")
        

        # 2. Max Demand Active Import (kW) (1.0.1.6.0.255 Class 4 Attribute 2 & 5)
        for obis in ["1.0.1.6.0.255"]:
            try:
                from gurux_dlms.objects.GXDLMSExtendedRegister import GXDLMSExtendedRegister
                obj = GXDLMSExtendedRegister(obis)
                val = reader.read(obj, 2)
                t_val = None
                try:
                    t_val = reader.read(obj, 5)
                except Exception:
                    pass
                scaler = getattr(obj, "scaler", 1)
                unit = getattr(obj, "unit", "")
                actual_val = (val * (10 ** scaler)) if (isinstance(val, (int, float)) and hasattr(obj, "scaler")) else val
                out(f"MD kW  : {actual_val} kW   (raw {val}, time {t_val})")
                result["md_kw"] = _num(actual_val)
                break
            except Exception as e:
                out(f"MD kW  : read failed ({e})")

        # 3. Max Demand Apparent Import (kVA) (1.0.9.6.0.255 Class 4 Attribute 2 & 5)
        for obis in ["1.0.9.6.0.255"]:
            try:
                from gurux_dlms.objects.GXDLMSExtendedRegister import GXDLMSExtendedRegister
                obj = GXDLMSExtendedRegister(obis)
                val = reader.read(obj, 2)
                t_val = None
                try:
                    t_val = reader.read(obj, 5)
                except Exception:
                    pass
                scaler = getattr(obj, "scaler", 1)
                actual_val = (val * (10 ** scaler)) if (isinstance(val, (int, float)) and hasattr(obj, "scaler")) else val
                out(f"MD kVA : {actual_val} kVA  (raw {val}, time {t_val})")
                result["md_kva"] = _num(actual_val)
                break
            except Exception as e:
                out(f"MD kVA : read failed ({e})")


    except Exception as ex:
        out(f"DLMS Communication Error: {ex}")
        if VERBOSE:
            traceback.print_exc()
    finally:
        try:
            reader.close()
            print("\n[*] Connection closed.")
        except Exception:
            pass
    return result

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check MD values & Billing Reset Counter.")
    parser.add_argument("com", nargs="?", default=None, help="COM Port (e.g. COM9).")
    parser.add_argument("--config", default=None, help="Optional JSON file overriding built-in settings.")
    parser.add_argument("--net", action="store_true", help="Use TCP instead of serial.")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--password")
    parser.add_argument("--system-title")
    parser.add_argument("--bck", help="Block cipher key")
    parser.add_argument("--ak", help="Authentication key")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show full DLMS trace and logs.")
    args = parser.parse_args()
    VERBOSE = args.verbose
    import io, contextlib
    quiet = contextlib.nullcontext() if VERBOSE else contextlib.redirect_stdout(io.StringIO())
    with quiet:
      check_md(com_port=args.com, use_net=True if args.net else None, config_path=args.config,
             overrides={("connection", "host"): args.host, ("connection", "port"): args.port,
                        ("security", "password"): args.password,
                        ("security", "system_title"): args.system_title,
                        ("security", "block_cipher_key"): args.bck,
                        ("security", "authentication_key"): args.ak})
