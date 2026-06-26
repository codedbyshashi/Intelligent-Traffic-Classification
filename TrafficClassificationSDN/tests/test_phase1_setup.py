"""
tests/test_phase1_setup.py
===========================
Unit tests for Phase 1 — Environment Setup & Project Scaffold.

Tests:
  - Logger creation and file output
  - ConfigLoader loads settings.yaml correctly
  - All project directories exist
  - Helper utility functions return correct values
  - QoS policy loads correctly

Run:
    pytest tests/test_phase1_setup.py -v
"""

import os
import sys
import tempfile
import logging
from pathlib import Path

# ---------------------------------------------------------------------------
# Ensure project root is on sys.path
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pytest

from utils.logger import get_logger
from utils.helpers import (
    ConfigLoader,
    ensure_directories,
    format_bytes,
    format_duration,
    ip_to_int,
    protocol_to_int,
    validate_ip,
    safe_divide,
    get_timestamp,
    load_qos_policy,
)


# =============================================================================
# Logger Tests
# =============================================================================

class TestLogger:
    """Tests for the centralized logger utility."""

    def test_get_logger_returns_logger(self) -> None:
        """get_logger() should return a logging.Logger instance."""
        log = get_logger("test.logger_returns")
        assert isinstance(log, logging.Logger)

    def test_logger_has_handlers(self) -> None:
        """Logger should have at least one handler (console)."""
        log = get_logger("test.logger_handlers")
        assert len(log.handlers) >= 1

    def test_logger_with_file(self, tmp_path: Path) -> None:
        """Logger with file path should create the log file on first write."""
        log_file = str(tmp_path / "test_output.log")
        log = get_logger("test.logger_file", log_file=log_file)
        log.info("Test message from pytest")
        assert Path(log_file).exists(), "Log file should be created after first write"

    def test_logger_file_contains_message(self, tmp_path: Path) -> None:
        """Written log messages should appear in the log file."""
        log_file = str(tmp_path / "test_content.log")
        log = get_logger("test.logger_content", log_file=log_file)
        log.info("SENTINEL_MESSAGE_12345")
        content = Path(log_file).read_text(encoding="utf-8")
        assert "SENTINEL_MESSAGE_12345" in content

    def test_logger_level_debug(self) -> None:
        """Logger level should be DEBUG by default."""
        log = get_logger("test.logger_level")
        assert log.level <= logging.DEBUG


# =============================================================================
# ConfigLoader Tests
# =============================================================================

class TestConfigLoader:
    """Tests for the thread-safe YAML config loader."""

    def test_config_is_dict(self) -> None:
        """config property should return a non-empty dict."""
        cfg = ConfigLoader()
        assert isinstance(cfg.config, dict)
        assert len(cfg.config) > 0

    def test_get_controller_host(self) -> None:
        """Should retrieve controller.host from settings.yaml."""
        cfg = ConfigLoader()
        host = cfg.get("controller.host")
        assert host is not None, "controller.host must be in settings.yaml"
        assert isinstance(host, str)

    def test_get_ml_test_size(self) -> None:
        """ml.test_size should be a float between 0 and 1."""
        cfg = ConfigLoader()
        val = cfg.get("ml.test_size")
        assert val is not None
        assert 0.0 < float(val) < 1.0

    def test_get_missing_key_returns_default(self) -> None:
        """Accessing a nonexistent key should return the default value."""
        cfg = ConfigLoader()
        result = cfg.get("nonexistent.key.deep", default="fallback")
        assert result == "fallback"

    def test_get_traffic_classes(self) -> None:
        """traffic.traffic_classes should be a non-empty list."""
        cfg = ConfigLoader()
        classes = cfg.get("traffic.traffic_classes")
        assert isinstance(classes, list)
        assert len(classes) >= 9

    def test_singleton_behavior(self) -> None:
        """Two ConfigLoader instances should be the same object."""
        cfg1 = ConfigLoader()
        cfg2 = ConfigLoader()
        assert cfg1 is cfg2


# =============================================================================
# Directory Tests
# =============================================================================

class TestDirectories:
    """Tests to verify required project directories exist."""

    REQUIRED_DIRS = [
        "controller", "ml", "dataset", "topology", "traffic",
        "qos", "monitor", "graphs", "models", "results",
        "config", "utils", "logs", "report", "presentation",
        "tests", "docs", "dashboard",
    ]

    def test_all_required_dirs_exist(self) -> None:
        """All required project directories should exist."""
        ensure_directories(str(PROJECT_ROOT))
        missing = []
        for d in self.REQUIRED_DIRS:
            full = PROJECT_ROOT / d
            if not full.is_dir():
                missing.append(d)
        assert not missing, f"Missing directories: {missing}"

    def test_config_files_exist(self) -> None:
        """settings.yaml and qos_policy.yaml must exist."""
        assert (PROJECT_ROOT / "config" / "settings.yaml").exists()
        assert (PROJECT_ROOT / "config" / "qos_policy.yaml").exists()


# =============================================================================
# Helper Function Tests
# =============================================================================

class TestHelpers:
    """Tests for shared helper utility functions."""

    # --- format_bytes ---

    def test_format_bytes_bytes(self) -> None:
        assert "B" in format_bytes(512)

    def test_format_bytes_kilobytes(self) -> None:
        assert "KB" in format_bytes(2048)

    def test_format_bytes_megabytes(self) -> None:
        assert "MB" in format_bytes(5 * 1024 * 1024)

    def test_format_bytes_gigabytes(self) -> None:
        assert "GB" in format_bytes(3 * 1024 ** 3)

    # --- format_duration ---

    def test_format_duration_seconds(self) -> None:
        assert "s" in format_duration(45)

    def test_format_duration_minutes(self) -> None:
        result = format_duration(125)
        assert "m" in result and "s" in result

    def test_format_duration_hours(self) -> None:
        result = format_duration(7530)
        assert "h" in result

    # --- ip_to_int ---

    def test_ip_to_int_loopback(self) -> None:
        # 127.0.0.1 → 2130706433
        assert ip_to_int("127.0.0.1") == 2130706433

    def test_ip_to_int_all_zeros(self) -> None:
        assert ip_to_int("0.0.0.0") == 0

    def test_ip_to_int_broadcast(self) -> None:
        # 255.255.255.255 → 4294967295
        assert ip_to_int("255.255.255.255") == 4294967295

    def test_ip_to_int_invalid(self) -> None:
        assert ip_to_int("not_an_ip") == 0

    # --- protocol_to_int ---

    def test_protocol_tcp(self) -> None:
        assert protocol_to_int("tcp") == 6

    def test_protocol_udp(self) -> None:
        assert protocol_to_int("udp") == 17

    def test_protocol_icmp(self) -> None:
        assert protocol_to_int("icmp") == 1

    def test_protocol_already_int(self) -> None:
        assert protocol_to_int(6) == 6

    def test_protocol_unknown(self) -> None:
        assert protocol_to_int("xyz") == 255

    # --- validate_ip ---

    def test_validate_ip_valid(self) -> None:
        assert validate_ip("192.168.1.100") is True

    def test_validate_ip_invalid(self) -> None:
        assert validate_ip("999.999.999.999") is False

    def test_validate_ip_empty(self) -> None:
        assert validate_ip("") is False

    # --- safe_divide ---

    def test_safe_divide_normal(self) -> None:
        assert safe_divide(10.0, 4.0) == pytest.approx(2.5)

    def test_safe_divide_by_zero(self) -> None:
        assert safe_divide(10.0, 0.0) == 0.0

    def test_safe_divide_custom_default(self) -> None:
        assert safe_divide(5.0, 0.0, default=-1.0) == -1.0

    # --- get_timestamp ---

    def test_get_timestamp_returns_string(self) -> None:
        ts = get_timestamp()
        assert isinstance(ts, str)
        assert len(ts) > 0

    def test_get_timestamp_custom_format(self) -> None:
        ts = get_timestamp("%Y")
        assert ts.isdigit()
        assert len(ts) == 4


# =============================================================================
# QoS Policy Tests
# =============================================================================

class TestQoSPolicy:
    """Tests for QoS policy loading and structure."""

    EXPECTED_CLASSES = {
        "voip", "video_streaming", "gaming", "web_browsing",
        "cloud_storage", "file_transfer", "email", "background", "unknown",
    }

    def test_qos_policy_loads(self) -> None:
        """load_qos_policy() should return a non-empty dict."""
        policy = load_qos_policy()
        assert isinstance(policy, dict)
        assert len(policy) > 0

    def test_qos_policy_has_all_classes(self) -> None:
        """All 9 traffic classes must be present in the policy."""
        policy = load_qos_policy()
        missing = self.EXPECTED_CLASSES - set(policy.keys())
        assert not missing, f"Missing QoS classes: {missing}"

    def test_qos_voip_has_highest_priority(self) -> None:
        """VoIP must have the highest priority value."""
        policy = load_qos_policy()
        voip_priority = policy["voip"]["priority"]
        for cls, rules in policy.items():
            if cls != "voip":
                assert voip_priority >= rules["priority"], \
                    f"VoIP priority ({voip_priority}) must be >= {cls} priority ({rules['priority']})"

    def test_qos_each_class_has_required_keys(self) -> None:
        """Every traffic class must define all required QoS fields."""
        required_keys = {"priority", "queue_id", "max_bandwidth_kbps",
                         "min_bandwidth_kbps", "scheduling", "dscp_mark"}
        policy = load_qos_policy()
        for cls, rules in policy.items():
            missing = required_keys - set(rules.keys())
            assert not missing, f"Class '{cls}' missing keys: {missing}"

    def test_qos_bandwidth_min_lt_max(self) -> None:
        """min_bandwidth_kbps must always be < max_bandwidth_kbps."""
        policy = load_qos_policy()
        for cls, rules in policy.items():
            assert rules["min_bandwidth_kbps"] < rules["max_bandwidth_kbps"], \
                f"Class '{cls}': min_bw must be < max_bw"
