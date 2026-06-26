"""
monitor/stats_collector.py
===========================
Flow Statistics Collector — writes labeled flow records to CSV.

Responsibilities:
  - Accept flow feature dicts from the controller
  - Append records to dataset/raw_flow_stats.csv
  - Keep an in-memory buffer of recent flows for the dashboard
  - Handle file errors gracefully (log and continue)

Usage:
    from monitor.stats_collector import StatsCollector
    sc = StatsCollector()
    sc.write_record(features, predicted_class="voip", confidence=0.92, dpid=1)
    recent = sc.get_recent(n=20)
"""

from __future__ import annotations

import csv
import threading
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from utils.logger import get_logger
from utils.helpers import ConfigLoader, get_timestamp
from monitor.live_store import live_store

log = get_logger("sdn.monitor", "logs/monitor.log")
cfg = ConfigLoader()

# CSV column order — matches database.yaml flow_stats_columns
CSV_COLUMNS = [
    "timestamp", "switch_id",
    "src_ip", "dst_ip", "src_port", "dst_port", "protocol",
    "packet_count", "byte_count", "flow_duration_sec",
    "packets_per_sec", "bytes_per_sec", "avg_packet_size_bytes",
    "predicted_class", "confidence",
]


class StatsCollector:
    """Collects and persists flow statistics to CSV.

    Thread-safe: the controller's green-threads call write_record()
    concurrently, so a lock protects the CSV file.

    Parameters
    ----------
    output_path : str | None
        CSV output file path. Defaults to config value.
    buffer_size : int
        Number of recent records kept in memory for dashboard queries.
    """

    def __init__(
        self,
        output_path: Optional[str] = None,
        buffer_size: int = 200,
    ) -> None:
        raw = output_path or cfg.get("monitor.output_csv", "logs/live_flow_stats.csv")
        self._output_path = Path(raw) if Path(raw).is_absolute() else PROJECT_ROOT / raw
        self._buffer: Deque[dict] = deque(maxlen=buffer_size)
        self._lock   = threading.Lock()
        self._total_written = 0
        self._ensure_csv_exists()
        log.info("StatsCollector ready -> %s", self._output_path)

    # ──────────────────────────────────────────────────────────────────────
    # CSV Management
    # ──────────────────────────────────────────────────────────────────────

    def _ensure_csv_exists(self) -> None:
        """Create the CSV file with headers if it does not already exist."""
        self._output_path.parent.mkdir(parents=True, exist_ok=True)
        if not self._output_path.exists():
            with open(self._output_path, "w", newline="", encoding="utf-8") as f:
                csv.DictWriter(f, fieldnames=CSV_COLUMNS).writeheader()
            log.info("Created CSV: %s", self._output_path)

    # ──────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────

    def write_record(
        self,
        features: Dict[str, Any],
        predicted_class: str = "unknown",
        confidence: float = 0.0,
        dpid: int = 0,
    ) -> bool:
        """Append one flow record to the CSV and the in-memory buffer.

        Parameters
        ----------
        features : dict
            Feature dict from SDNController._extract_features().
        predicted_class : str
        confidence : float
        dpid : int

        Returns
        -------
        bool
            True if record was written successfully.
        """
        record: Dict[str, Any] = {
            "timestamp":             features.get("timestamp", get_timestamp()),
            "switch_id":             features.get("switch_id", f"0x{dpid:016x}"),
            "src_ip":                features.get("src_ip", ""),
            "dst_ip":                features.get("dst_ip", ""),
            "src_port":              features.get("src_port", 0),
            "dst_port":              features.get("dst_port", 0),
            "protocol":              features.get("protocol", 0),
            "packet_count":          features.get("packet_count", 0),
            "byte_count":            features.get("byte_count", 0),
            "flow_duration_sec":     features.get("flow_duration_sec", 0.0),
            "packets_per_sec":       features.get("packets_per_sec", 0.0),
            "bytes_per_sec":         features.get("bytes_per_sec", 0.0),
            "avg_packet_size_bytes": features.get("avg_packet_size_bytes", 0.0),
            "predicted_class":       predicted_class,
            "confidence":            round(confidence, 4),
        }

        try:
            with self._lock:
                with open(self._output_path, "a", newline="", encoding="utf-8") as f:
                    writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
                    writer.writerow(record)
                self._buffer.append(record)
                self._total_written += 1

            # Push to shared live_store so dashboard can read in real-time
            live_store.push(record)
            return True

        except OSError as exc:
            log.error("CSV write failed: %s", exc)
            return False

    def get_recent(self, n: int = 20) -> List[dict]:
        """Return the N most recent flow records from the in-memory buffer.

        Parameters
        ----------
        n : int

        Returns
        -------
        list of dict
        """
        with self._lock:
            records = list(self._buffer)
        return records[-n:]

    def get_stats_summary(self) -> dict:
        """Return a summary dict for the dashboard home page."""
        with self._lock:
            total = self._total_written
            recent = list(self._buffer)

        if not recent:
            return {"total_flows": total, "top_class": "—",
                    "avg_bytes_per_sec": 0.0}

        # Most common predicted class in the buffer
        from collections import Counter
        counter = Counter(r["predicted_class"] for r in recent)
        top_class = counter.most_common(1)[0][0]

        avg_bps = sum(r.get("bytes_per_sec", 0) for r in recent) / len(recent)

        return {
            "total_flows":      total,
            "top_class":        top_class,
            "avg_bytes_per_sec": round(avg_bps, 2),
        }

    @property
    def total_written(self) -> int:
        """Total records written to CSV since startup."""
        return self._total_written
