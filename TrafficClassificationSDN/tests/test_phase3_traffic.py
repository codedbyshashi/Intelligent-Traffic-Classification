"""
tests/test_phase3_traffic.py
==============================
Unit tests for Phase 3 — Traffic Generation.

Tests:
  - FlowRecord has all 25+ required fields
  - Each traffic profile generates correct traffic class label
  - Feature vector has correct length
  - TrafficGenerator produces correct number of flows
  - CSV output has correct columns
  - IperfResult dataclass is correct
  - Config files traffic.yaml loads correctly

Run:
    pytest tests/test_phase3_traffic.py -v
"""

import csv
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pytest

from traffic.traffic_generator import (
    FlowRecord,
    TrafficClass,
    TrafficGenerator,
    VoIPProfile,
    VideoStreamingProfile,
    WebBrowsingProfile,
    GamingProfile,
    FileTransferProfile,
    EmailProfile,
    CloudStorageProfile,
    BackgroundProfile,
    UnknownProfile,
)


# =============================================================================
# FlowRecord Tests
# =============================================================================

class TestFlowRecord:
    """Tests for the FlowRecord data class."""

    REQUIRED_FIELDS = [
        "flow_id", "timestamp", "switch_id",
        "src_ip", "dst_ip", "src_port", "dst_port",
        "protocol", "transport_layer", "application_type",
        "packet_count", "byte_count", "flow_duration_sec",
        "packets_per_sec", "bytes_per_sec", "avg_packet_size_bytes",
        "inter_arrival_time_ms", "bandwidth_kbps",
        "idle_time_sec", "hard_timeout_sec", "flow_priority",
        "packet_rate", "hop_count", "tcp_flags", "ttl",
        "flow_bytes_per_burst", "active_time_ratio",
        "packet_size_variance", "bytes_per_flow",
        "queue_id", "traffic_class",
    ]

    def test_flow_record_has_all_required_fields(self) -> None:
        """FlowRecord must have all 30+ required feature fields."""
        record_fields = set(FlowRecord.__dataclass_fields__.keys())
        missing = set(self.REQUIRED_FIELDS) - record_fields
        assert not missing, f"FlowRecord is missing fields: {missing}"

    def test_flow_record_has_at_least_25_features(self) -> None:
        """FlowRecord must have at least 25 fields (project requirement)."""
        assert len(FlowRecord.__dataclass_fields__) >= 25

    def test_flow_record_to_dict(self) -> None:
        """to_dict() should return a flat dictionary with all fields."""
        record = FlowRecord(flow_id="test123", traffic_class="voip")
        d = record.to_dict()
        assert isinstance(d, dict)
        assert d["flow_id"] == "test123"
        assert d["traffic_class"] == "voip"

    def test_flow_record_feature_vector_length(self) -> None:
        """feature_vector should return a list of floats."""
        record = FlowRecord()
        fv = record.feature_vector
        assert isinstance(fv, list)
        assert all(isinstance(x, (int, float)) for x in fv)
        assert len(fv) >= 15

    def test_flow_record_default_traffic_class(self) -> None:
        """Default traffic_class should be 'unknown'."""
        record = FlowRecord()
        assert record.traffic_class == "unknown"


# =============================================================================
# TrafficClass Tests
# =============================================================================

class TestTrafficClass:
    """Tests for the TrafficClass frozen dataclass."""

    def _make_tc(self, label: str = "voip") -> TrafficClass:
        return TrafficClass(
            label=label,
            description="Test",
            protocols=["udp"],
            ports=[5060],
            packet_size_range=(160, 220),
            inter_arrival_range_ms=(20.0, 30.0),
            bandwidth_kbps=128,
            duration_sec=60,
            iperf_protocol="udp",
            iperf_bandwidth="128K",
        )

    def test_traffic_class_frozen(self) -> None:
        """TrafficClass should be immutable (frozen dataclass)."""
        tc = self._make_tc()
        with pytest.raises((AttributeError, TypeError)):
            tc.label = "modified"  # type: ignore

    def test_traffic_class_packet_size_range(self) -> None:
        """packet_size_range should be (min, max) tuple."""
        tc = self._make_tc()
        assert tc.packet_size_range[0] <= tc.packet_size_range[1]

    def test_traffic_class_inter_arrival_range(self) -> None:
        """inter_arrival_range_ms should be (min, max) tuple."""
        tc = self._make_tc()
        assert tc.inter_arrival_range_ms[0] <= tc.inter_arrival_range_ms[1]


# =============================================================================
# Profile Generation Tests
# =============================================================================

def _make_tc_for(label: str, protocols: list, ports: list,
                 pkt_sizes: list, ia_times: list) -> TrafficClass:
    return TrafficClass(
        label=label, description="test",
        protocols=protocols, ports=ports,
        packet_size_range=(min(pkt_sizes), max(pkt_sizes)),
        inter_arrival_range_ms=(min(ia_times), max(ia_times)),
        bandwidth_kbps=1024, duration_sec=10,
        iperf_protocol="tcp", iperf_bandwidth="1M",
    )


import random as _random


class TestVoIPProfile:
    def _profile(self):
        tc = _make_tc_for("voip", ["udp"], [5060, 16384],
                          [160, 200], [20, 30])
        return VoIPProfile(tc, _random.Random(42))

    def test_traffic_class_label(self):
        profile = self._profile()
        record = profile.generate_flow("10.0.0.1", "10.0.0.4")
        assert record.traffic_class == "voip"

    def test_udp_protocol(self):
        record = self._profile().generate_flow("10.0.0.1", "10.0.0.4")
        assert record.protocol == 17
        assert record.transport_layer == "udp"

    def test_has_nonzero_packet_count(self):
        record = self._profile().generate_flow("10.0.0.1", "10.0.0.4")
        assert record.packet_count > 0

    def test_highest_priority(self):
        record = self._profile().generate_flow("10.0.0.1", "10.0.0.4")
        assert record.flow_priority == 65535


class TestVideoStreamingProfile:
    def _profile(self):
        tc = _make_tc_for("video_streaming", ["tcp"], [80, 443],
                          [1000, 1400], [1, 10])
        return VideoStreamingProfile(tc, _random.Random(42))

    def test_traffic_class_label(self):
        record = self._profile().generate_flow("10.0.0.2", "10.0.0.5")
        assert record.traffic_class == "video_streaming"

    def test_tcp_protocol(self):
        record = self._profile().generate_flow("10.0.0.2", "10.0.0.5")
        assert record.protocol == 6
        assert record.transport_layer == "tcp"

    def test_high_byte_count(self):
        record = self._profile().generate_flow("10.0.0.2", "10.0.0.5")
        assert record.byte_count > 0


class TestGamingProfile:
    def _profile(self):
        tc = _make_tc_for("gaming", ["udp"], [3074, 27015],
                          [50, 300], [16, 50])
        return GamingProfile(tc, _random.Random(42))

    def test_traffic_class_label(self):
        record = self._profile().generate_flow("10.0.0.4", "10.0.0.1")
        assert record.traffic_class == "gaming"

    def test_udp(self):
        record = self._profile().generate_flow("10.0.0.4", "10.0.0.1")
        assert record.protocol == 17


class TestFileTransferProfile:
    def _profile(self):
        tc = _make_tc_for("file_transfer", ["tcp"], [21, 22],
                          [1400, 1500], [0, 2])
        return FileTransferProfile(tc, _random.Random(42))

    def test_traffic_class_label(self):
        record = self._profile().generate_flow("10.0.0.5", "10.0.0.2")
        assert record.traffic_class == "file_transfer"


class TestBackgroundProfile:
    def _profile(self):
        tc = _make_tc_for("background", ["udp", "tcp"], [53, 123],
                          [64, 256], [500, 5000])
        return BackgroundProfile(tc, _random.Random(42))

    def test_traffic_class_label(self):
        record = self._profile().generate_flow("10.0.0.6", "10.0.0.3")
        assert record.traffic_class == "background"

    def test_low_priority(self):
        record = self._profile().generate_flow("10.0.0.6", "10.0.0.3")
        assert record.flow_priority < 10000


# =============================================================================
# TrafficGenerator Tests
# =============================================================================

class TestTrafficGenerator:
    """Tests for the TrafficGenerator orchestrator."""

    def test_generator_instantiates(self) -> None:
        """TrafficGenerator should instantiate without errors."""
        gen = TrafficGenerator(seed=42)
        assert gen is not None

    def test_generator_loads_profiles(self) -> None:
        """Generator should load all 9 traffic class profiles."""
        gen = TrafficGenerator(seed=42)
        classes = gen.get_available_classes()
        assert len(classes) >= 9
        expected = {"voip", "video_streaming", "web_browsing", "gaming",
                    "file_transfer", "email", "cloud_storage", "background", "unknown"}
        assert expected.issubset(set(classes))

    def test_generate_dataset_creates_csv(self, tmp_path: Path) -> None:
        """generate_dataset() should create a valid CSV file."""
        gen = TrafficGenerator(seed=42)
        out = str(tmp_path / "test_flows.csv")
        gen.generate_dataset(flows_per_class=5, output_path=out)
        assert Path(out).exists()

    def test_generate_dataset_row_count(self, tmp_path: Path) -> None:
        """CSV should have flows_per_class × num_classes data rows."""
        gen = TrafficGenerator(seed=42)
        out = str(tmp_path / "count_test.csv")
        n_classes = len(gen.get_available_classes())
        flows = 10
        gen.generate_dataset(flows_per_class=flows, output_path=out)

        with open(out, "r") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        assert len(rows) == n_classes * flows

    def test_generate_dataset_has_all_columns(self, tmp_path: Path) -> None:
        """CSV should contain all required feature columns."""
        gen = TrafficGenerator(seed=42)
        out = str(tmp_path / "col_test.csv")
        gen.generate_dataset(flows_per_class=3, output_path=out)

        with open(out, "r") as f:
            reader = csv.DictReader(f)
            columns = reader.fieldnames or []

        required = ["flow_id", "src_ip", "dst_ip", "protocol",
                    "packet_count", "byte_count", "traffic_class"]
        for col in required:
            assert col in columns, f"Missing column: {col}"

    def test_generate_specific_class(self, tmp_path: Path) -> None:
        """Should generate only the specified class if --class given."""
        gen = TrafficGenerator(seed=42)
        out = str(tmp_path / "voip_only.csv")
        gen.generate_dataset(flows_per_class=5, output_path=out,
                              specific_classes=["voip"])

        with open(out, "r") as f:
            reader = csv.DictReader(f)
            rows = list(reader)

        assert len(rows) == 5
        assert all(r["traffic_class"] == "voip" for r in rows)

    def test_generate_single_flow(self) -> None:
        """generate_single_flow() should return a FlowRecord."""
        gen = TrafficGenerator(seed=42)
        record = gen.generate_single_flow("voip", "10.0.0.1", "10.0.0.4")
        assert isinstance(record, FlowRecord)
        assert record.traffic_class == "voip"

    def test_generate_single_flow_invalid_class(self) -> None:
        """generate_single_flow() should raise ValueError for unknown class."""
        gen = TrafficGenerator(seed=42)
        with pytest.raises(ValueError, match="Unknown traffic class"):
            gen.generate_single_flow("nonexistent_class")

    def test_reproducibility_with_same_seed(self, tmp_path: Path) -> None:
        """Two generators with the same seed should produce identical output."""
        out1 = str(tmp_path / "run1.csv")
        out2 = str(tmp_path / "run2.csv")

        TrafficGenerator(seed=42).generate_dataset(flows_per_class=5, output_path=out1,
                                                    specific_classes=["voip"])
        TrafficGenerator(seed=42).generate_dataset(flows_per_class=5, output_path=out2,
                                                    specific_classes=["voip"])

        content1 = Path(out1).read_text()
        content2 = Path(out2).read_text()
        assert content1 == content2, "Generators with same seed should produce identical output"


# =============================================================================
# Config Tests
# =============================================================================

class TestTrafficConfig:
    """Tests verifying traffic.yaml is correctly structured."""

    def test_traffic_yaml_loads(self) -> None:
        """traffic.yaml should load without errors."""
        import yaml
        path = PROJECT_ROOT / "config" / "traffic.yaml"
        with open(path, "r") as f:
            data = yaml.safe_load(f)
        assert "traffic_classes" in data

    def test_all_nine_classes_defined(self) -> None:
        """All 9 traffic classes must be defined in traffic.yaml."""
        import yaml
        path = PROJECT_ROOT / "config" / "traffic.yaml"
        with open(path, "r") as f:
            data = yaml.safe_load(f)
        classes = set(data["traffic_classes"].keys())
        expected = {"voip", "video_streaming", "web_browsing", "gaming",
                    "file_transfer", "email", "cloud_storage", "background", "unknown"}
        assert expected == classes

    def test_each_class_has_required_keys(self) -> None:
        """Each traffic class must have required configuration keys."""
        import yaml
        required = {"label", "protocols", "ports", "packet_size_bytes",
                    "inter_arrival_ms", "bandwidth_kbps", "duration_sec"}
        path = PROJECT_ROOT / "config" / "traffic.yaml"
        with open(path, "r") as f:
            data = yaml.safe_load(f)

        for cls_name, cls_def in data["traffic_classes"].items():
            missing = required - set(cls_def.keys())
            assert not missing, f"Class '{cls_name}' missing: {missing}"
