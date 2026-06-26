"""
monitor/live_store.py
======================
Singleton Live Data Store — bridges the Ryu controller and the Flask dashboard.

Both modules import this file and share the same in-process Python objects.

Controller side (called by StatsCollector):
    from monitor.live_store import live_store
    live_store.push(record)

Dashboard side:
    from monitor.live_store import live_store
    flows   = live_store.get_recent(50)
    summary = live_store.get_summary()
    status  = live_store.get_status()

The store is reset only on process restart.
No disk I/O. No network. Thread-safe.

Design rationale:
    When Ryu and Flask run in the same OS process (ryu-manager starts the
    dashboard as a Ryu WSGI app, OR both are started separately but share
    the same Python interpreter via import), this module provides a
    zero-latency shared buffer.

    When running on separate machines or processes (production), replace
    this with Redis or a message queue — but for a B.Tech demo, shared
    memory is sufficient and simple.
"""

from __future__ import annotations

import threading
import time
from collections import deque, Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

# ── Controller health state ────────────────────────────────────────────────
_STATUS_DEFAULTS: Dict[str, Any] = {
    "controller":    "offline",    # "online" | "offline"
    "switches":      0,            # number of connected OVS switches
    "model":         "unknown",    # "loaded" | "missing" | "unknown"
    "model_classes": [],           # list of class names the model knows
    "uptime_sec":    0,
    "flows_total":   0,
    "last_seen":     None,         # ISO timestamp of last flow received
}


class _LiveStore:
    """Thread-safe in-memory store for live flow records and controller status.

    Attributes
    ----------
    _buffer : deque
        Rolling window of the most recent flow records.
    _status : dict
        Controller health / metadata.
    _lock : threading.Lock
        Protects both _buffer and _status.
    _start_time : float
        Unix timestamp when store was initialised.
    """

    def __init__(self, buffer_size: int = 1000) -> None:
        self._buffer: deque = deque(maxlen=buffer_size)
        self._status: Dict[str, Any] = dict(_STATUS_DEFAULTS)
        self._lock   = threading.Lock()
        self._start_time = time.time()

    # ── Write API (called by controller / StatsCollector) ─────────────────

    def push(self, record: Dict[str, Any]) -> None:
        """Add a live flow record to the buffer.

        Parameters
        ----------
        record : dict
            Must contain at minimum: timestamp, src_ip, dst_ip, protocol,
            packets_per_sec, bytes_per_sec, predicted_class, confidence.
        """
        with self._lock:
            self._buffer.append(record)
            self._status["flows_total"] += 1
            self._status["last_seen"]    = record.get("timestamp", _now())

    def set_controller_online(
        self,
        switch_count: int = 0,
        model_loaded: bool = False,
        model_classes: Optional[List[str]] = None,
    ) -> None:
        """Mark controller as online (call from switch_features_handler)."""
        with self._lock:
            self._status["controller"]    = "online"
            self._status["switches"]      = switch_count
            self._status["model"]         = "loaded" if model_loaded else "missing"
            self._status["model_classes"] = model_classes or []

    def set_controller_offline(self) -> None:
        """Mark controller as offline (call from DEAD_DISPATCHER handler)."""
        with self._lock:
            self._status["controller"] = "offline"

    def update_switch_count(self, count: int) -> None:
        """Update connected switch count."""
        with self._lock:
            self._status["switches"] = count

    # ── Read API (called by dashboard) ────────────────────────────────────

    def get_recent(self, n: int = 50) -> List[dict]:
        """Return the N most recent flow records."""
        with self._lock:
            records = list(self._buffer)
        return records[-n:] if len(records) > n else records

    def get_summary(self) -> Dict[str, Any]:
        """Return KPI summary for the dashboard Home page."""
        with self._lock:
            records = list(self._buffer)
            status  = dict(self._status)

        total   = len(records)
        uptime  = int(time.time() - self._start_time)

        if not records:
            return {
                "total_flows":    0,
                "live_flows":     0,
                "unique_classes": 0,
                "top_class":      "—",
                "avg_bps":        "0 B/s",
                "controller":     status["controller"],
                "switches":       status["switches"],
                "model":          status["model"],
                "uptime_sec":     uptime,
                "flows_total":    status["flows_total"],
            }

        counter   = Counter(r.get("predicted_class", "unknown") for r in records)
        top_class = counter.most_common(1)[0][0]
        avg_bps   = sum(float(r.get("bytes_per_sec", 0)) for r in records) / total

        # Human-readable bandwidth
        if avg_bps >= 1_048_576:
            bw_str = f"{avg_bps / 1_048_576:.1f} MB/s"
        elif avg_bps >= 1024:
            bw_str = f"{avg_bps / 1024:.1f} KB/s"
        else:
            bw_str = f"{avg_bps:.0f} B/s"

        return {
            "total_flows":    status["flows_total"],
            "live_flows":     total,
            "unique_classes": len(counter),
            "top_class":      top_class,
            "avg_bps":        bw_str,
            "controller":     status["controller"],
            "switches":       status["switches"],
            "model":          status["model"],
            "uptime_sec":     uptime,
            "flows_total":    status["flows_total"],
            "class_counts":   dict(counter),
            "last_seen":      status.get("last_seen", "—"),
        }

    def get_status(self) -> Dict[str, Any]:
        """Return controller / system health for /api/status."""
        with self._lock:
            status = dict(self._status)
        status["uptime_sec"] = int(time.time() - self._start_time)
        status["live_buffer_size"] = len(self._buffer)
        return status

    def get_time_series(self, points: int = 30) -> Dict[str, List]:
        """Return time-bucketed data for live Chart.js graphs.

        Returns
        -------
        dict with keys: labels, bandwidth, flow_count, class_counts
        """
        with self._lock:
            records = list(self._buffer)

        if not records:
            empty = [0] * points
            return {
                "labels":     [f"-{points - i}s" for i in range(points)],
                "bandwidth":  empty,
                "flow_count": empty,
                "classes":    {},
            }

        # Use last N records, group by approximate time bucket
        recent = records[-min(len(records), points * 10):]

        # Simple: split into `points` equal buckets
        bucket_size = max(1, len(recent) // points)
        bw_vals: List[float] = []
        fc_vals: List[int]   = []
        all_classes: Counter = Counter()

        for i in range(points):
            start = i * bucket_size
            end   = start + bucket_size
            chunk = recent[start:end]
            if chunk:
                bw_vals.append(
                    round(sum(float(r.get("bytes_per_sec", 0)) for r in chunk) / len(chunk), 1)
                )
                fc_vals.append(len(chunk))
                for r in chunk:
                    all_classes[r.get("predicted_class", "unknown")] += 1
            else:
                bw_vals.append(0)
                fc_vals.append(0)

        labels = [f"-{points - i}s" for i in range(points)]

        return {
            "labels":     labels,
            "bandwidth":  bw_vals,
            "flow_count": fc_vals,
            "classes":    dict(all_classes),
        }

    def is_controller_online(self) -> bool:
        """True if the controller has connected at least one switch."""
        with self._lock:
            return self._status["controller"] == "online"

    def clear(self) -> None:
        """Clear all buffered records (useful for testing)."""
        with self._lock:
            self._buffer.clear()


def _now() -> str:
    from datetime import datetime
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ── Module-level singleton ─────────────────────────────────────────────────
# Both controller and dashboard import this object directly.
# Python's import system guarantees only one instance per process.
live_store = _LiveStore(buffer_size=2000)
