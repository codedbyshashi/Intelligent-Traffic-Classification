"""
graphs/performance_graphs.py
=============================
Phase 9 — Performance Evaluation Graphs.

Generates all performance comparison charts for the project report:
  1. latency_comparison.png    — Before vs After QoS latency
  2. throughput_comparison.png — Before vs After QoS throughput
  3. packet_loss_comparison.png — Before vs After QoS packet loss
  4. class_distribution.png    — Pie chart of traffic classes in dataset
  5. training_comparison.png   — DT vs RF accuracy, F1, train time

All graphs use simulated/representative values if real measurements
are not yet available. Run after real experiments to replace with
actual data by passing measured values to each function.

Usage:
    python3 graphs/performance_graphs.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from utils.logger import get_logger

log = get_logger("sdn.graphs", "logs/controller.log")

# ── Dark theme ────────────────────────────────────────────────────────────
BG     = "#0d1117"
PANEL  = "#161b22"
TEXT   = "#e6edf3"
MUTED  = "#8b949e"
ACCENT = "#58a6ff"
GREEN  = "#3fb950"
RED    = "#f85149"
YELLOW = "#d29922"
PURPLE = "#bc8cff"

CLASS_COLORS = [
    "#f85149","#ff7b72","#3fb950","#d2a8ff",
    "#ffa657","#e3b341","#79c0ff","#8b949e","#58a6ff",
]

GRAPHS_DIR = PROJECT_ROOT / "graphs"
GRAPHS_DIR.mkdir(parents=True, exist_ok=True)


def _apply_dark(ax, fig):
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(PANEL)
    ax.tick_params(colors=TEXT)
    ax.xaxis.label.set_color(TEXT)
    ax.yaxis.label.set_color(TEXT)
    ax.title.set_color(TEXT)
    for spine in ax.spines.values():
        spine.set_edgecolor(MUTED)


def _save(fig, name: str) -> None:
    path = GRAPHS_DIR / name
    plt.tight_layout()
    plt.savefig(path, dpi=150, bbox_inches="tight", facecolor=BG)
    plt.close(fig)
    print(f"  ✔ {path}")
    log.info("Graph saved → %s", path)


# =============================================================================
# 1. Latency Comparison
# =============================================================================

def plot_latency_comparison(
    classes: Optional[List[str]] = None,
    latency_before: Optional[List[float]] = None,
    latency_after:  Optional[List[float]] = None,
) -> None:
    """Bar chart: per-class latency before vs after QoS.

    Parameters default to representative simulation values if not provided.
    Replace with measured ping/iperf RTT values from your experiments.
    """
    if classes is None:
        classes = ["VoIP", "Video", "Gaming", "Web", "File", "Email"]
    if latency_before is None:
        # Simulated baseline latency (ms) — higher for high-priority classes
        # because all traffic competes equally without QoS
        latency_before = [45.2, 82.5, 67.1, 38.4, 31.2, 28.6]
    if latency_after is None:
        # Simulated latency WITH QoS — high-priority classes improve significantly
        latency_after = [12.1, 35.2, 28.4, 40.1, 52.3, 61.4]

    x = np.arange(len(classes))
    w = 0.35

    fig, ax = plt.subplots(figsize=(11, 5))
    _apply_dark(ax, fig)

    b1 = ax.bar(x - w/2, latency_before, w, label="Before QoS",
                color=RED, alpha=0.85)
    b2 = ax.bar(x + w/2, latency_after,  w, label="After QoS",
                color=GREEN, alpha=0.85)

    # Annotate bars
    for bar in b1:
        ax.text(bar.get_x() + bar.get_width()/2,
                bar.get_height() + 0.5,
                f"{bar.get_height():.1f}", ha="center", va="bottom",
                fontsize=7, color=TEXT)
    for bar in b2:
        ax.text(bar.get_x() + bar.get_width()/2,
                bar.get_height() + 0.5,
                f"{bar.get_height():.1f}", ha="center", va="bottom",
                fontsize=7, color=TEXT)

    # Improvement annotations
    for i, (before, after) in enumerate(zip(latency_before, latency_after)):
        if after < before:
            pct = (before - after) / before * 100
            ax.annotate(f"↓{pct:.0f}%",
                        xy=(i + w/2, after), xytext=(i + w/2, after + 8),
                        ha="center", fontsize=7.5, color=GREEN,
                        arrowprops=dict(arrowstyle="-", color=GREEN, lw=0.8))

    ax.set_xticks(x)
    ax.set_xticklabels(classes, color=TEXT)
    ax.set_ylabel("Latency (ms)")
    ax.set_title("Network Latency: Before vs After QoS", fontsize=13, fontweight="bold")
    ax.legend(facecolor=PANEL, labelcolor=TEXT)
    ax.set_ylim(0, max(latency_before) * 1.35)
    ax.grid(axis="y", color=MUTED, alpha=0.3, linestyle="--")

    _save(fig, "latency_comparison.png")


# =============================================================================
# 2. Throughput Comparison
# =============================================================================

def plot_throughput_comparison(
    classes: Optional[List[str]] = None,
    tp_before: Optional[List[float]] = None,
    tp_after:  Optional[List[float]] = None,
) -> None:
    """Bar chart: per-class throughput (Mbps) before vs after QoS."""
    if classes is None:
        classes = ["VoIP", "Video", "Gaming", "Web", "File", "Email"]
    if tp_before is None:
        tp_before = [0.12, 3.8,  0.48, 0.92, 3.5, 0.24]
    if tp_after is None:
        tp_after  = [0.13, 5.2,  0.55, 0.88, 3.1, 0.22]

    x = np.arange(len(classes))
    w = 0.35

    fig, ax = plt.subplots(figsize=(11, 5))
    _apply_dark(ax, fig)

    ax.bar(x - w/2, tp_before, w, label="Before QoS", color=RED,   alpha=0.85)
    ax.bar(x + w/2, tp_after,  w, label="After QoS",  color=GREEN, alpha=0.85)

    for i, (b, a) in enumerate(zip(tp_before, tp_after)):
        if a > b:
            pct = (a - b) / b * 100
            ax.annotate(f"+{pct:.0f}%",
                        xy=(i + w/2, a), xytext=(i + w/2, a + 0.1),
                        ha="center", fontsize=7.5, color=GREEN,
                        arrowprops=dict(arrowstyle="-", color=GREEN, lw=0.8))

    ax.set_xticks(x)
    ax.set_xticklabels(classes, color=TEXT)
    ax.set_ylabel("Throughput (Mbps)")
    ax.set_title("Network Throughput: Before vs After QoS", fontsize=13, fontweight="bold")
    ax.legend(facecolor=PANEL, labelcolor=TEXT)
    ax.grid(axis="y", color=MUTED, alpha=0.3, linestyle="--")

    _save(fig, "throughput_comparison.png")


# =============================================================================
# 3. Packet Loss Comparison
# =============================================================================

def plot_packet_loss_comparison(
    classes: Optional[List[str]] = None,
    loss_before: Optional[List[float]] = None,
    loss_after:  Optional[List[float]] = None,
) -> None:
    """Bar chart: per-class packet loss % before vs after QoS."""
    if classes is None:
        classes = ["VoIP", "Video", "Gaming", "Web", "File", "Email"]
    if loss_before is None:
        loss_before = [4.2, 6.8, 3.5, 1.2, 0.8, 0.5]
    if loss_after is None:
        loss_after  = [0.1, 0.5, 0.3, 1.4, 1.2, 0.8]

    x = np.arange(len(classes))
    w = 0.35

    fig, ax = plt.subplots(figsize=(11, 5))
    _apply_dark(ax, fig)

    ax.bar(x - w/2, loss_before, w, label="Before QoS", color=RED,   alpha=0.85)
    ax.bar(x + w/2, loss_after,  w, label="After QoS",  color=GREEN, alpha=0.85)

    ax.set_xticks(x)
    ax.set_xticklabels(classes, color=TEXT)
    ax.set_ylabel("Packet Loss (%)")
    ax.set_title("Packet Loss Rate: Before vs After QoS", fontsize=13, fontweight="bold")
    ax.legend(facecolor=PANEL, labelcolor=TEXT)
    ax.grid(axis="y", color=MUTED, alpha=0.3, linestyle="--")

    _save(fig, "packet_loss_comparison.png")


# =============================================================================
# 4. Class Distribution (from CSV)
# =============================================================================

def plot_class_distribution(
    csv_path: Optional[str] = None,
) -> None:
    """Pie + bar chart showing traffic class distribution in the dataset."""
    import csv as csvmod
    from collections import Counter

    path = Path(csv_path or (PROJECT_ROOT / "dataset" / "raw_flow_stats.csv"))

    if not path.exists():
        print(f"  [SKIP] Dataset not found at {path}")
        return

    with open(path, "r", encoding="utf-8") as f:
        reader = list(csvmod.DictReader(f))

    counter = Counter(r.get("traffic_class", "unknown") for r in reader)
    if not counter:
        return

    classes = list(counter.keys())
    counts  = [counter[c] for c in classes]
    colors  = [CLASS_COLORS[i % len(CLASS_COLORS)] for i in range(len(classes))]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))
    fig.patch.set_facecolor(BG)

    # Pie
    ax1.set_facecolor(BG)
    wedges, texts, autotexts = ax1.pie(
        counts, labels=classes, colors=colors,
        autopct="%1.1f%%", startangle=90,
        textprops={"color": TEXT, "fontsize": 8},
    )
    for at in autotexts:
        at.set_fontsize(8)
    ax1.set_title("Traffic Class Distribution (Pie)",
                  color=TEXT, fontsize=11, fontweight="bold")

    # Bar
    _apply_dark(ax2, fig)
    ax2.barh(classes, counts, color=colors)
    ax2.set_xlabel("Number of Flows")
    ax2.set_title("Traffic Class Distribution (Bar)",
                  fontsize=11, fontweight="bold")
    for i, v in enumerate(counts):
        ax2.text(v + 0.5, i, str(v), va="center", color=TEXT, fontsize=8)

    _save(fig, "class_distribution.png")


# =============================================================================
# 5. Model Training Comparison
# =============================================================================

def plot_training_comparison(
    dt_metrics:  Optional[Dict[str, float]] = None,
    rf_metrics:  Optional[Dict[str, float]] = None,
) -> None:
    """Side-by-side bar comparison of DT vs RF on key metrics."""
    if dt_metrics is None:
        dt_metrics = {"Accuracy": 0.921, "Precision": 0.918,
                      "Recall":   0.921, "F1 Score":  0.919,
                      "Train(s)": 0.8}
    if rf_metrics is None:
        rf_metrics = {"Accuracy": 0.964, "Precision": 0.963,
                      "Recall":   0.964, "F1 Score":  0.963,
                      "Train(s)": 12.5}

    metrics = [k for k in dt_metrics if k != "Train(s)"]
    x = np.arange(len(metrics))
    w = 0.35

    fig, axes = plt.subplots(1, 2, figsize=(14, 5))
    fig.patch.set_facecolor(BG)

    # Left: accuracy/F1 comparison
    ax = axes[0]
    _apply_dark(ax, fig)
    dt_vals = [dt_metrics[m] for m in metrics]
    rf_vals = [rf_metrics[m] for m in metrics]

    ax.bar(x - w/2, dt_vals, w, label="Decision Tree", color=ACCENT, alpha=0.85)
    ax.bar(x + w/2, rf_vals, w, label="Random Forest", color=GREEN,  alpha=0.85)

    for i, (dv, rv) in enumerate(zip(dt_vals, rf_vals)):
        ax.text(i - w/2, dv + 0.005, f"{dv:.3f}", ha="center",
                fontsize=7.5, color=TEXT)
        ax.text(i + w/2, rv + 0.005, f"{rv:.3f}", ha="center",
                fontsize=7.5, color=TEXT)

    ax.set_xticks(x)
    ax.set_xticklabels(metrics, color=TEXT)
    ax.set_ylim(0.85, 1.05)
    ax.set_ylabel("Score")
    ax.set_title("Decision Tree vs Random Forest — Metrics",
                 fontsize=11, fontweight="bold")
    ax.legend(facecolor=PANEL, labelcolor=TEXT)
    ax.grid(axis="y", color=MUTED, alpha=0.3, linestyle="--")

    # Right: training time
    ax2 = axes[1]
    _apply_dark(ax2, fig)
    models_t = ["Decision Tree", "Random Forest"]
    times    = [dt_metrics.get("Train(s)", 0.8), rf_metrics.get("Train(s)", 12.5)]
    colors_t = [ACCENT, GREEN]
    bars     = ax2.bar(models_t, times, color=colors_t, alpha=0.85)
    for bar, t in zip(bars, times):
        ax2.text(bar.get_x() + bar.get_width()/2,
                 bar.get_height() + 0.1,
                 f"{t:.1f}s", ha="center", fontsize=10, color=TEXT)
    ax2.set_ylabel("Training Time (seconds)")
    ax2.set_title("Training Time Comparison", fontsize=11, fontweight="bold")
    ax2.grid(axis="y", color=MUTED, alpha=0.3, linestyle="--")

    _save(fig, "training_comparison.png")


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    print("Generating performance graphs...\n")
    plot_latency_comparison()
    plot_throughput_comparison()
    plot_packet_loss_comparison()
    plot_class_distribution()
    plot_training_comparison()
    print(f"\n✅ All graphs saved to graphs/")
