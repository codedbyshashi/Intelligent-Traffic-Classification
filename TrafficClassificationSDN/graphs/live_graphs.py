"""
graphs/live_graphs.py
======================
Live Runtime Graph Generator — updates during controller operation.

Generates PNG files from real live_store data:
  - bandwidth_live.png       bytes/sec timeline from recent flows
  - flow_count_live.png      flow count per polling interval
  - class_distribution_live.png  real-time class prediction pie chart
  - queue_utilization_live.png   per-queue flow count bar chart

Usage (runs in background thread, called by dashboard):
    from graphs.live_graphs import update_live_graphs
    update_live_graphs()   # call every 30s or on demand

Or standalone:
    python graphs/live_graphs.py
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from pathlib import Path
from typing import Dict, List, Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

from utils.logger import get_logger

log = get_logger("sdn.graphs.live", "logs/controller.log")

# ── Dark theme ─────────────────────────────────────────────────────────────
BG      = "#0d1117"
PANEL   = "#161b22"
TEXT    = "#e6edf3"
MUTED   = "#8b949e"
ACCENT  = "#58a6ff"
GREEN   = "#3fb950"
RED     = "#f85149"
YELLOW  = "#d29922"
PURPLE  = "#bc8cff"
ORANGE  = "#ffa657"

CLASS_COLORS = {
    "voip":            "#f85149",
    "video_streaming": "#ff7b72",
    "gaming":          "#d2a8ff",
    "web_browsing":    "#3fb950",
    "cloud_storage":   "#79c0ff",
    "file_transfer":   "#ffa657",
    "email":           "#e3b341",
    "background":      "#8b949e",
    "unknown":         "#6e7681",
}

GRAPHS_DIR = PROJECT_ROOT / "graphs"
GRAPHS_DIR.mkdir(parents=True, exist_ok=True)

QOS_PRIORITY = {
    "voip": 65535, "video_streaming": 50000, "gaming": 45000,
    "web_browsing": 30000, "cloud_storage": 20000,
    "file_transfer": 15000, "email": 10000,
    "background": 5000, "unknown": 100,
}


def _apply_dark(ax: Any, fig: Any) -> None:
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(PANEL)
    ax.tick_params(colors=TEXT, labelsize=8)
    ax.xaxis.label.set_color(TEXT)
    ax.yaxis.label.set_color(TEXT)
    ax.title.set_color(TEXT)
    for spine in ax.spines.values():
        spine.set_edgecolor(MUTED)


def _save(fig: Any, name: str) -> None:
    path = GRAPHS_DIR / name
    plt.tight_layout()
    plt.savefig(path, dpi=120, bbox_inches="tight", facecolor=BG)
    plt.close(fig)
    log.info("Live graph saved -> %s", path)


def plot_bandwidth_live(records: List[dict]) -> None:
    """Bandwidth (bytes/sec) timeline from recent live flows."""
    if not records:
        return

    bps_vals = [float(r.get("bytes_per_sec", 0)) for r in records[-60:]]
    labels   = list(range(len(bps_vals)))

    # Convert to KB/s for readability
    kbps_vals = [v / 1024 for v in bps_vals]

    fig, ax = plt.subplots(figsize=(10, 4))
    _apply_dark(ax, fig)

    ax.fill_between(labels, kbps_vals, color=ACCENT, alpha=0.3)
    ax.plot(labels, kbps_vals, color=ACCENT, linewidth=1.5, label="KB/s")

    ax.set_xlabel("Flow Index (recent 60)")
    ax.set_ylabel("Bandwidth (KB/s)")
    ax.set_title("Live Bandwidth — Real Traffic from Ryu Controller",
                 fontsize=11, fontweight="bold")
    ax.legend(facecolor=PANEL, labelcolor=TEXT, fontsize=8)
    ax.grid(axis="y", color=MUTED, alpha=0.3, linestyle="--")

    # Mark high-bandwidth peaks
    if kbps_vals:
        peak_idx = int(np.argmax(kbps_vals))
        ax.annotate(
            f"Peak: {kbps_vals[peak_idx]:.1f} KB/s",
            xy=(peak_idx, kbps_vals[peak_idx]),
            xytext=(peak_idx + 2, kbps_vals[peak_idx] * 1.05),
            color=GREEN, fontsize=7,
            arrowprops=dict(arrowstyle="->", color=GREEN),
        )

    _save(fig, "bandwidth_live.png")


def plot_flow_count_live(records: List[dict]) -> None:
    """Flow count over time — number of flows per time bucket."""
    if not records:
        return

    # Bucket records into 20 groups
    n_buckets = min(20, len(records))
    chunk_size = max(1, len(records) // n_buckets)
    counts = []
    for i in range(n_buckets):
        start = i * chunk_size
        end   = start + chunk_size
        counts.append(len(records[start:end]))

    x = list(range(n_buckets))

    fig, ax = plt.subplots(figsize=(10, 4))
    _apply_dark(ax, fig)

    bars = ax.bar(x, counts, color=GREEN, alpha=0.85, width=0.7)
    for bar, cnt in zip(bars, counts):
        if cnt > 0:
            ax.text(bar.get_x() + bar.get_width() / 2,
                    bar.get_height() + 0.1,
                    str(cnt), ha="center", va="bottom",
                    color=TEXT, fontsize=7)

    ax.set_xlabel("Time Window")
    ax.set_ylabel("Flow Count")
    ax.set_title("Live Flow Count — Flows Collected Per Window",
                 fontsize=11, fontweight="bold")
    ax.grid(axis="y", color=MUTED, alpha=0.3, linestyle="--")

    _save(fig, "flow_count_live.png")


def plot_class_distribution_live(records: List[dict]) -> None:
    """Pie chart showing real ML prediction class distribution from live flows."""
    if not records:
        return

    counter = Counter(r.get("predicted_class", "unknown") for r in records)
    if not counter:
        return

    classes = list(counter.keys())
    counts  = [counter[c] for c in classes]
    colors  = [CLASS_COLORS.get(c, MUTED) for c in classes]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))
    fig.patch.set_facecolor(BG)

    # Pie chart
    ax1.set_facecolor(BG)
    wedges, texts, autotexts = ax1.pie(
        counts, labels=classes, colors=colors,
        autopct="%1.1f%%", startangle=90,
        textprops={"color": TEXT, "fontsize": 8},
        pctdistance=0.82,
    )
    for at in autotexts:
        at.set_fontsize(7)
    ax1.set_title("Live Traffic Class Distribution\n(Real RF Predictions)",
                  color=TEXT, fontsize=10, fontweight="bold")

    # Horizontal bar
    _apply_dark(ax2, fig)
    sorted_items = sorted(zip(counts, classes, colors), reverse=True)
    s_counts, s_classes, s_colors = zip(*sorted_items) if sorted_items else ([], [], [])
    bars = ax2.barh(s_classes, s_counts, color=s_colors, alpha=0.85)
    for bar, cnt in zip(bars, s_counts):
        ax2.text(bar.get_width() + 0.2, bar.get_y() + bar.get_height() / 2,
                 str(cnt), va="center", color=TEXT, fontsize=8)
    ax2.set_xlabel("Flow Count")
    ax2.set_title("Class Counts", fontsize=10, fontweight="bold")
    ax2.grid(axis="x", color=MUTED, alpha=0.3, linestyle="--")

    _save(fig, "class_distribution_live.png")


def plot_queue_utilization_live(records: List[dict]) -> None:
    """Per-queue flow count bar chart based on predicted class -> queue mapping."""
    if not records:
        return

    QUEUE_MAP = {
        "voip": 0, "video_streaming": 1, "gaming": 2,
        "web_browsing": 3, "cloud_storage": 4,
        "file_transfer": 5, "email": 6, "background": 7, "unknown": 7,
    }
    QUEUE_NAMES = [
        "Q0 VoIP", "Q1 Video", "Q2 Gaming", "Q3 Web",
        "Q4 Cloud", "Q5 File", "Q6 Email", "Q7 BG/Unk"
    ]
    QUEUE_COLORS = [
        RED, ORANGE, PURPLE, GREEN,
        ACCENT, YELLOW, "#79c0ff", MUTED,
    ]

    queue_counts = [0] * 8
    for r in records:
        cls = r.get("predicted_class", "unknown")
        q   = QUEUE_MAP.get(cls, 7)
        queue_counts[q] += 1

    fig, ax = plt.subplots(figsize=(10, 4))
    _apply_dark(ax, fig)

    x    = list(range(8))
    bars = ax.bar(x, queue_counts, color=QUEUE_COLORS, alpha=0.85, width=0.6)
    ax.set_xticks(x)
    ax.set_xticklabels(QUEUE_NAMES, color=TEXT, fontsize=8)

    for bar, cnt in zip(bars, queue_counts):
        if cnt > 0:
            ax.text(bar.get_x() + bar.get_width() / 2,
                    bar.get_height() + 0.1,
                    str(cnt), ha="center", va="bottom",
                    color=TEXT, fontsize=8)

    ax.set_ylabel("Flow Count")
    ax.set_title("Queue Utilization — Flows per OVS Queue (Live)",
                 fontsize=11, fontweight="bold")
    ax.grid(axis="y", color=MUTED, alpha=0.3, linestyle="--")

    _save(fig, "queue_utilization_live.png")


def update_live_graphs() -> None:
    """Generate all live graphs from current live_store data.

    Called periodically from the dashboard background thread
    or manually by the user.
    """
    try:
        from monitor.live_store import live_store
        records = live_store.get_recent(500)
    except ImportError:
        log.warning("live_store not available — using empty records")
        records = []

    if not records:
        log.info("No live records yet — skipping live graph generation")
        return

    log.info("Updating live graphs (%d records)", len(records))
    plot_bandwidth_live(records)
    plot_flow_count_live(records)
    plot_class_distribution_live(records)
    plot_queue_utilization_live(records)
    log.info("Live graphs updated -> graphs/")


# =============================================================================
# Standalone entry point (for testing without Ryu)
# =============================================================================

if __name__ == "__main__":
    # Generate sample graphs using dummy data for testing
    import random
    classes = ["voip", "video_streaming", "gaming", "web_browsing",
               "file_transfer", "email", "background", "unknown"]
    dummy = []
    for i in range(200):
        cls = random.choices(classes, weights=[5, 10, 8, 30, 15, 10, 15, 7])[0]
        dummy.append({
            "predicted_class": cls,
            "bytes_per_sec":   random.uniform(500, 50000),
            "packets_per_sec": random.uniform(1, 200),
            "confidence":      random.uniform(0.6, 1.0),
        })

    print("Generating live graphs with dummy data...")
    plot_bandwidth_live(dummy)
    plot_flow_count_live(dummy)
    plot_class_distribution_live(dummy)
    plot_queue_utilization_live(dummy)
    print("Done. Check graphs/ directory.")
