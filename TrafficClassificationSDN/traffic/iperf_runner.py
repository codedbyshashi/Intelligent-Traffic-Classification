"""
traffic/iperf_runner.py
========================
iperf3 wrapper for live traffic generation inside a running Mininet network.

Provides:
  - IperfRunner     : Executes iperf3 client/server pairs, parses JSON output
  - IperfResult     : Typed dataclass for iperf3 measurement results
  - run_class_test  : Run iperf3 for a specific traffic class pair
  - run_all_tests   : Run all 9 traffic class tests and aggregate results

Architecture:
  - IperfRunner uses subprocess (not os.system) for safe command execution
  - Results are returned as typed dataclasses and written to CSV
  - Follows SRP — only wraps iperf3, does not manage hosts or controller

Usage (inside Mininet CLI or xterm on a host):
  # Start iperf server on h4
  h4 python3 traffic/iperf_runner.py --server --port 5201

  # Run TCP test from h1 to h4 (30 seconds, 4 Mbps)
  h1 python3 traffic/iperf_runner.py --client --host 10.0.0.4 \\
     --port 5201 --duration 30 --bandwidth 4M --protocol tcp

  # Run all class tests (requires all hosts reachable)
  python3 traffic/iperf_runner.py --all
"""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from utils.logger import get_logger
from utils.helpers import ConfigLoader, get_timestamp, safe_divide

log = get_logger(__name__, "logs/traffic.log")


# =============================================================================
# Data Classes
# =============================================================================

@dataclass
class IperfResult:
    """Parsed result from a single iperf3 run.

    Attributes are directly mappable to flow statistics CSV columns.
    """
    timestamp:          str   = ""
    traffic_class:      str   = ""
    src_ip:             str   = ""
    dst_ip:             str   = ""
    protocol:           str   = "tcp"
    port:               int   = 5201
    duration_sec:       float = 0.0
    bandwidth_target:   str   = ""

    # iperf3 measured results
    bytes_transferred:  float = 0.0
    bits_per_second:    float = 0.0
    kbps_measured:      float = 0.0
    mbps_measured:      float = 0.0
    retransmits:        int   = 0          # TCP only
    lost_packets:       int   = 0          # UDP only
    total_packets:      int   = 0          # UDP only
    jitter_ms:          float = 0.0        # UDP only
    loss_percent:       float = 0.0
    mean_rtt_ms:        float = 0.0        # TCP only (from sender side)
    cpu_sender_pct:     float = 0.0
    cpu_receiver_pct:   float = 0.0
    success:            bool  = False
    error_msg:          str   = ""

    def to_dict(self) -> dict:
        return asdict(self)


# =============================================================================
# IperfRunner Class
# =============================================================================

class IperfRunner:
    """Wrapper for iperf3 client/server operations.

    Design Principles:
      - No hardcoded values: all parameters from YAML or method args
      - Subprocess (not os.system) for safe, capturable output
      - JSON output mode for structured result parsing
      - Typed return values (IperfResult dataclass)
    """

    IPERF3_DEFAULT_PATH = "iperf3"

    def __init__(self) -> None:
        self.cfg        = ConfigLoader()
        self.iperf_path = self._find_iperf3()

    # -----------------------------------------------------------------------

    def _find_iperf3(self) -> str:
        """Locate the iperf3 binary in PATH.

        Returns
        -------
        str
            Path to iperf3 binary.

        Raises
        ------
        EnvironmentError
            If iperf3 is not found in PATH.
        """
        path = shutil.which("iperf3")
        if path is None:
            raise EnvironmentError(
                "iperf3 not found in PATH. Install with: sudo apt-get install iperf3"
            )
        log.debug("iperf3 binary located at: %s", path)
        return path

    # -----------------------------------------------------------------------

    def start_server(
        self,
        port: int = 5201,
        bind_ip: str = "0.0.0.0",
        daemon: bool = True,
    ) -> Optional[subprocess.Popen]:
        """Start an iperf3 server process.

        Parameters
        ----------
        port : int
        bind_ip : str
        daemon : bool
            If True, server runs in background (non-blocking).

        Returns
        -------
        subprocess.Popen | None
        """
        cmd = [self.iperf_path, "--server", "--port", str(port),
               "--bind", bind_ip, "--json"]

        if daemon:
            cmd.append("--daemon")
            subprocess.run(cmd, check=False, capture_output=True)
            log.info("iperf3 server started (daemon) on %s:%d", bind_ip, port)
            return None
        else:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE)
            log.info("iperf3 server started (PID=%d) on %s:%d",
                     proc.pid, bind_ip, port)
            return proc

    # -----------------------------------------------------------------------

    def run_client(
        self,
        server_host: str,
        port: int = 5201,
        protocol: str = "tcp",
        duration_sec: int = 30,
        bandwidth: str = "1M",
        parallel_streams: int = 1,
        interval_sec: int = 1,
        traffic_class: str = "unknown",
        src_ip: str = "",
    ) -> IperfResult:
        """Run an iperf3 client test and return parsed results.

        Parameters
        ----------
        server_host : str
            IP address of the iperf3 server.
        port : int
        protocol : str
            "tcp" or "udp"
        duration_sec : int
        bandwidth : str
            Target bandwidth (e.g. "4M", "512K"). Mandatory for UDP.
        parallel_streams : int
        interval_sec : int
        traffic_class : str
            Ground-truth label for the result record.
        src_ip : str
            Source IP for logging.

        Returns
        -------
        IperfResult
        """
        result = IperfResult(
            timestamp=get_timestamp(),
            traffic_class=traffic_class,
            src_ip=src_ip,
            dst_ip=server_host,
            protocol=protocol,
            port=port,
            duration_sec=float(duration_sec),
            bandwidth_target=bandwidth,
        )

        cmd = [
            self.iperf_path,
            "--client",        server_host,
            "--port",          str(port),
            "--time",          str(duration_sec),
            "--interval",      str(interval_sec),
            "--parallel",      str(parallel_streams),
            "--bandwidth",     bandwidth,
            "--json",
        ]

        if protocol.lower() == "udp":
            cmd.append("--udp")

        log.info(
            "iperf3 %s test: %s → %s:%d | BW=%s | duration=%ds",
            protocol.upper(), src_ip or "local", server_host, port,
            bandwidth, duration_sec,
        )

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=duration_sec + 15,  # Grace period
            )

            if proc.returncode != 0:
                result.error_msg = proc.stderr.strip()
                log.error("iperf3 exited with code %d: %s",
                          proc.returncode, result.error_msg)
                return result

            result = self._parse_iperf_output(proc.stdout, result)

        except subprocess.TimeoutExpired:
            result.error_msg = f"iperf3 timed out after {duration_sec + 15}s"
            log.error(result.error_msg)
        except FileNotFoundError:
            result.error_msg = "iperf3 binary not found"
            log.error(result.error_msg)
        except Exception as exc:
            result.error_msg = str(exc)
            log.error("iperf3 unexpected error: %s", exc, exc_info=True)

        return result

    # -----------------------------------------------------------------------

    def _parse_iperf_output(self, json_str: str, result: IperfResult) -> IperfResult:
        """Parse iperf3 JSON output into an IperfResult.

        Parameters
        ----------
        json_str : str
            Raw stdout from iperf3 --json
        result : IperfResult
            Partially filled result to update.

        Returns
        -------
        IperfResult
        """
        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as exc:
            result.error_msg = f"JSON parse error: {exc}"
            log.error("Failed to parse iperf3 JSON output: %s", exc)
            return result

        try:
            end = data.get("end", {})
            proto = result.protocol.lower()

            if proto == "tcp":
                streams = end.get("sum_sent", {})
                result.bytes_transferred = float(streams.get("bytes", 0))
                result.bits_per_second   = float(streams.get("bits_per_second", 0))
                result.retransmits       = int(streams.get("retransmits", 0))
                # RTT from streams (if available)
                sender_tcp = end.get("streams", [{}])[0].get("sender", {})
                result.mean_rtt_ms = float(sender_tcp.get("mean_rtt", 0)) / 1000.0

            else:  # UDP
                streams = end.get("sum", {})
                result.bytes_transferred = float(streams.get("bytes", 0))
                result.bits_per_second   = float(streams.get("bits_per_second", 0))
                result.jitter_ms         = float(streams.get("jitter_ms", 0))
                result.lost_packets      = int(streams.get("lost_packets", 0))
                result.total_packets     = int(streams.get("packets", 0))
                result.loss_percent      = float(streams.get("lost_percent", 0))

            result.kbps_measured = result.bits_per_second / 1000.0
            result.mbps_measured = result.bits_per_second / 1_000_000.0

            # CPU usage
            cpu = end.get("cpu_utilization_percent", {})
            result.cpu_sender_pct   = float(cpu.get("host_total", 0))
            result.cpu_receiver_pct = float(cpu.get("remote_total", 0))

            result.success = True
            log.info(
                "iperf3 result: %.2f Mbps | loss=%.2f%% | jitter=%.2f ms",
                result.mbps_measured, result.loss_percent, result.jitter_ms,
            )

        except (KeyError, IndexError, TypeError) as exc:
            result.error_msg = f"Result extraction error: {exc}"
            log.error("Failed to extract iperf3 results: %s", exc, exc_info=True)

        return result

    # -----------------------------------------------------------------------

    def run_class_tests(
        self,
        host_pairs: List[Tuple[str, str, int]],
        output_csv: str = "results/iperf_results.csv",
    ) -> List[IperfResult]:
        """Run iperf3 tests for all traffic class pairs.

        Parameters
        ----------
        host_pairs : list of (src_ip, dst_ip, port) tuples
        output_csv : str

        Returns
        -------
        list of IperfResult
        """
        import yaml
        traffic_path = PROJECT_ROOT / "config" / "traffic.yaml"
        with open(traffic_path, "r") as fh:
            traffic_cfg = yaml.safe_load(fh)

        classes = traffic_cfg.get("traffic_classes", {})
        gen_cfg = traffic_cfg.get("generation", {})
        duration = int(gen_cfg.get("iperf_duration_sec", 30))

        results: List[IperfResult] = []

        for class_name, class_def in classes.items():
            if not host_pairs:
                log.warning("No host pairs available — skipping %s", class_name)
                continue

            src_ip, dst_ip, port = host_pairs[len(results) % len(host_pairs)]
            proto = class_def.get("iperf_protocol", "tcp")
            bw    = class_def.get("iperf_bandwidth", "1M")

            log.info("Running iperf3 for class: %s", class_name)
            result = self.run_client(
                server_host=dst_ip,
                port=port,
                protocol=proto,
                duration_sec=duration,
                bandwidth=bw,
                traffic_class=class_name,
                src_ip=src_ip,
            )
            results.append(result)
            time.sleep(1)  # Brief pause between tests

        self._write_results_csv(results, output_csv)
        return results

    # -----------------------------------------------------------------------

    def _write_results_csv(
        self,
        results: List[IperfResult],
        output_path: str,
    ) -> None:
        """Write iperf results to a CSV file."""
        if not results:
            return

        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        fieldnames = list(IperfResult.__dataclass_fields__.keys())

        with open(output_path, "w", newline="", encoding="utf-8") as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            for r in results:
                writer.writerow(r.to_dict())

        log.info("iperf results written → %s (%d records)", output_path, len(results))
        print(f"✅ iperf results saved → {output_path}")

    # -----------------------------------------------------------------------

    def print_result(self, result: IperfResult) -> None:
        """Pretty-print a single IperfResult to stdout."""
        status = "✅ OK" if result.success else "❌ FAIL"
        print(f"  {status}  [{result.traffic_class.upper():20s}] "
              f"{result.src_ip} → {result.dst_ip}:{result.port} "
              f"({result.protocol.upper()}) | "
              f"{result.mbps_measured:.3f} Mbps | "
              f"loss={result.loss_percent:.1f}% | "
              f"jitter={result.jitter_ms:.1f}ms")
        if not result.success:
            print(f"      Error: {result.error_msg}")


# =============================================================================
# CLI Entry Point
# =============================================================================

def _build_parser():
    import argparse
    parser = argparse.ArgumentParser(
        description="iperf3 wrapper for SDN traffic generation",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--server", action="store_true",
                      help="Start iperf3 server")
    mode.add_argument("--client", action="store_true",
                      help="Run iperf3 client test")
    mode.add_argument("--all", action="store_true",
                      help="Run all traffic class tests")

    parser.add_argument("--host",     type=str, default="127.0.0.1")
    parser.add_argument("--port",     type=int, default=5201)
    parser.add_argument("--protocol", type=str, default="tcp",
                        choices=["tcp", "udp"])
    parser.add_argument("--duration", type=int, default=30)
    parser.add_argument("--bandwidth",type=str, default="1M")
    parser.add_argument("--class",    dest="traffic_class",
                        type=str, default="unknown")
    parser.add_argument("--output",   type=str,
                        default="results/iperf_results.csv")
    return parser


if __name__ == "__main__":
    args = _build_parser().parse_args()

    runner = IperfRunner()

    if args.server:
        runner.start_server(port=args.port, daemon=False)

    elif args.client:
        result = runner.run_client(
            server_host=args.host,
            port=args.port,
            protocol=args.protocol,
            duration_sec=args.duration,
            bandwidth=args.bandwidth,
            traffic_class=args.traffic_class,
        )
        runner.print_result(result)

    elif args.all:
        # Example host pairs — replace with actual Mininet IPs
        pairs = [
            ("10.0.0.1", "10.0.0.4", 5201),
            ("10.0.0.2", "10.0.0.5", 5202),
            ("10.0.0.3", "10.0.0.6", 5203),
        ]
        results = runner.run_class_tests(host_pairs=pairs, output_csv=args.output)
        print("\n--- iperf3 Summary ---")
        for r in results:
            runner.print_result(r)
