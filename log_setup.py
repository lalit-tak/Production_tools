"""Logging setup: writes to Log/dial_test_<date>.log (one file per day).

The mode comes from "log_mode" in config.json:
    "info"   normal log: what happened (default when the key is missing)
    "debug"  everything, including the raw meter frames and every test point at start
    "off"    no logging at all (no log file is written)
"""
import json
import logging
import os
from datetime import datetime

from dial_core import BASE_DIR, load_json

LOG_DIR = os.path.join(BASE_DIR, "Log")
LOG_MODES = {"debug": logging.DEBUG, "info": logging.INFO}
DEFAULT_MODE = "info"


def setup_logging(mode=None):
    """Call once at startup with the log_mode from config.json. Returns the log file path (None when off)."""
    name = str(DEFAULT_MODE if mode is None else mode).strip().lower()
    if name == "off":
        logging.disable(logging.CRITICAL)
        return None
    unknown = None
    if name not in LOG_MODES:
        unknown, name = mode, DEFAULT_MODE
    logging.disable(logging.NOTSET)
    os.makedirs(LOG_DIR, exist_ok=True)
    path = os.path.join(LOG_DIR, f"dial_test_{datetime.now():%Y-%m-%d}.log")
    root = logging.getLogger()
    if not any(isinstance(h, logging.FileHandler) and
               getattr(h, "baseFilename", "") == os.path.abspath(path)
               for h in root.handlers):
        fh = logging.FileHandler(path, encoding="utf-8")
        fh.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] [%(threadName)s] %(message)s"))
        root.addHandler(fh)
    root.setLevel(LOG_MODES[name])
    logging.info("=== Dial Test Tool started, log mode: %s, log file: %s ===", name, path)
    if unknown is not None:
        logging.warning("unknown log_mode %r in config.json - using '%s' (allowed: info, debug, off)", unknown, name)
    return path


def log_config(cfg):
    """Writes the whole config.json to the log, one line per key.
    The test point files are encrypted, so only their test point count is logged; in debug mode
    every test point is logged too (that puts their values into the plain-text log)."""
    logging.info("--- config.json ---")
    for key, value in cfg.items():
        logging.info("config  %s = %s", key, json.dumps(value, ensure_ascii=False))
    for kind, fname in cfg.get("test_points", {}).items():
        try:
            tps = load_json(fname)
        except Exception as e:  # noqa: BLE001
            logging.error("config  %s test points: %s could not be read: %s", kind, fname, e)
            continue
        logging.info("config  %s test points in %s: %d", kind, fname, len(tps))
        if logging.getLogger().isEnabledFor(logging.DEBUG):
            for i, tp in enumerate(tps, 1):
                logging.debug("config  %s test point %d = %s", kind, i, json.dumps(tp, ensure_ascii=False))
    logging.info("--- end of config ---")
