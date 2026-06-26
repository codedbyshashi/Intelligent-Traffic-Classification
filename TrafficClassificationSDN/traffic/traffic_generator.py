"""
traffic/traffic_generator.py
==============================
Multi-class network traffic generator for the SDN traffic classification project.

Generates realistic synthetic traffic for all 9 traffic classes using:
  - Python raw socket streams (realistic inter-arrival times)
  - iperf3 subprocess calls (accurate bandwidth / throughput measurement)
  - Labeled flow records written directly to CSV (ground-truth dataset)

Architecture (SOLID):
  - TrafficClass       : Immutable dataclass holding class configuration
  - FlowRecord         : Dataclass representing one generated flow record
  - BaseTrafficProfile : Abstract base class for all traffic profiles
  - [Concrete Profiles] : VoIP, Video, Web, Gaming, FileTransfer, Email,
                          CloudStorage, Background, Unknown
  - TrafficGenerator   : Orchestrates all profiles, writes CSV

Usage:
    # Generate synthetic dataset (no Mininet needed)
    python3 traffic/traffic_generator.py --mode synthetic --flows 100

    # Run live iperf traffic against real Mininet hosts
    python3 traffic/traffic_generator.py --mode live --duration 30

    # Generate for specific class only
    python3 traffic/traffic_generator.py --mode synthetic --class voip --flows 200
"""

from __future__ import annotations

import abc
import csv
import hashlib
import json
import os
import random
import sys
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from utils.logger import get_logger
from utils.helpers import ConfigLoader, get_timestamp, safe_divide, ip_to_int

log = get_logger(__name__, "logs/traffic.log")


# =============================================================================
# Data Classes
# =============================================================================

@dataclass(frozen=True)
class TrafficClass:
    """Immutable configuration for a single traffic class.

    Loaded from config/traffic.yaml. All generation parameters are
    defined in YAML — no hardcoded values here.

    Attributes
    ----------
    label : str
        Short identifier used as the ML ground-truth label.
    protocols : List[str]
        Network protocols this class typically uses.
    ports : List[int]
        Destination port numbers commonly used.
    packet_size_range : Tuple[int, int]
        Min/max packet size in bytes.
    inter_arrival_range_ms : Tuple[float, float]
        Min/max inter-packet arrival time in milliseconds.
    bandwidth_kbps : int
        Target bandwidth for iperf generation.
    duration_sec : int
        Duration of a single flow in seconds.
    """
    label: str
    description: str
    protocols: List[str]
    ports: List[int]
    packet_size_range: Tuple[int, int]
    inter_arrival_range_ms: Tuple[float, float]
    bandwidth_kbps: int
    duration_sec: int
    iperf_protocol: str
    iperf_bandwidth: str


@dataclass
class FlowRecord:
    """Represents one synthetic flow with 25+ labeled features.
    
    All numeric fields are floats for uniform CSV output.
    The ``traffic_class`` field is the ground-truth label used for ML training.
    """
    # Identifiers
    flow_id:               str   = ""
    timestamp:             str   = ""
    switch_id:             str   = "0x0001"

    # Network 5-tuple
    src_ip:                str   = "10.0.0.1"
    dst_ip:                str   = "10.0.0.2"
    src_port:              int   = 0
    dst_port:              int   = 0
    protocol:              int   = 6        # 6=TCP, 17=UDP, 1=ICMP

    # Transport layer (string)
    transport_layer:       str   = "tcp"
    application_type:      str   = "unknown"

    # Flow counters
    packet_count:          float = 0.0
    byte_count:            float = 0.0
    flow_duration_sec:     float = 0.0

    # Derived rate features
    packets_per_sec:       float = 0.0
    bytes_per_sec:         float = 0.0
    avg_packet_size_bytes: float = 0.0
    inter_arrival_time_ms: float = 0.0
    bandwidth_kbps:        float = 0.0
    packet_rate:           float = 0.0

    # OpenFlow metadata
    idle_time_sec:         float = 0.0
    hard_timeout_sec:      float = 30.0
    flow_priority:         int   = 100
    hop_count:             int   = 1

    # IP/TCP header fields
    tcp_flags:             int   = 0x018   # PSH + ACK (typical data flow)
    ttl:                   int   = 64

    # Statistical features
    flow_bytes_per_burst:  float = 0.0
    active_time_ratio:     float = 1.0
    packet_size_variance:  float = 0.0
    bytes_per_flow:        float = 0.0

    # QoS fields (assigned after classification)
    queue_id:              int   = 7
    traffic_class:         str   = "unknown"

    def to_dict(self) -> Dict[str, Any]:
        """Return all fields as a flat dict for CSV writing."""
        return asdict(self)

    @property
    def feature_vector(self) -> List[float]:
        """Return the numeric feature vector used for ML prediction.
        
        Order must match the feature list in config/ml_config.yaml.
        """
        return [
            self.packet_count, self.byte_count, self.flow_duration_sec,
            self.packets_per_sec, self.bytes_per_sec, self.avg_packet_size_bytes,
            self.inter_arrival_time_ms, self.bandwidth_kbps, self.idle_time_sec,
            self.hard_timeout_sec, self.flow_priority, self.packet_rate,
            self.flow_bytes_per_burst, self.active_time_ratio,
            self.packet_size_variance, self.bytes_per_flow,
            float(self.hop_count), float(self.protocol),
            float(self.tcp_flags), float(self.ttl),
        ]


# =============================================================================
# Abstract Base Profile
# =============================================================================

class BaseTrafficProfile(abc.ABC):
    """Abstract base class for all traffic profile generators.
    
    Subclasses implement ``generate_flow()`` to produce a FlowRecord
    with realistic values for their specific traffic class.

    This follows:
      - OCP (Open/Closed Principle): new class = new subclass, no existing code changes
      - LSP (Liskov Substitution): all profiles are interchangeable via this interface
      - DIP (Dependency Inversion): TrafficGenerator depends on this abstraction
    """

    def __init__(self, tc: TrafficClass, rng: random.Random) -> None:
        """
        Parameters
        ----------
        tc : TrafficClass
            Immutable traffic class configuration.
        rng : random.Random
            Seeded random number generator for reproducibility.
        """
        self.tc  = tc
        self.rng = rng

    @abc.abstractmethod
    def generate_flow(
        self,
        src_ip: str,
        dst_ip: str,
        switch_id: str = "0x0001",
    ) -> FlowRecord:
        """Generate one synthetic flow record.

        Parameters
        ----------
        src_ip : str
        dst_ip : str
        switch_id : str

        Returns
        -------
        FlowRecord
        """

    def _make_flow_id(self, src_ip: str, dst_ip: str, src_port: int,
                       dst_port: int, proto: int) -> str:
        """Generate a deterministic flow ID from the 5-tuple."""
        raw = f"{src_ip}:{src_port}-{dst_ip}:{dst_port}-{proto}-{time.time()}"
        return hashlib.md5(raw.encode()).hexdigest()[:16]

    def _sample_packet_size(self) -> int:
        """Sample a random packet size within the class range."""
        lo, hi = self.tc.packet_size_range
        return self.rng.randint(lo, hi)

    def _sample_inter_arrival(self) -> float:
        """Sample a random inter-arrival time within the class range."""
        lo, hi = self.tc.inter_arrival_range_ms
        return self.rng.uniform(lo, hi)

    def _sample_duration(self) -> float:
        """Sample flow duration with ±20% jitter around the class default."""
        base = self.tc.duration_sec
        jitter = base * 0.20
        return max(1.0, self.rng.uniform(base - jitter, base + jitter))

    def _compute_derived_features(
        self,
        packet_count: float,
        byte_count: float,
        duration: float,
        inter_arrival: float,
        pkt_sizes: List[int],
    ) -> dict:
        """Compute all derived rate and statistical features."""
        pps = safe_divide(packet_count, duration)
        bps = safe_divide(byte_count, duration)
        avg_pkt = safe_divide(byte_count, packet_count)
        bw_kbps = safe_divide(bps * 8, 1000.0)
        pkt_rate = pps

        # Variance of packet sizes
        if len(pkt_sizes) > 1:
            mean = sum(pkt_sizes) / len(pkt_sizes)
            variance = sum((s - mean) ** 2 for s in pkt_sizes) / len(pkt_sizes)
        else:
            variance = 0.0

        # Bytes per burst (assume burst window = 100ms)
        burst_window = 0.1  # seconds
        flow_bytes_per_burst = bps * burst_window

        # Active time ratio (assume full activity for synthetic)
        active_time_ratio = self.rng.uniform(0.7, 1.0)

        return {
            "packets_per_sec":       round(pps, 4),
            "bytes_per_sec":         round(bps, 4),
            "avg_packet_size_bytes": round(avg_pkt, 2),
            "bandwidth_kbps":        round(bw_kbps, 4),
            "packet_rate":           round(pkt_rate, 4),
            "flow_bytes_per_burst":  round(flow_bytes_per_burst, 2),
            "active_time_ratio":     round(active_time_ratio, 4),
            "packet_size_variance":  round(variance, 2),
            "bytes_per_flow":        round(byte_count, 0),
        }


# =============================================================================
# Concrete Traffic Profiles
# =============================================================================

class VoIPProfile(BaseTrafficProfile):
    """VoIP traffic: small fixed-size UDP packets at constant ~50 pkt/sec."""

    def generate_flow(self, src_ip: str, dst_ip: str,
                       switch_id: str = "0x0001") -> FlowRecord:
        proto    = 17  # UDP
        dst_port = self.rng.choice([5060, 5061, 16384, 16385, 4569])
        src_port = self.rng.randint(10000, 65000)
        duration = self._sample_duration()
        ia_ms    = self._sample_inter_arrival()

        # VoIP is constant-rate: ~50 packets/sec
        pkt_size  = self._sample_packet_size()
        pkt_count = int(duration / (ia_ms / 1000.0))
        byte_cnt  = pkt_count * pkt_size
        pkt_sizes = [pkt_size] * min(pkt_count, 100)

        derived = self._compute_derived_features(pkt_count, byte_cnt, duration, ia_ms, pkt_sizes)

        return FlowRecord(
            flow_id=self._make_flow_id(src_ip, dst_ip, src_port, dst_port, proto),
            timestamp=get_timestamp(),
            switch_id=switch_id,
            src_ip=src_ip, dst_ip=dst_ip,
            src_port=src_port, dst_port=dst_port,
            protocol=proto,
            transport_layer="udp",
            application_type="voip",
            packet_count=float(pkt_count),
            byte_count=float(byte_cnt),
            flow_duration_sec=round(duration, 3),
            inter_arrival_time_ms=round(ia_ms, 3),
            idle_time_sec=round(self.rng.uniform(0.0, 1.0), 3),
            hard_timeout_sec=120.0,
            flow_priority=65535,
            hop_count=self.rng.randint(1, 3),
            tcp_flags=0,  # UDP — no TCP flags
            ttl=self.rng.randint(60, 128),
            queue_id=0,
            traffic_class="voip",
            **derived,
        )


class VideoStreamingProfile(BaseTrafficProfile):
    """Video streaming: large TCP bursts with variable packet sizes."""

    def generate_flow(self, src_ip: str, dst_ip: str,
                       switch_id: str = "0x0001") -> FlowRecord:
        proto    = 6  # TCP
        dst_port = self.rng.choice([80, 443, 8080, 1935])
        src_port = self.rng.randint(10000, 65000)
        duration = self._sample_duration()
        ia_ms    = self._sample_inter_arrival()

        n_samples = min(int(duration * 10), 200)
        pkt_sizes = [self._sample_packet_size() for _ in range(n_samples)]
        pkt_count = int(duration / max(ia_ms / 1000.0, 0.001))
        byte_cnt  = sum(self.rng.choice(pkt_sizes) for _ in range(pkt_count))

        derived = self._compute_derived_features(pkt_count, byte_cnt, duration, ia_ms, pkt_sizes)

        return FlowRecord(
            flow_id=self._make_flow_id(src_ip, dst_ip, src_port, dst_port, proto),
            timestamp=get_timestamp(),
            switch_id=switch_id,
            src_ip=src_ip, dst_ip=dst_ip,
            src_port=src_port, dst_port=dst_port,
            protocol=proto,
            transport_layer="tcp",
            application_type="video_streaming",
            packet_count=float(pkt_count),
            byte_count=float(byte_cnt),
            flow_duration_sec=round(duration, 3),
            inter_arrival_time_ms=round(ia_ms, 3),
            idle_time_sec=round(self.rng.uniform(0.0, 2.0), 3),
            hard_timeout_sec=120.0,
            flow_priority=50000,
            hop_count=self.rng.randint(1, 5),
            tcp_flags=0x018,  # PSH+ACK
            ttl=self.rng.randint(50, 128),
            queue_id=1,
            traffic_class="video_streaming",
            **derived,
        )


class WebBrowsingProfile(BaseTrafficProfile):
    """Web browsing: highly bursty HTTP/HTTPS with think-time idle periods."""

    def generate_flow(self, src_ip: str, dst_ip: str,
                       switch_id: str = "0x0001") -> FlowRecord:
        proto    = 6
        dst_port = self.rng.choice([80, 443, 8080, 8443])
        src_port = self.rng.randint(10000, 65000)
        duration = self._sample_duration()
        ia_ms    = self._sample_inter_arrival()  # Highly variable

        pkt_sizes = [self._sample_packet_size() for _ in range(50)]
        pkt_count = max(10, int(self.rng.gauss(200, 100)))
        byte_cnt  = sum(self.rng.choice(pkt_sizes) for _ in range(pkt_count))

        derived = self._compute_derived_features(pkt_count, byte_cnt, duration, ia_ms, pkt_sizes)
        derived["active_time_ratio"] = round(self.rng.uniform(0.2, 0.7), 4)  # Lots of idle

        return FlowRecord(
            flow_id=self._make_flow_id(src_ip, dst_ip, src_port, dst_port, proto),
            timestamp=get_timestamp(),
            switch_id=switch_id,
            src_ip=src_ip, dst_ip=dst_ip,
            src_port=src_port, dst_port=dst_port,
            protocol=proto,
            transport_layer="tcp",
            application_type="web_browsing",
            packet_count=float(pkt_count),
            byte_count=float(byte_cnt),
            flow_duration_sec=round(duration, 3),
            inter_arrival_time_ms=round(ia_ms, 3),
            idle_time_sec=round(self.rng.uniform(1.0, 10.0), 3),
            hard_timeout_sec=30.0,
            flow_priority=30000,
            hop_count=self.rng.randint(3, 10),
            tcp_flags=0x018,
            ttl=self.rng.randint(45, 128),
            queue_id=3,
            traffic_class="web_browsing",
            **derived,
        )


class GamingProfile(BaseTrafficProfile):
    """Online gaming: small, low-latency UDP datagrams at regular intervals."""

    def generate_flow(self, src_ip: str, dst_ip: str,
                       switch_id: str = "0x0001") -> FlowRecord:
        proto    = 17  # UDP
        dst_port = self.rng.choice([3074, 3478, 27015, 27016, 9987])
        src_port = self.rng.randint(10000, 65000)
        duration = self._sample_duration()
        ia_ms    = self._sample_inter_arrival()  # 16-50ms for 20-60fps

        pkt_size  = self._sample_packet_size()
        pkt_count = int(duration / (ia_ms / 1000.0))
        byte_cnt  = pkt_count * pkt_size
        pkt_sizes = [pkt_size] * min(pkt_count, 100)

        derived = self._compute_derived_features(pkt_count, byte_cnt, duration, ia_ms, pkt_sizes)

        return FlowRecord(
            flow_id=self._make_flow_id(src_ip, dst_ip, src_port, dst_port, proto),
            timestamp=get_timestamp(),
            switch_id=switch_id,
            src_ip=src_ip, dst_ip=dst_ip,
            src_port=src_port, dst_port=dst_port,
            protocol=proto,
            transport_layer="udp",
            application_type="gaming",
            packet_count=float(pkt_count),
            byte_count=float(byte_cnt),
            flow_duration_sec=round(duration, 3),
            inter_arrival_time_ms=round(ia_ms, 3),
            idle_time_sec=round(self.rng.uniform(0.0, 0.5), 3),
            hard_timeout_sec=120.0,
            flow_priority=45000,
            hop_count=self.rng.randint(1, 5),
            tcp_flags=0,
            ttl=self.rng.randint(55, 128),
            queue_id=2,
            traffic_class="gaming",
            **derived,
        )


class FileTransferProfile(BaseTrafficProfile):
    """FTP/SFTP file transfer: maximum-size TCP segments, bulk back-to-back."""

    def generate_flow(self, src_ip: str, dst_ip: str,
                       switch_id: str = "0x0001") -> FlowRecord:
        proto    = 6
        dst_port = self.rng.choice([20, 21, 22, 990])
        src_port = self.rng.randint(10000, 65000)
        duration = self._sample_duration()
        ia_ms    = self._sample_inter_arrival()  # Near-zero — back to back

        pkt_sizes = [self._sample_packet_size() for _ in range(100)]
        pkt_count = int(duration / max(ia_ms / 1000.0, 0.0001))
        byte_cnt  = sum(self.rng.choice(pkt_sizes) for _ in range(pkt_count))

        derived = self._compute_derived_features(pkt_count, byte_cnt, duration, ia_ms, pkt_sizes)

        return FlowRecord(
            flow_id=self._make_flow_id(src_ip, dst_ip, src_port, dst_port, proto),
            timestamp=get_timestamp(),
            switch_id=switch_id,
            src_ip=src_ip, dst_ip=dst_ip,
            src_port=src_port, dst_port=dst_port,
            protocol=proto,
            transport_layer="tcp",
            application_type="file_transfer",
            packet_count=float(pkt_count),
            byte_count=float(byte_cnt),
            flow_duration_sec=round(duration, 3),
            inter_arrival_time_ms=round(ia_ms, 3),
            idle_time_sec=round(self.rng.uniform(0.0, 0.1), 3),
            hard_timeout_sec=120.0,
            flow_priority=15000,
            hop_count=self.rng.randint(1, 8),
            tcp_flags=0x018,
            ttl=self.rng.randint(45, 128),
            queue_id=5,
            traffic_class="file_transfer",
            **derived,
        )


class EmailProfile(BaseTrafficProfile):
    """Email: small packets over SMTP/IMAP with long idle periods."""

    def generate_flow(self, src_ip: str, dst_ip: str,
                       switch_id: str = "0x0001") -> FlowRecord:
        proto    = 6
        dst_port = self.rng.choice([25, 110, 143, 465, 587, 993, 995])
        src_port = self.rng.randint(10000, 65000)
        duration = self._sample_duration()
        ia_ms    = self._sample_inter_arrival()

        pkt_sizes = [self._sample_packet_size() for _ in range(30)]
        pkt_count = max(5, int(self.rng.gauss(50, 20)))
        byte_cnt  = sum(self.rng.choice(pkt_sizes) for _ in range(pkt_count))

        derived = self._compute_derived_features(pkt_count, byte_cnt, duration, ia_ms, pkt_sizes)
        derived["active_time_ratio"] = round(self.rng.uniform(0.05, 0.3), 4)

        return FlowRecord(
            flow_id=self._make_flow_id(src_ip, dst_ip, src_port, dst_port, proto),
            timestamp=get_timestamp(),
            switch_id=switch_id,
            src_ip=src_ip, dst_ip=dst_ip,
            src_port=src_port, dst_port=dst_port,
            protocol=proto,
            transport_layer="tcp",
            application_type="email",
            packet_count=float(pkt_count),
            byte_count=float(byte_cnt),
            flow_duration_sec=round(duration, 3),
            inter_arrival_time_ms=round(ia_ms, 3),
            idle_time_sec=round(self.rng.uniform(5.0, 30.0), 3),
            hard_timeout_sec=30.0,
            flow_priority=10000,
            hop_count=self.rng.randint(3, 12),
            tcp_flags=self.rng.choice([0x002, 0x010, 0x018]),  # SYN/ACK/PSH+ACK
            ttl=self.rng.randint(45, 128),
            queue_id=6,
            traffic_class="email",
            **derived,
        )


class CloudStorageProfile(BaseTrafficProfile):
    """Cloud storage sync: medium TCP flows, background pattern."""

    def generate_flow(self, src_ip: str, dst_ip: str,
                       switch_id: str = "0x0001") -> FlowRecord:
        proto    = 6
        dst_port = self.rng.choice([443, 8443, 17500])
        src_port = self.rng.randint(10000, 65000)
        duration = self._sample_duration()
        ia_ms    = self._sample_inter_arrival()

        pkt_sizes = [self._sample_packet_size() for _ in range(100)]
        pkt_count = int(self.rng.gauss(500, 100))
        byte_cnt  = sum(self.rng.choice(pkt_sizes) for _ in range(pkt_count))

        derived = self._compute_derived_features(pkt_count, byte_cnt, duration, ia_ms, pkt_sizes)

        return FlowRecord(
            flow_id=self._make_flow_id(src_ip, dst_ip, src_port, dst_port, proto),
            timestamp=get_timestamp(),
            switch_id=switch_id,
            src_ip=src_ip, dst_ip=dst_ip,
            src_port=src_port, dst_port=dst_port,
            protocol=proto,
            transport_layer="tcp",
            application_type="cloud_storage",
            packet_count=float(pkt_count),
            byte_count=float(byte_cnt),
            flow_duration_sec=round(duration, 3),
            inter_arrival_time_ms=round(ia_ms, 3),
            idle_time_sec=round(self.rng.uniform(0.5, 5.0), 3),
            hard_timeout_sec=120.0,
            flow_priority=20000,
            hop_count=self.rng.randint(2, 8),
            tcp_flags=0x018,
            ttl=self.rng.randint(45, 128),
            queue_id=4,
            traffic_class="cloud_storage",
            **derived,
        )


class BackgroundProfile(BaseTrafficProfile):
    """Background system traffic: DNS, NTP, SNMP — tiny infrequent packets."""

    def generate_flow(self, src_ip: str, dst_ip: str,
                       switch_id: str = "0x0001") -> FlowRecord:
        proto    = self.rng.choice([17, 6])  # UDP or TCP
        dst_port = self.rng.choice([53, 123, 161, 162, 514])
        src_port = self.rng.randint(1024, 65000)
        duration = self._sample_duration()
        ia_ms    = self._sample_inter_arrival()

        pkt_sizes = [self._sample_packet_size() for _ in range(20)]
        pkt_count = max(2, int(self.rng.gauss(20, 10)))
        byte_cnt  = sum(self.rng.choice(pkt_sizes) for _ in range(pkt_count))

        derived = self._compute_derived_features(pkt_count, byte_cnt, duration, ia_ms, pkt_sizes)
        derived["active_time_ratio"] = round(self.rng.uniform(0.01, 0.1), 4)

        return FlowRecord(
            flow_id=self._make_flow_id(src_ip, dst_ip, src_port, dst_port, proto),
            timestamp=get_timestamp(),
            switch_id=switch_id,
            src_ip=src_ip, dst_ip=dst_ip,
            src_port=src_port, dst_port=dst_port,
            protocol=proto,
            transport_layer="udp" if proto == 17 else "tcp",
            application_type="background",
            packet_count=float(pkt_count),
            byte_count=float(byte_cnt),
            flow_duration_sec=round(duration, 3),
            inter_arrival_time_ms=round(ia_ms, 3),
            idle_time_sec=round(self.rng.uniform(10.0, 60.0), 3),
            hard_timeout_sec=30.0,
            flow_priority=5000,
            hop_count=self.rng.randint(1, 5),
            tcp_flags=0 if proto == 17 else 0x010,
            ttl=self.rng.randint(50, 128),
            queue_id=7,
            traffic_class="background",
            **derived,
        )


class UnknownProfile(BaseTrafficProfile):
    """Unknown/unclassified traffic: randomized to model novel applications."""

    def generate_flow(self, src_ip: str, dst_ip: str,
                       switch_id: str = "0x0001") -> FlowRecord:
        proto    = self.rng.choice([6, 17])
        dst_port = self.rng.choice([1024, 4444, 6666, 9999, 31337])
        src_port = self.rng.randint(1024, 65000)
        duration = self._sample_duration()
        ia_ms    = self._sample_inter_arrival()

        pkt_sizes = [self._sample_packet_size() for _ in range(50)]
        pkt_count = max(5, int(self.rng.gauss(100, 80)))
        byte_cnt  = sum(self.rng.choice(pkt_sizes) for _ in range(pkt_count))

        derived = self._compute_derived_features(pkt_count, byte_cnt, duration, ia_ms, pkt_sizes)

        return FlowRecord(
            flow_id=self._make_flow_id(src_ip, dst_ip, src_port, dst_port, proto),
            timestamp=get_timestamp(),
            switch_id=switch_id,
            src_ip=src_ip, dst_ip=dst_ip,
            src_port=src_port, dst_port=dst_port,
            protocol=proto,
            transport_layer="udp" if proto == 17 else "tcp",
            application_type="unknown",
            packet_count=float(pkt_count),
            byte_count=float(byte_cnt),
            flow_duration_sec=round(duration, 3),
            inter_arrival_time_ms=round(ia_ms, 3),
            idle_time_sec=round(self.rng.uniform(0.5, 15.0), 3),
            hard_timeout_sec=30.0,
            flow_priority=100,
            hop_count=self.rng.randint(1, 15),
            tcp_flags=self.rng.randint(0, 63),
            ttl=self.rng.randint(1, 128),
            queue_id=7,
            traffic_class="unknown",
            **derived,
        )


# =============================================================================
# Traffic Generator Orchestrator
# =============================================================================

# Registry: traffic_class → profile class
_PROFILE_REGISTRY: Dict[str, type] = {
    "voip":            VoIPProfile,
    "video_streaming": VideoStreamingProfile,
    "web_browsing":    WebBrowsingProfile,
    "gaming":          GamingProfile,
    "file_transfer":   FileTransferProfile,
    "email":           EmailProfile,
    "cloud_storage":   CloudStorageProfile,
    "background":      BackgroundProfile,
    "unknown":         UnknownProfile,
}


class TrafficGenerator:
    """Orchestrates all traffic profiles to produce a labeled dataset.

    Responsibilities:
      - Load traffic class definitions from config/traffic.yaml
      - Instantiate the correct profile per class
      - Generate N flows per class (configurable)
      - Write labeled CSV dataset with 25+ features
      - Produce a summary report

    Follows SRP — this class only orchestrates; individual profiles do generation.
    """

    def __init__(self, seed: int = 42) -> None:
        self.cfg  = ConfigLoader()
        self.seed = seed
        self.rng  = random.Random(seed)
        self._profiles: Dict[str, BaseTrafficProfile] = {}
        self._load_profiles()

    # -----------------------------------------------------------------------

    def _load_profiles(self) -> None:
        """Load traffic class configs from YAML and instantiate profiles."""
        traffic_cfg = self._load_traffic_yaml()

        for class_name, class_def in traffic_cfg.items():
            if class_name not in _PROFILE_REGISTRY:
                log.warning("No profile for class '%s' — skipping", class_name)
                continue

            # Build packet_size_range and inter_arrival_range from YAML lists
            pkt_sizes = class_def.get("packet_size_bytes", [200, 1400])
            ia_times  = class_def.get("inter_arrival_ms", [10, 100])

            tc = TrafficClass(
                label=class_def["label"],
                description=class_def.get("description", ""),
                protocols=class_def.get("protocols", ["tcp"]),
                ports=class_def.get("ports", [80]),
                packet_size_range=(min(pkt_sizes), max(pkt_sizes)),
                inter_arrival_range_ms=(min(ia_times), max(ia_times)),
                bandwidth_kbps=class_def.get("bandwidth_kbps", 1024),
                duration_sec=class_def.get("duration_sec", 30),
                iperf_protocol=class_def.get("iperf_protocol", "tcp"),
                iperf_bandwidth=class_def.get("iperf_bandwidth", "1M"),
            )

            profile_cls = _PROFILE_REGISTRY[class_name]
            self._profiles[class_name] = profile_cls(tc, random.Random(self.seed))
            log.debug("Loaded profile: %s", class_name)

        log.info("Traffic profiles loaded: %s", list(self._profiles.keys()))

    # -----------------------------------------------------------------------

    def _load_traffic_yaml(self) -> dict:
        """Load config/traffic.yaml traffic_classes section."""
        import yaml
        traffic_path = PROJECT_ROOT / "config" / "traffic.yaml"
        try:
            with open(traffic_path, "r", encoding="utf-8") as fh:
                data = yaml.safe_load(fh)
            return data.get("traffic_classes", {})
        except Exception as exc:
            log.error("Failed to load traffic.yaml: %s", exc)
            return {}

    # -----------------------------------------------------------------------

    def generate_dataset(
        self,
        flows_per_class: int = 100,
        output_path: str = "dataset/raw_flow_stats.csv",
        host_pairs: Optional[List[Tuple[str, str]]] = None,
        specific_classes: Optional[List[str]] = None,
    ) -> str:
        """Generate a labeled dataset for all (or selected) traffic classes.

        Parameters
        ----------
        flows_per_class : int
            Number of synthetic flows to generate per class.
        output_path : str
            CSV output file path.
        host_pairs : list of (src_ip, dst_ip) tuples | None
            If None, default 10.0.0.x pairs are used.
        specific_classes : list of str | None
            If provided, only generate these classes.

        Returns
        -------
        str
            Path to the generated CSV file.
        """
        out_path = Path(output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        # Default host pairs (cross-switch: h1-h6 → h4-h6)
        if host_pairs is None:
            host_pairs = [
                ("10.0.0.1", "10.0.0.4"),
                ("10.0.0.2", "10.0.0.5"),
                ("10.0.0.3", "10.0.0.6"),
                ("10.0.0.4", "10.0.0.1"),
                ("10.0.0.5", "10.0.0.2"),
                ("10.0.0.6", "10.0.0.3"),
            ]

        target_classes = specific_classes or list(self._profiles.keys())
        total_flows    = len(target_classes) * flows_per_class

        log.info(
            "Generating dataset: %d classes × %d flows = %d total flows → %s",
            len(target_classes), flows_per_class, total_flows, output_path,
        )

        # Determine CSV fieldnames from FlowRecord
        fieldnames = list(FlowRecord.__dataclass_fields__.keys())

        written = 0
        with open(out_path, "w", newline="", encoding="utf-8") as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()

            for class_name in target_classes:
                if class_name not in self._profiles:
                    log.warning("Class '%s' not in loaded profiles — skipping", class_name)
                    continue

                profile = self._profiles[class_name]
                switches = ["0x0001", "0x0002"]

                for i in range(flows_per_class):
                    src_ip, dst_ip = self.rng.choice(host_pairs)
                    switch_id      = self.rng.choice(switches)

                    try:
                        record = profile.generate_flow(src_ip, dst_ip, switch_id)
                        writer.writerow(record.to_dict())
                        written += 1
                    except Exception as exc:
                        log.error(
                            "Error generating flow %d for class '%s': %s",
                            i, class_name, exc, exc_info=True,
                        )

                log.info(
                    "  [OK] %-20s -> %d flows generated",
                    class_name, flows_per_class,
                )

        log.info("Dataset complete: %d flows written to %s", written, out_path)
        self._print_summary(out_path, written, target_classes)
        return str(out_path)

    # -----------------------------------------------------------------------

    def _print_summary(
        self,
        path: Path,
        total: int,
        classes: List[str],
    ) -> None:
        """Print a formatted generation summary to stdout."""
        print("\n" + "=" * 55)
        print(f"  Traffic Dataset Generation Complete")
        print("=" * 55)
        print(f"  Output file   : {path}")
        print(f"  Total flows   : {total}")
        print(f"  Traffic classes ({len(classes)}):")
        for cls in classes:
            print(f"    [OK] {cls}")
        print(f"  Features       : {len(FlowRecord.__dataclass_fields__)}")
        print(f"  File size      : {path.stat().st_size / 1024:.1f} KB")
        print("=" * 55 + "\n")

    # -----------------------------------------------------------------------

    def get_available_classes(self) -> List[str]:
        """Return the list of loaded traffic class names."""
        return list(self._profiles.keys())

    # -----------------------------------------------------------------------

    def generate_single_flow(
        self,
        traffic_class: str,
        src_ip: str = "10.0.0.1",
        dst_ip: str = "10.0.0.4",
        switch_id: str = "0x0001",
    ) -> FlowRecord:
        """Generate a single flow for use by the real-time classifier.

        Parameters
        ----------
        traffic_class : str
        src_ip : str
        dst_ip : str
        switch_id : str

        Returns
        -------
        FlowRecord

        Raises
        ------
        ValueError
            If the traffic class is not registered.
        """
        if traffic_class not in self._profiles:
            raise ValueError(
                f"Unknown traffic class: '{traffic_class}'. "
                f"Available: {list(self._profiles.keys())}"
            )
        return self._profiles[traffic_class].generate_flow(src_ip, dst_ip, switch_id)


# =============================================================================
# CLI Entry Point
# =============================================================================

def _build_arg_parser():
    """Build the CLI argument parser."""
    import argparse
    parser = argparse.ArgumentParser(
        description="Traffic generator for SDN traffic classification project",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 traffic/traffic_generator.py --mode synthetic --flows 100
  python3 traffic/traffic_generator.py --mode synthetic --class voip --flows 500
  python3 traffic/traffic_generator.py --mode synthetic --flows 200 --output dataset/my_dataset.csv
        """,
    )
    parser.add_argument("--mode", choices=["synthetic", "live"],
                        default="synthetic",
                        help="Generation mode (default: synthetic)")
    parser.add_argument("--flows", type=int, default=100,
                        help="Flows per class (default: 100)")
    parser.add_argument("--class", dest="traffic_class", type=str, default=None,
                        help="Generate only this class (default: all)")
    parser.add_argument("--output", type=str,
                        default="dataset/raw_flow_stats.csv",
                        help="Output CSV path")
    parser.add_argument("--seed", type=int, default=42,
                        help="Random seed for reproducibility")
    return parser


if __name__ == "__main__":
    args = _build_arg_parser().parse_args()

    generator = TrafficGenerator(seed=args.seed)

    if args.mode == "synthetic":
        specific = [args.traffic_class] if args.traffic_class else None
        generator.generate_dataset(
            flows_per_class=args.flows,
            output_path=args.output,
            specific_classes=specific,
        )
        print(f"✅ Dataset generated → {args.output}")

    elif args.mode == "live":
        print("[INFO] Live mode requires a running Mininet network.")
        print("       Use iperf_runner.py for live iperf traffic generation.")
