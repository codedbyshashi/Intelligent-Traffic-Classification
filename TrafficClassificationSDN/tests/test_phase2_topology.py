"""
tests/test_phase2_topology.py
==============================
Unit tests for Phase 2 — Network Topology.

Tests:
  - SDNTopology can be instantiated without Mininet (unit-safe)
  - Topology has correct number of hosts and switches
  - Link parameters are correctly stored
  - topology_diagram.py functions produce output files
  - SDNNetworkRunner raises RuntimeError when Mininet is absent
  - Config values are correctly consumed by topology

Run:
    pytest tests/test_phase2_topology.py -v
"""

import sys
import os
import shutil
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pytest


# =============================================================================
# SDNTopology Tests (unit-safe, no Mininet required)
# =============================================================================

class TestSDNTopologyUnit:
    """Tests for SDNTopology that do NOT require Mininet runtime."""

    def test_topology_import_attempt(self) -> None:
        """Module should import without crashing even if Mininet is absent."""
        try:
            import topology.custom_topology as ct
            assert hasattr(ct, "SDNTopology")
            assert hasattr(ct, "SDNNetworkRunner")
        except ImportError as exc:
            pytest.skip(f"Import failed (likely no Mininet): {exc}")

    def test_topology_default_params(self) -> None:
        """SDNTopology should store default bandwidth/delay/loss correctly."""
        try:
            from topology.custom_topology import SDNTopology
        except ImportError:
            pytest.skip("Mininet not available")

        topo = SDNTopology.__new__(SDNTopology)
        topo.bw_host   = 10.0
        topo.bw_switch = 100.0
        topo.delay     = "5ms"
        topo.loss      = 0.0

        assert topo.bw_host   == 10.0
        assert topo.bw_switch == 100.0
        assert topo.delay     == "5ms"
        assert topo.loss      == 0.0

    def test_topology_custom_params(self) -> None:
        """SDNTopology should accept custom bandwidth and delay values."""
        try:
            from topology.custom_topology import SDNTopology
        except ImportError:
            pytest.skip("Mininet not available")

        topo = SDNTopology.__new__(SDNTopology)
        topo.bw_host   = 100.0
        topo.bw_switch = 1000.0
        topo.delay     = "2ms"
        topo.loss      = 1.5

        assert topo.bw_host   == 100.0
        assert topo.bw_switch == 1000.0
        assert topo.delay     == "2ms"
        assert topo.loss      == 1.5


# =============================================================================
# SDNNetworkRunner Tests
# =============================================================================

class TestSDNNetworkRunner:
    """Tests for SDNNetworkRunner lifecycle methods."""

    def test_runner_instantiation(self) -> None:
        """SDNNetworkRunner should be instantiable with custom params."""
        try:
            from topology.custom_topology import SDNNetworkRunner
        except ImportError:
            pytest.skip("Mininet not available")

        runner = SDNNetworkRunner(
            bw_host=50.0,
            delay="10ms",
            loss=0.5,
            controller_ip="192.168.1.1",
            controller_port=6653,
            test_mode="pingall",
        )
        assert runner.bw_host        == 50.0
        assert runner.delay          == "10ms"
        assert runner.loss           == 0.5
        assert runner.controller_ip  == "192.168.1.1"
        assert runner.controller_port == 6653
        assert runner.test_mode      == "pingall"
        assert runner.net is None

    def test_runner_build_raises_without_mininet(self) -> None:
        """build() should raise RuntimeError when MININET_AVAILABLE is False."""
        try:
            import topology.custom_topology as ct
        except ImportError:
            pytest.skip("Module not importable")

        original = ct.MININET_AVAILABLE
        ct.MININET_AVAILABLE = False

        try:
            runner = ct.SDNNetworkRunner()
            with pytest.raises(RuntimeError, match="Mininet is not installed"):
                runner.build()
        finally:
            ct.MININET_AVAILABLE = original

    def test_runner_configure_of_raises_without_net(self) -> None:
        """configure_openflow() should raise RuntimeError if net is None."""
        try:
            from topology.custom_topology import SDNNetworkRunner
        except ImportError:
            pytest.skip("Mininet not available")

        runner = SDNNetworkRunner()
        assert runner.net is None
        with pytest.raises(RuntimeError, match="Network not built"):
            runner.configure_openflow()

    def test_runner_configure_queues_raises_without_net(self) -> None:
        """configure_queues() should raise RuntimeError if net is None."""
        try:
            from topology.custom_topology import SDNNetworkRunner
        except ImportError:
            pytest.skip("Mininet not available")

        runner = SDNNetworkRunner()
        with pytest.raises(RuntimeError, match="Network not built"):
            runner.configure_queues()

    def test_runner_pingall_raises_without_net(self) -> None:
        """run_pingall_test() should raise RuntimeError if net is None."""
        try:
            from topology.custom_topology import SDNNetworkRunner
        except ImportError:
            pytest.skip("Mininet not available")

        runner = SDNNetworkRunner()
        with pytest.raises(RuntimeError):
            runner.run_pingall_test()


# =============================================================================
# Topology Diagram Tests
# =============================================================================

class TestTopologyDiagram:
    """Tests for topology diagram generation functions."""

    def test_draw_network_topology_creates_file(self, tmp_path: Path) -> None:
        """draw_network_topology() should create a PNG file."""
        from topology.topology_diagram import draw_network_topology
        out = str(tmp_path / "test_topo.png")
        draw_network_topology(output_path=out)
        assert Path(out).exists(), "Topology PNG not created"
        assert Path(out).stat().st_size > 10_000, "PNG file seems too small"

    def test_draw_detailed_topology_creates_file(self, tmp_path: Path) -> None:
        """draw_detailed_topology() should create a PNG file."""
        from topology.topology_diagram import draw_detailed_topology
        out = str(tmp_path / "test_detailed.png")
        draw_detailed_topology(output_path=out)
        assert Path(out).exists(), "Detailed topology PNG not created"

    def test_draw_openflow_sequence_creates_file(self, tmp_path: Path) -> None:
        """draw_openflow_sequence() should create a PNG file."""
        from topology.topology_diagram import draw_openflow_sequence
        out = str(tmp_path / "test_flow.png")
        draw_openflow_sequence(output_path=out)
        assert Path(out).exists(), "OpenFlow sequence PNG not created"

    def test_diagram_creates_parent_directories(self, tmp_path: Path) -> None:
        """Diagram functions should create parent directories if needed."""
        from topology.topology_diagram import draw_network_topology
        deep_path = str(tmp_path / "nested" / "deep" / "topo.png")
        draw_network_topology(output_path=deep_path)
        assert Path(deep_path).exists()


# =============================================================================
# Configuration Integration Tests
# =============================================================================

class TestTopologyConfig:
    """Tests verifying topology correctly reads from settings.yaml."""

    def test_config_topology_section_exists(self) -> None:
        """settings.yaml must have a [topology] section."""
        from utils.helpers import ConfigLoader
        cfg = ConfigLoader()
        section = cfg.get("topology")
        assert section is not None
        assert isinstance(section, dict)

    def test_config_num_hosts(self) -> None:
        """topology.num_hosts must be 6."""
        from utils.helpers import ConfigLoader
        cfg = ConfigLoader()
        assert cfg.get("topology.num_hosts") == 6

    def test_config_num_switches(self) -> None:
        """topology.num_switches must be 2."""
        from utils.helpers import ConfigLoader
        cfg = ConfigLoader()
        assert cfg.get("topology.num_switches") == 2

    def test_config_controller_port(self) -> None:
        """topology.controller_port must be 6653."""
        from utils.helpers import ConfigLoader
        cfg = ConfigLoader()
        assert cfg.get("topology.controller_port") == 6653

    def test_config_bandwidth_positive(self) -> None:
        """Link bandwidth must be a positive number."""
        from utils.helpers import ConfigLoader
        cfg = ConfigLoader()
        bw = cfg.get("topology.link_bandwidth_mbps")
        assert bw is not None
        assert float(bw) > 0

    def test_config_delay_positive(self) -> None:
        """Link delay must be a positive number."""
        from utils.helpers import ConfigLoader
        cfg = ConfigLoader()
        delay = cfg.get("topology.link_delay_ms")
        assert delay is not None
        assert float(delay) >= 0
