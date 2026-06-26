"""
utils/logger.py
===============
Centralized logging utility for the Intelligent Traffic Classification SDN Project.

Provides:
  - get_logger(name, log_file)   → Returns a configured Logger instance
  - Colored console output (via colorlog)
  - Rotating file handler with configurable size limits
  - Structured log format with timestamp, level, module name, and message

Usage:
    from utils.logger import get_logger
    log = get_logger(__name__, "logs/controller.log")
    log.info("Controller started")
    log.debug("Flow stats received: %s", stats)
    log.error("Exception occurred", exc_info=True)
"""

import logging
import logging.handlers
import os
import sys
from pathlib import Path
from typing import Optional

# Attempt to import colorlog for colored console output
try:
    import colorlog
    _COLOR_AVAILABLE = True
except ImportError:
    _COLOR_AVAILABLE = False


# ---------------------------------------------------------------------------
# Internal Helper: Load config without circular import
# ---------------------------------------------------------------------------

def _load_log_config() -> dict:
    """Load logging section from config/settings.yaml.
    
    Falls back to sane defaults if the config cannot be parsed.
    """
    defaults = {
        "log_dir": "logs",
        "log_level": "DEBUG",
        "log_format": "%(asctime)s | %(levelname)-8s | %(name)-25s | %(message)s",
        "date_format": "%Y-%m-%d %H:%M:%S",
        "max_bytes": 10 * 1024 * 1024,  # 10 MB
        "backup_count": 5,
    }
    try:
        import yaml  # type: ignore
        config_path = Path(__file__).resolve().parent.parent / "config" / "settings.yaml"
        with open(config_path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        cfg = data.get("logging", {})
        defaults.update(cfg)
    except Exception:  # pylint: disable=broad-except
        pass  # Use defaults silently
    return defaults


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_logger(name: str, log_file: Optional[str] = None) -> logging.Logger:
    """Create and return a configured Logger.

    Parameters
    ----------
    name : str
        Logger name, typically ``__name__`` of the calling module.
    log_file : str | None
        Path to the rotating log file. If *None*, only the console handler
        is attached. If the file's parent directory does not exist it will
        be created automatically.

    Returns
    -------
    logging.Logger
        Configured logger with console (colored) and optional file handlers.
    """
    cfg = _load_log_config()
    level = getattr(logging, str(cfg.get("log_level", "DEBUG")).upper(), logging.DEBUG)
    fmt = str(cfg.get("log_format", "%(asctime)s | %(levelname)-8s | %(name)-25s | %(message)s"))
    datefmt = str(cfg.get("date_format", "%Y-%m-%d %H:%M:%S"))
    max_bytes = int(cfg.get("max_bytes", 10 * 1024 * 1024))
    backup_count = int(cfg.get("backup_count", 5))

    logger = logging.getLogger(name)

    # Prevent duplicate handlers on repeated calls (e.g. during tests)
    if logger.handlers:
        return logger

    logger.setLevel(level)
    logger.propagate = False  # Do not bubble up to root logger

    # -----------------------------------------------------------------------
    # Console Handler (colored if colorlog available)
    # -----------------------------------------------------------------------
    if _COLOR_AVAILABLE:
        color_formatter = colorlog.ColoredFormatter(
            fmt="%(log_color)s" + fmt,
            datefmt=datefmt,
            log_colors={
                "DEBUG":    "cyan",
                "INFO":     "green",
                "WARNING":  "yellow",
                "ERROR":    "red",
                "CRITICAL": "bold_red",
            },
        )
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(color_formatter)
    else:
        plain_formatter = logging.Formatter(fmt=fmt, datefmt=datefmt)
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(plain_formatter)

    console_handler.setLevel(level)
    logger.addHandler(console_handler)

    # -----------------------------------------------------------------------
    # Rotating File Handler (optional)
    # -----------------------------------------------------------------------
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)

        file_formatter = logging.Formatter(fmt=fmt, datefmt=datefmt)
        file_handler = logging.handlers.RotatingFileHandler(
            filename=str(log_path),
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        file_handler.setFormatter(file_formatter)
        file_handler.setLevel(level)
        logger.addHandler(file_handler)

    return logger


# ---------------------------------------------------------------------------
# Convenience: Module-level loggers for key subsystems
# ---------------------------------------------------------------------------

def get_controller_logger() -> logging.Logger:
    """Pre-configured logger for the Ryu controller subsystem."""
    return get_logger("sdn.controller", "logs/controller.log")


def get_ml_logger() -> logging.Logger:
    """Pre-configured logger for the ML pipeline subsystem."""
    return get_logger("sdn.ml", "logs/ml_pipeline.log")


def get_qos_logger() -> logging.Logger:
    """Pre-configured logger for the QoS policy engine."""
    return get_logger("sdn.qos", "logs/qos_engine.log")


def get_monitor_logger() -> logging.Logger:
    """Pre-configured logger for the flow stats monitor."""
    return get_logger("sdn.monitor", "logs/monitor.log")


def get_dashboard_logger() -> logging.Logger:
    """Pre-configured logger for the Flask dashboard."""
    return get_logger("sdn.dashboard", "logs/dashboard.log")


# ---------------------------------------------------------------------------
# Self-test (run directly: python utils/logger.py)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    log = get_logger("test.logger", "logs/test.log")
    log.debug("DEBUG  message — detailed diagnostic information")
    log.info("INFO   message — normal operational message")
    log.warning("WARNING message — something unexpected but non-critical")
    log.error("ERROR   message — error that needs attention")
    log.critical("CRITICAL message — severe error, system may be unstable")
    print("\n✅ Logger test complete. Check logs/test.log for the file output.")
