"""
topology/custom_topology.py
============================
Custom Mininet Topology for Intelligent Traffic Classification & QoS SDN Project.

Network Layout:
  - 6 Hosts  : h1 (VoIP), h2 (Video), h3 (Web), h4 (Gaming), h5 (File), h6 (Email)
  - 2 Switches: s1, s2 — Open vSwitch running OpenFlow 1.3
  - 1 Controller: Ryu remote controller (127.0.0.1:6653)

Topology Graph:
  h1 ─┐
  h2 ─┤
  h3 ─┼─ s1 ══ s2 ─┬─ h4
       │            ├─ h5
       │            └─ h6
       └─ (connected to controller)

Features:
  - Configurable per-link bandwidth, delay, and packet loss
  - Configurable host IPs and MACs (deterministic for reproducibility)
  - OpenFlow 1.3 forced on all switches
  - Automatic pingall verification test
  - CLI mode for interactive Mininet shell
  - Clean teardown on exit

Usage:
    sudo python3 topology/custom_topology.py                         # Default settings
    sudo python3 topology/custom_topology.py --bw 100 --delay 2ms   # Custom bandwidth
    sudo python3 topology/custom_topology.py --test pingall          # Auto test
    sudo python3 topology/custom_topology.py --cli                   # Interactive CLI
"""

import sys
import os
import argparse
import time
import logging
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Ensure project root is on sys.path
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# ---------------------------------------------------------------------------
# Mininet imports (Linux/Mininet environment required)
# ---------------------------------------------------------------------------
try:
    from mininet.net import Mininet
    from mininet.node import Controller, RemoteController, OVSKernelSwitch
    from mininet.link import TCLink
    from mininet.cli import CLI
    from mininet.log import setLogLevel, info, error
    from mininet.topo import Topo
    from mininet.util import dumpNodeConnections
    MININET_AVAILABLE = True
except ImportError:
    MININET_AVAILABLE = False
    print("[WARNING] Mininet not installed — simulation mode only.")

from utils.helpers import ConfigLoader
from utils.logger import get_logger

log = get_logger(__name__, "logs/topology.log")


# =============================================================================
# Topology Class
# =============================================================================

class SDNTopology(Topo):
    """Custom 6-host, 2-switch SDN Topology for traffic classification.

    This topology models a realistic campus/enterprise network segment where
    different host types generate distinct traffic profiles, enabling the ML
    classifier to learn per-class flow patterns.

    Attributes
    ----------
    bw_host : float
        Host-to-switch link bandwidth in Mbps.
    bw_switch : float
        Inter-switch link bandwidth in Mbps.
    delay : str
        Propagation delay per link (e.g. ``"5ms"``).
    loss : float
        Packet loss percentage (0.0 = no loss).
    """

    def __init__(
        self,
        bw_host: float = 10.0,
        bw_switch: float = 100.0,
        delay: str = "5ms",
        loss: float = 0.0,
        **kwargs,
    ) -> None:
        self.bw_host   = bw_host
        self.bw_switch = bw_switch
        self.delay     = delay
        self.loss      = loss
        super().__init__(**kwargs)

    def build(self) -> None:
        """Build the network topology — called automatically by Mininet."""

        # -------------------------------------------------------------------
        # Host link options — applied to every host-switch link
        # -------------------------------------------------------------------
        host_opts = dict(
            bw=self.bw_host,
            delay=self.delay,
            loss=self.loss,
            use_htb=True,          # Use Hierarchical Token Bucket for shaping
        )

        # -------------------------------------------------------------------
        # Inter-switch link options (higher bandwidth, lower loss)
        # -------------------------------------------------------------------
        isl_opts = dict(
            bw=self.bw_switch,
            delay=self.delay,
            loss=0.0,
            use_htb=True,
        )

        # -------------------------------------------------------------------
        # Switches (OpenFlow 1.3 set later via net configuration)
        # -------------------------------------------------------------------
        s1 = self.addSwitch("s1", dpid="0000000000000001")
        s2 = self.addSwitch("s2", dpid="0000000000000002")

        # -------------------------------------------------------------------
        # Hosts — fixed IPs and MACs for reproducible flow fingerprints
        # Traffic class assignments match real-world usage profiles.
        # -------------------------------------------------------------------
        host_configs = [
            # name   ip               mac                switch  label
            ("h1", "10.0.0.1/24", "00:00:00:00:00:01", s1, "VoIP"),
            ("h2", "10.0.0.2/24", "00:00:00:00:00:02", s1, "Video Streaming"),
            ("h3", "10.0.0.3/24", "00:00:00:00:00:03", s1, "Web Browsing"),
            ("h4", "10.0.0.4/24", "00:00:00:00:00:04", s2, "Gaming"),
            ("h5", "10.0.0.5/24", "00:00:00:00:00:05", s2, "File Transfer"),
            ("h6", "10.0.0.6/24", "00:00:00:00:00:06", s2, "Email"),
        ]

        for name, ip, mac, switch, label in host_configs:
            host = self.addHost(
                name,
                ip=ip,
                mac=mac,
                defaultRoute=f"via 10.0.0.254",  # Default gateway (unused in sim)
            )
            self.addLink(host, switch, **host_opts)
            log.debug("Added host %s (%s) → %s  [%s]", name, ip, switch, label)

        # -------------------------------------------------------------------
        # Inter-switch link
        # -------------------------------------------------------------------
        self.addLink(s1, s2, **isl_opts)
        log.info("Topology built: 6 hosts, 2 switches, 1 inter-switch link")


# =============================================================================
# Network Runner
# =============================================================================

class SDNNetworkRunner:
    """Orchestrates Mininet network lifecycle for the SDN project.

    Responsibilities:
      - Build the topology
      - Connect to the Ryu remote controller
      - Force OpenFlow 1.3 on all switches
      - Run verification tests (pingall, iperf)
      - Start CLI or auto-test mode
      - Clean teardown

    Parameters
    ----------
    bw_host : float
        Host-to-switch bandwidth (Mbps).
    bw_switch : float
        Inter-switch bandwidth (Mbps).
    delay : str
        Link delay string (e.g. ``"5ms"``).
    loss : float
        Link packet loss percentage.
    controller_ip : str
        Ryu controller IP address.
    controller_port : int
        Ryu controller OpenFlow port (default 6653).
    test_mode : str
        One of ``"cli"``, ``"pingall"``, ``"iperf"``, ``"auto"``.
    """

    def __init__(
        self,
        bw_host: float = 10.0,
        bw_switch: float = 100.0,
        delay: str = "5ms",
        loss: float = 0.0,
        controller_ip: str = "127.0.0.1",
        controller_port: int = 6653,
        test_mode: str = "cli",
    ) -> None:
        self.bw_host        = bw_host
        self.bw_switch      = bw_switch
        self.delay          = delay
        self.loss           = loss
        self.controller_ip  = controller_ip
        self.controller_port = controller_port
        self.test_mode      = test_mode
        self.net: Optional["Mininet"] = None

    # -----------------------------------------------------------------------

    def build(self) -> "Mininet":
        """Instantiate Mininet with the SDNTopology.

        Returns
        -------
        Mininet
            The fully configured Mininet network object.
        """
        if not MININET_AVAILABLE:
            raise RuntimeError("Mininet is not installed. Run setup.sh first.")

        topo = SDNTopology(
            bw_host=self.bw_host,
            bw_switch=self.bw_switch,
            delay=self.delay,
            loss=self.loss,
        )

        # Remote controller — Ryu must be running before starting Mininet
        controller = RemoteController(
            "c0",
            ip=self.controller_ip,
            port=self.controller_port,
            protocols="OpenFlow13",
        )

        self.net = Mininet(
            topo=topo,
            controller=controller,
            switch=OVSKernelSwitch,
            link=TCLink,             # Traffic-controlled links (TCLink for bandwidth shaping)
            autoSetMacs=False,       # We set MACs explicitly in the topo
            autoStaticArp=True,      # Pre-populate ARP to avoid discovery overhead
            waitConnected=True,      # Block until all switches connect to controller
        )

        log.info("Mininet network instantiated with RemoteController @ %s:%s",
                 self.controller_ip, self.controller_port)
        return self.net

    # -----------------------------------------------------------------------

    def configure_openflow(self) -> None:
        """Force OpenFlow 1.3 on all OVS switches.
        
        OVS defaults to OpenFlow 1.0 unless explicitly configured.
        We also set fail-safe mode to 'standalone' so the switch 
        continues forwarding even if the controller disconnects.
        """
        if self.net is None:
            raise RuntimeError("Network not built. Call build() first.")

        for switch in self.net.switches:
            # Force OF 1.3 and set fail-safe mode
            switch.cmd(f"ovs-vsctl set bridge {switch.name} protocols=OpenFlow13")
            switch.cmd(f"ovs-vsctl set-fail-mode {switch.name} secure")
            # Enable STP (Spanning Tree Protocol) to prevent loops
            # switch.cmd(f"ovs-vsctl set bridge {switch.name} stp_enable=true")
            log.info("Switch %s → OpenFlow 1.3, fail-mode=secure", switch.name)

    # -----------------------------------------------------------------------

    def configure_queues(self) -> None:
        """Configure OVS QoS queues on all switch ports.
        
        Creates 8 queues per port with graduated minimum rate guarantees,
        matching the queue_id assignments in config/qos_policy.yaml.
        
        Queue assignments:
          Q0 → VoIP           (64 Kbps guaranteed)
          Q1 → Video          (2 Mbps guaranteed)
          Q2 → Gaming         (512 Kbps guaranteed)
          Q3 → Web Browsing   (256 Kbps guaranteed)
          Q4 → Cloud Storage  (128 Kbps guaranteed)
          Q5 → File Transfer  (64 Kbps guaranteed)
          Q6 → Email          (32 Kbps guaranteed)
          Q7 → Background     (16 Kbps guaranteed)
        """
        if self.net is None:
            raise RuntimeError("Network not built. Call build() first.")

        # Queue minimum rates in bps (guarantees, not maximums)
        queue_min_rates = [64000, 2000000, 512000, 256000,
                           128000, 64000, 32000, 16000]
        queues_str = ",".join(
            f"{{min-rate={r}}}" for r in queue_min_rates
        )

        for switch in self.net.switches:
            for intf in switch.intfList():
                if intf.name == "lo":
                    continue
                try:
                    # Set QoS on interface
                    switch.cmd(
                        f"ovs-vsctl set port {intf.name} "
                        f"qos=@qos1 "
                        f"-- --id=@qos1 create QoS type=linux-htb "
                        f"queues=0=@q0,1=@q1,2=@q2,3=@q3,4=@q4,5=@q5,6=@q6,7=@q7 "
                        f"-- --id=@q0 create Queue other-config:min-rate={queue_min_rates[0]} "
                        f"-- --id=@q1 create Queue other-config:min-rate={queue_min_rates[1]} "
                        f"-- --id=@q2 create Queue other-config:min-rate={queue_min_rates[2]} "
                        f"-- --id=@q3 create Queue other-config:min-rate={queue_min_rates[3]} "
                        f"-- --id=@q4 create Queue other-config:min-rate={queue_min_rates[4]} "
                        f"-- --id=@q5 create Queue other-config:min-rate={queue_min_rates[5]} "
                        f"-- --id=@q6 create Queue other-config:min-rate={queue_min_rates[6]} "
                        f"-- --id=@q7 create Queue other-config:min-rate={queue_min_rates[7]}"
                    )
                    log.debug("QoS queues configured on interface %s", intf.name)
                except Exception as exc:
                    log.warning("Failed to configure queues on %s: %s", intf.name, exc)

    # -----------------------------------------------------------------------

    def run_pingall_test(self) -> float:
        """Run Mininet's built-in pingall to verify full connectivity.

        Returns
        -------
        float
            Packet drop percentage (0.0 = all pings succeeded).
        """
        if self.net is None:
            raise RuntimeError("Network not built.")
        info("\n*** Running pingall connectivity test ***\n")
        drop_pct = self.net.pingAll(timeout="2")
        if drop_pct == 0.0:
            log.info("pingall PASSED — 0%% packet loss, full connectivity confirmed")
        else:
            log.warning("pingall: %.1f%% packet loss — check controller connection", drop_pct)
        return drop_pct

    # -----------------------------------------------------------------------

    def run_iperf_test(self) -> None:
        """Run a quick iperf throughput test between h1 and h4 (cross-switch).
        
        This verifies that the inter-switch link is correctly shaped and
        that traffic flows correctly through both switches.
        """
        if self.net is None:
            raise RuntimeError("Network not built.")
        info("\n*** Running iperf throughput test (h1 → h4) ***\n")
        h1 = self.net.get("h1")
        h4 = self.net.get("h4")
        result = self.net.iperf([h1, h4], l4Type="TCP", seconds=5)
        log.info("iperf result (h1 → h4): %s", result)
        info(f"iperf result: {result}\n")

    # -----------------------------------------------------------------------

    def dump_connections(self) -> None:
        """Log all node interfaces and their connections."""
        if self.net is None:
            return
        info("\n*** Dumping node connections ***\n")
        dumpNodeConnections(self.net.hosts)
        dumpNodeConnections(self.net.switches)

    # -----------------------------------------------------------------------

    def print_network_summary(self) -> None:
        """Print a formatted table of all hosts and their network info."""
        if self.net is None:
            return

        print("\n" + "=" * 60)
        print("  SDN Network Summary")
        print("=" * 60)
        print(f"  Controller : {self.controller_ip}:{self.controller_port}")
        print(f"  Switches   : {[s.name for s in self.net.switches]}")
        print(f"  OpenFlow   : 1.3")
        print(f"  Link BW    : host={self.bw_host} Mbps, isl={self.bw_switch} Mbps")
        print(f"  Link Delay : {self.delay}")
        print(f"  Link Loss  : {self.loss}%")
        print("-" * 60)
        print(f"  {'Host':<6} {'IP':<16} {'MAC':<20} {'Traffic Class'}")
        print("-" * 60)

        labels = {
            "h1": "VoIP",
            "h2": "Video Streaming",
            "h3": "Web Browsing",
            "h4": "Gaming",
            "h5": "File Transfer",
            "h6": "Email",
        }
        for host in self.net.hosts:
            ip  = host.IP()
            mac = host.MAC()
            label = labels.get(host.name, "Unknown")
            print(f"  {host.name:<6} {ip:<16} {mac:<20} {label}")
        print("=" * 60 + "\n")

    # -----------------------------------------------------------------------

    def start(self) -> None:
        """Build, configure, and start the Mininet network.

        Execution flow:
          1. Build topology
          2. Start Mininet (starts OVS, connects to controller)
          3. Force OpenFlow 1.3 on all switches
          4. Configure QoS queues
          5. Wait for controller to install initial flows
          6. Run verification tests
          7. Enter CLI or auto mode
          8. Stop cleanly
        """
        try:
            setLogLevel("info")

            # Step 1: Build topology
            self.build()

            # Step 2: Start Mininet
            info("\n*** Starting Mininet network ***\n")
            self.net.start()
            log.info("Mininet network started.")

            # Step 3: Force OpenFlow 1.3
            info("*** Configuring OpenFlow 1.3 on all switches ***\n")
            self.configure_openflow()

            # Step 4: Configure QoS queues
            info("*** Configuring QoS queues on switch ports ***\n")
            self.configure_queues()

            # Step 5: Wait for controller to establish flows
            info("*** Waiting 3s for controller to install initial flows ***\n")
            time.sleep(3)

            # Step 6: Print network summary
            self.print_network_summary()
            self.dump_connections()

            # Step 7: Run tests based on mode
            if self.test_mode in ("pingall", "auto"):
                self.run_pingall_test()

            if self.test_mode in ("iperf", "auto"):
                self.run_iperf_test()

            if self.test_mode == "cli" or self.test_mode == "auto":
                info("*** Starting Mininet CLI — type 'exit' to quit ***\n")
                CLI(self.net)

        except KeyboardInterrupt:
            log.info("KeyboardInterrupt received — stopping network.")

        except Exception as exc:
            log.error("Fatal error in network runner: %s", exc, exc_info=True)
            raise

        finally:
            self.stop()

    # -----------------------------------------------------------------------

    def stop(self) -> None:
        """Gracefully stop Mininet and clean up OVS state."""
        if self.net:
            info("\n*** Stopping Mininet network ***\n")
            self.net.stop()
            log.info("Mininet network stopped.")

        # Clean up any leftover OVS state from previous runs
        os.system("sudo mn -c 2>/dev/null")
        log.info("Mininet cleanup complete.")


# =============================================================================
# Argument Parser
# =============================================================================

def parse_args() -> argparse.Namespace:
    """Parse command-line arguments for topology configuration."""
    cfg = ConfigLoader()

    parser = argparse.ArgumentParser(
        description="SDN Custom Topology — 6 hosts, 2 OVS switches, Ryu controller",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  sudo python3 topology/custom_topology.py
  sudo python3 topology/custom_topology.py --bw 100 --delay 2ms --test pingall
  sudo python3 topology/custom_topology.py --loss 1 --cli
        """,
    )

    parser.add_argument(
        "--bw",
        type=float,
        default=cfg.get("topology.link_bandwidth_mbps", 10.0),
        metavar="MBPS",
        help="Host-to-switch link bandwidth in Mbps (default: %(default)s)",
    )
    parser.add_argument(
        "--bw-switch",
        type=float,
        default=100.0,
        metavar="MBPS",
        help="Inter-switch link bandwidth in Mbps (default: %(default)s)",
    )
    parser.add_argument(
        "--delay",
        type=str,
        default=f"{cfg.get('topology.link_delay_ms', 5)}ms",
        metavar="DELAY",
        help="Link propagation delay (e.g. 5ms, 10ms) (default: %(default)s)",
    )
    parser.add_argument(
        "--loss",
        type=float,
        default=cfg.get("topology.link_loss_percent", 0.0),
        metavar="PCT",
        help="Link packet loss percentage 0-100 (default: %(default)s)",
    )
    parser.add_argument(
        "--controller",
        type=str,
        default=cfg.get("topology.controller_ip", "127.0.0.1"),
        metavar="IP",
        help="Ryu controller IP address (default: %(default)s)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=cfg.get("topology.controller_port", 6653),
        metavar="PORT",
        help="Ryu controller OpenFlow port (default: %(default)s)",
    )
    parser.add_argument(
        "--test",
        type=str,
        choices=["cli", "pingall", "iperf", "auto"],
        default="cli",
        help="Test mode: cli (interactive), pingall, iperf, auto (all) (default: %(default)s)",
    )

    return parser.parse_args()


# =============================================================================
# Entry Point
# =============================================================================

if __name__ == "__main__":
    # Must be run as root (sudo) — Mininet requires root for OVS operations
    if os.getuid() != 0:
        print("[ERROR] This script must be run as root: sudo python3 topology/custom_topology.py")
        sys.exit(1)

    args = parse_args()

    log.info(
        "Starting SDN topology | bw=%.1f Mbps | delay=%s | loss=%.1f%% | controller=%s:%d",
        args.bw, args.delay, args.loss, args.controller, args.port,
    )

    runner = SDNNetworkRunner(
        bw_host=args.bw,
        bw_switch=args.bw_switch,
        delay=args.delay,
        loss=args.loss,
        controller_ip=args.controller,
        controller_port=args.port,
        test_mode=args.test,
    )
    runner.start()
