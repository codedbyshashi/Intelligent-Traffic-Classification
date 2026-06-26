"""
qos/policy_engine.py
=====================
QoS Policy Engine — Phase 7.

Maps predicted traffic class → QoS policy dict.
Policy dicts are read from config/qos.yaml.

Responsibilities:
  - Load QoS policies from YAML (no hardcoded values)
  - Return the policy dict for a given traffic class
  - Provide fallback "unknown" policy on any error

Usage:
    engine = QoSPolicyEngine()
    policy = engine.get_policy("voip")
    # → {"priority": 65535, "queue_id": 0, "description": "Voice over IP..."}
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import yaml

from utils.logger import get_logger
from utils.helpers import ConfigLoader

log = get_logger("sdn.qos", "logs/qos_engine.log")
cfg = ConfigLoader()

# ── Priority table (for quick reference in documentation) ─────────────────
#  Class             Priority   Queue  Schedule
#  voip              65535      0      strict
#  video_streaming   50000      1      wfq
#  gaming            45000      2      wfq
#  web_browsing      30000      3      wfq
#  cloud_storage     20000      4      wfq
#  file_transfer     15000      5      be
#  email             10000      6      be
#  background         5000      7      be
#  unknown             100      7      be
# ──────────────────────────────────────────────────────────────────────────


class QoSPolicyEngine:
    """Maps predicted traffic class to a QoS policy.

    Policies are loaded from config/qos.yaml.
    Falls back to the "unknown" policy if the class is not found.

    Parameters
    ----------
    config_path : str | None
        Path to qos.yaml. Defaults to config/ directory.
    """

    def __init__(self, config_path: Optional[str] = None) -> None:
        self._config_path = Path(
            config_path or (PROJECT_ROOT / "config" / "qos.yaml")
        )
        self._policies: Dict[str, Dict[str, Any]] = {}
        self._load()

    # ──────────────────────────────────────────────────────────────────────
    # Loading
    # ──────────────────────────────────────────────────────────────────────

    def _load(self) -> None:
        """Load QoS policies from qos.yaml."""
        if not self._config_path.exists():
            log.error("QoS config not found: %s", self._config_path)
            self._policies = self._builtin_fallback_policies()
            return

        try:
            with open(self._config_path, "r", encoding="utf-8") as fh:
                data = yaml.safe_load(fh)
            self._policies = data.get("policies", {})
            log.info("QoS policies loaded: %s", list(self._policies.keys()))
        except Exception as exc:
            log.error("Failed to load qos.yaml: %s", exc)
            self._policies = self._builtin_fallback_policies()

    # ──────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────

    def get_policy(self, traffic_class: str) -> Dict[str, Any]:
        """Return the QoS policy for *traffic_class*.

        Parameters
        ----------
        traffic_class : str
            Predicted traffic class name (e.g. "voip", "video_streaming").

        Returns
        -------
        dict
            Policy containing at minimum:
            - priority (int)
            - queue_id (int)
            - max_bandwidth_kbps (int)
            - description (str)
        """
        policy = self._policies.get(traffic_class)
        if policy is None:
            log.warning(
                "No policy for class '%s' — using fallback", traffic_class
            )
            policy = self._policies.get("unknown", self._unknown_policy())
        return dict(policy)

    def list_classes(self):
        """Return list of all configured traffic classes."""
        return list(self._policies.keys())

    def get_priority(self, traffic_class: str) -> int:
        """Shortcut: return only the priority for a given class."""
        return int(self.get_policy(traffic_class).get("priority", 100))

    def get_queue_id(self, traffic_class: str) -> int:
        """Shortcut: return the OVS queue_id for a given class."""
        return int(self.get_policy(traffic_class).get("queue_id", 7))

    # ──────────────────────────────────────────────────────────────────────
    # Fallback / Defaults
    # ──────────────────────────────────────────────────────────────────────

    @staticmethod
    def _unknown_policy() -> Dict[str, Any]:
        """Minimum fallback policy when nothing is configured."""
        return {
            "priority":            100,
            "queue_id":            7,
            "max_bandwidth_kbps":  256,
            "min_bandwidth_kbps":  16,
            "description":         "Unknown — minimum resources",
        }

    @staticmethod
    def _builtin_fallback_policies() -> Dict[str, Dict[str, Any]]:
        """Built-in policies used when qos.yaml is missing."""
        return {
            "voip":            {"priority": 65535, "queue_id": 0,
                                "max_bandwidth_kbps": 512,  "description": "VoIP"},
            "video_streaming": {"priority": 50000, "queue_id": 1,
                                "max_bandwidth_kbps": 8192, "description": "Video"},
            "gaming":          {"priority": 45000, "queue_id": 2,
                                "max_bandwidth_kbps": 2048, "description": "Gaming"},
            "web_browsing":    {"priority": 30000, "queue_id": 3,
                                "max_bandwidth_kbps": 4096, "description": "Web"},
            "file_transfer":   {"priority": 15000, "queue_id": 5,
                                "max_bandwidth_kbps": 4096, "description": "FTP"},
            "email":           {"priority": 10000, "queue_id": 6,
                                "max_bandwidth_kbps": 512,  "description": "Email"},
            "unknown":         {"priority": 100,   "queue_id": 7,
                                "max_bandwidth_kbps": 256,  "description": "Unknown"},
        }


if __name__ == "__main__":
    engine = QoSPolicyEngine()
    print("Loaded classes:", engine.list_classes())
    for cls in ["voip", "video_streaming", "gaming", "web_browsing",
                "file_transfer", "email", "unknown"]:
        p = engine.get_policy(cls)
        print(f"  {cls:20s} → priority={p['priority']:>6}  queue={p['queue_id']}")
