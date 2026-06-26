"""
utils/helpers.py
================
Shared utility functions used across all modules in the SDN project.

Provides:
  - ConfigLoader          : Thread-safe YAML config loader with caching
  - ensure_directories()  : Create all required project directories
  - format_bytes()        : Human-readable byte sizes
  - format_duration()     : Human-readable durations
  - ip_to_int()           : IP address → integer for ML features
  - protocol_to_int()     : Protocol string → integer encoding
  - get_timestamp()       : ISO-8601 timestamp string
  - safe_divide()         : Division with zero-guard
  - validate_ip()         : IP address validation
  - load_qos_policy()     : Load and return QoS policy dict
"""

import os
import re
import socket
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Union

import yaml  # type: ignore

from utils.logger import get_logger

log = get_logger(__name__, "logs/helpers.log")


# =============================================================================
# Config Loader
# =============================================================================

class ConfigLoader:
    """Thread-safe singleton YAML configuration loader with caching.

    Usage:
        cfg = ConfigLoader()
        controller_host = cfg.get("controller.host")
        all_config = cfg.config
    """

    _instance: Optional["ConfigLoader"] = None
    _lock: threading.Lock = threading.Lock()

    def __new__(cls) -> "ConfigLoader":
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._loaded = False
                cls._instance._config: Dict[str, Any] = {}
        return cls._instance

    def _load(self) -> None:
        """Load settings.yaml from the project config directory."""
        if self._loaded:
            return
        config_path = Path(__file__).resolve().parent.parent / "config" / "settings.yaml"
        try:
            with open(config_path, "r", encoding="utf-8") as fh:
                self._config = yaml.safe_load(fh) or {}
            log.info("Configuration loaded from %s", config_path)
        except FileNotFoundError:
            log.error("Config file not found: %s — using defaults", config_path)
            self._config = {}
        except yaml.YAMLError as exc:
            log.error("YAML parse error in %s: %s", config_path, exc)
            self._config = {}
        self._loaded = True

    @property
    def config(self) -> Dict[str, Any]:
        """Return the full configuration dictionary."""
        self._load()
        return self._config

    def get(self, key_path: str, default: Any = None) -> Any:
        """Access nested config values with dot-notation.

        Parameters
        ----------
        key_path : str
            Dot-separated key path, e.g. ``"controller.host"``
        default : Any
            Value returned if the key does not exist.

        Returns
        -------
        Any
            The config value or *default*.

        Example
        -------
        >>> cfg = ConfigLoader()
        >>> cfg.get("ml.test_size", 0.2)
        0.2
        """
        self._load()
        keys = key_path.split(".")
        value: Any = self._config
        for key in keys:
            if isinstance(value, dict):
                value = value.get(key)
                if value is None:
                    return default
            else:
                return default
        return value

    def reload(self) -> None:
        """Force-reload the configuration from disk."""
        with self._lock:
            self._loaded = False
            self._config = {}
        self._load()
        log.info("Configuration reloaded.")


# =============================================================================
# Directory Management
# =============================================================================

def ensure_directories(base_dir: Optional[str] = None) -> None:
    """Create all required project directories if they do not exist.

    Parameters
    ----------
    base_dir : str | None
        Project root directory. Defaults to the parent of this file.
    """
    if base_dir is None:
        base_dir = str(Path(__file__).resolve().parent.parent)

    required_dirs = [
        "controller",
        "ml",
        "dataset",
        "topology",
        "traffic",
        "qos",
        "monitor",
        "graphs",
        "models",
        "results",
        "config",
        "utils",
        "logs",
        "report",
        "presentation",
        "tests",
        "dashboard/templates",
        "dashboard/static/css",
        "dashboard/static/js",
        "docs",
    ]

    for directory in required_dirs:
        full_path = Path(base_dir) / directory
        full_path.mkdir(parents=True, exist_ok=True)

    log.info("All project directories verified / created under: %s", base_dir)


# =============================================================================
# Formatting Utilities
# =============================================================================

def format_bytes(num_bytes: Union[int, float]) -> str:
    """Convert a byte count into a human-readable string.

    Parameters
    ----------
    num_bytes : int | float

    Returns
    -------
    str
        e.g. ``"4.25 MB"``
    """
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(num_bytes) < 1024.0:
            return f"{num_bytes:6.2f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.2f} PB"


def format_duration(seconds: float) -> str:
    """Convert seconds into a human-readable duration string.

    Parameters
    ----------
    seconds : float

    Returns
    -------
    str
        e.g. ``"2h 5m 30s"``
    """
    seconds = int(seconds)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    parts = []
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


# =============================================================================
# Network Utility Functions
# =============================================================================

# Protocol name → integer mapping (used as ML feature)
_PROTOCOL_MAP: Dict[str, int] = {
    "tcp": 6,
    "udp": 17,
    "icmp": 1,
    "sctp": 132,
    "gre": 47,
    "esp": 50,
    "other": 255,
}


def ip_to_int(ip_str: str) -> int:
    """Convert a dotted-decimal IPv4 address to a 32-bit integer.

    Parameters
    ----------
    ip_str : str
        e.g. ``"192.168.1.10"``

    Returns
    -------
    int
        Integer representation, or 0 on failure.
    """
    try:
        packed = socket.inet_aton(ip_str)
        return int.from_bytes(packed, byteorder="big")
    except (socket.error, OSError):
        log.warning("Invalid IP address for conversion: %s", ip_str)
        return 0


def protocol_to_int(protocol: Union[str, int]) -> int:
    """Map a protocol name or number to its IANA protocol number.

    Parameters
    ----------
    protocol : str | int
        Protocol as string (``"tcp"``, ``"udp"``) or already an integer.

    Returns
    -------
    int
        IANA protocol number.
    """
    if isinstance(protocol, int):
        return protocol
    return _PROTOCOL_MAP.get(str(protocol).lower(), 255)


def validate_ip(ip_str: str) -> bool:
    """Return True if *ip_str* is a valid dotted-decimal IPv4 address."""
    pattern = re.compile(
        r"^(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}"
        r"(?:25[0-5]|2[0-4]\d|[01]?\d\d?)$"
    )
    return bool(pattern.match(ip_str))


# =============================================================================
# Arithmetic Utilities
# =============================================================================

def safe_divide(numerator: float, denominator: float, default: float = 0.0) -> float:
    """Division with a zero-denominator guard.

    Parameters
    ----------
    numerator : float
    denominator : float
    default : float
        Value returned when denominator is zero.

    Returns
    -------
    float
    """
    if denominator == 0:
        return default
    return numerator / denominator


# =============================================================================
# Timestamp
# =============================================================================

def get_timestamp(fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    """Return the current local time as a formatted string.

    Parameters
    ----------
    fmt : str
        strftime format string.

    Returns
    -------
    str
        Formatted timestamp, e.g. ``"2024-01-15 14:32:01"``
    """
    return datetime.now().strftime(fmt)


def get_unix_timestamp() -> float:
    """Return current Unix timestamp (seconds since epoch)."""
    return time.time()


# =============================================================================
# QoS Policy Loader
# =============================================================================

def load_qos_policy() -> Dict[str, Any]:
    """Load and return the QoS policy dictionary from config/qos_policy.yaml.

    Returns
    -------
    dict
        Nested dict keyed by traffic class name.
    """
    policy_path = Path(__file__).resolve().parent.parent / "config" / "qos_policy.yaml"
    try:
        with open(policy_path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        return data.get("qos_policies", {})
    except FileNotFoundError:
        log.error("QoS policy file not found: %s", policy_path)
        return {}
    except yaml.YAMLError as exc:
        log.error("YAML parse error in QoS policy: %s", exc)
        return {}


# =============================================================================
# Self-test
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("utils/helpers.py — Self-test")
    print("=" * 60)

    # Config loader
    cfg = ConfigLoader()
    print(f"Controller host  : {cfg.get('controller.host', 'N/A')}")
    print(f"ML test size     : {cfg.get('ml.test_size', 'N/A')}")

    # Directory creation
    ensure_directories()

    # Format utilities
    print(f"format_bytes(5_242_880) → {format_bytes(5_242_880)}")
    print(f"format_duration(7530)   → {format_duration(7530)}")

    # IP utilities
    print(f"ip_to_int('10.0.0.1')  → {ip_to_int('10.0.0.1')}")
    print(f"validate_ip('10.0.0.1')→ {validate_ip('10.0.0.1')}")
    print(f"protocol_to_int('tcp') → {protocol_to_int('tcp')}")

    # Arithmetic
    print(f"safe_divide(10, 0)     → {safe_divide(10, 0)}")
    print(f"safe_divide(10, 4)     → {safe_divide(10, 4)}")

    # Timestamp
    print(f"get_timestamp()        → {get_timestamp()}")

    # QoS policy
    policy = load_qos_policy()
    print(f"QoS classes loaded     : {list(policy.keys())}")

    print("\n✅ helpers.py self-test complete.")
