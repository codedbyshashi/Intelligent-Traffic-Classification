"""
docs/architecture/generate_architecture.py
==========================================
Generates all 10 architecture and UML diagrams for the SDN project.

Outputs (all under docs/architecture/ and docs/uml/):
  1.  system_architecture.png      — Full system with data + control flows
  2.  runtime_workflow.png         — End-to-end packet lifecycle
  3.  component_diagram.png        — Component responsibilities
  4.  data_flow_diagram.png        — DFD showing every data path
  5.  deployment_diagram.png       — Physical/virtual deployment view

docs/uml/:
  6.  sequence_classification.png  — Flow classification sequence
  7.  sequence_stats.png           — Stats collection sequence
  8.  sequence_dashboard.png       — Dashboard update sequence
  9.  sequence_qos.png             — QoS assignment sequence
  10. state_diagram.png            — Flow lifecycle state machine

Run:
    python3 docs/architecture/generate_architecture.py
"""

from __future__ import annotations
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
import numpy as np

# ─────────────────────────────────────────────────────────────────────────────
# Shared palette
# ─────────────────────────────────────────────────────────────────────────────
BG      = "#0d1117"
PANEL   = "#161b22"
BORDER  = "#30363d"
TEXT    = "#e6edf3"
MUTED   = "#8b949e"
ACCENT  = "#58a6ff"
GREEN   = "#3fb950"
YELLOW  = "#d29922"
RED     = "#f85149"
PURPLE  = "#bc8cff"
ORANGE  = "#ffa657"

def _fig(w=16, h=10):
    fig, ax = plt.subplots(figsize=(w, h))
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.axis("off")
    return fig, ax

def _box(ax, x, y, w, h, label, sub="", color=PANEL, fc=TEXT, fs=9, lw=1.5):
    p = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.06",
                        linewidth=lw, edgecolor=ACCENT,
                        facecolor=color, alpha=0.90, zorder=3)
    ax.add_patch(p)
    cy = y + h/2 + (0.12 if sub else 0)
    ax.text(x+w/2, cy, label, ha="center", va="center",
            color=fc, fontsize=fs, fontweight="bold", zorder=4)
    if sub:
        ax.text(x+w/2, y+h/2-0.18, sub, ha="center", va="center",
                color=MUTED, fontsize=7, zorder=4)

def _arrow(ax, x1, y1, x2, y2, color=ACCENT, lw=1.8, label="", rad=0):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle="->", color=color,
                                lw=lw, connectionstyle=f"arc3,rad={rad}"),
                zorder=5)
    if label:
        mx, my = (x1+x2)/2, (y1+y2)/2
        ax.text(mx+0.05, my+0.05, label, ha="center", va="bottom",
                fontsize=6.5, color=color,
                bbox=dict(boxstyle="round,pad=0.15", facecolor=BG,
                          edgecolor="none", alpha=0.85), zorder=6)

def _title(ax, t, sub=""):
    ax.text(0.5, 0.97, t, transform=ax.transAxes, ha="center", va="top",
            fontsize=14, fontweight="bold", color=TEXT)
    if sub:
        ax.text(0.5, 0.94, sub, transform=ax.transAxes, ha="center", va="top",
                fontsize=9, color=MUTED)

def _save(fig, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    plt.tight_layout(pad=0.5)
    plt.savefig(path, dpi=160, bbox_inches="tight", facecolor=BG)
    plt.close(fig)
    print(f"  ✔ {path}")


# ═════════════════════════════════════════════════════════════════════════════
# 1. SYSTEM ARCHITECTURE
# ═════════════════════════════════════════════════════════════════════════════
def system_architecture(out="docs/architecture/system_architecture.png"):
    fig, ax = _fig(18, 13)
    ax.set_xlim(0, 18); ax.set_ylim(0, 13)
    _title(ax, "System Architecture — Intelligent Traffic Classification & QoS SDN",
           "Data flow · Control flow · OpenFlow messages · ML pipeline · Dashboard updates")

    # ── Layer banners ──────────────────────────────────────────────────────
    layers = [
        (11.2, 12.0, 0.6, "① USER / TRAFFIC LAYER",  "#1a2a1a"),
        (9.0,  11.0, 1.0, "② DATA PLANE (OpenFlow Switches)", "#1a1a2e"),
        (6.6,   8.8, 2.2, "③ CONTROL PLANE (Ryu Controller)", "#1e1a0a"),
        (4.0,   6.4, 2.4, "④ INTELLIGENCE LAYER (ML + QoS)",  "#1a0d2e"),
        (1.4,   3.8, 2.4, "⑤ PRESENTATION LAYER (Dashboard)", "#0a1a1a"),
        (0.3,   1.2, 1.0, "⑥ PERSISTENCE (SQLite + CSV)",     "#1a1010"),
    ]
    for y_lo, y_hi, _, lbl, fc in layers:
        p = FancyBboxPatch((0.3, y_lo), 17.4, y_hi - y_lo,
                            boxstyle="round,pad=0.04",
                            facecolor=fc, edgecolor=BORDER, linewidth=0.8,
                            alpha=0.35, zorder=1)
        ax.add_patch(p)
        ax.text(0.55, (y_lo+y_hi)/2, lbl, ha="left", va="center",
                fontsize=8, color=MUTED, fontstyle="italic", zorder=2)

    # ── Traffic sources ────────────────────────────────────────────────────
    hosts = [("H1\nVoIP","#f85149"),(("H2\nVideo"),"#ff7b72"),
             ("H3\nWeb","#3fb950"),("H4\nGame","#d2a8ff"),
             ("H5\nFile","#ffa657"),("H6\nEmail","#e3b341")]
    for i,(lbl,c) in enumerate(hosts):
        _box(ax, 1.0+i*2.6, 11.35, 1.8, 0.55, lbl, color=c, fs=8)

    # ── Switches ───────────────────────────────────────────────────────────
    _box(ax, 2.5, 9.2, 3.5, 0.65, "S1 — OVS Switch", "dpid=0x0001 | OF 1.3",
         color="#0f2040", fs=9)
    _box(ax, 9.5, 9.2, 3.5, 0.65, "S2 — OVS Switch", "dpid=0x0002 | OF 1.3",
         color="#0f2040", fs=9)
    _box(ax, 6.3, 9.2, 2.8, 0.65, "Flow Tables\n& Meter Tables", "",
         color="#1a2030", fs=8)

    # ── Controller core ────────────────────────────────────────────────────
    _box(ax, 6.5, 7.15, 5.0, 1.35, "Ryu SDN Controller",
         "sdn_controller.py | OpenFlow 1.3 | TCP:6653",
         color="#2a1e00", fs=10)

    # Controller sub-services
    services = [
        (0.5, 6.85, "Stats\nCollector", GREEN),
        (3.0, 6.85, "ML\nClassifier", PURPLE),
        (5.5, 6.85, "QoS\nEngine", RED),
        (8.0, 6.85, "FlowMod\nManager", YELLOW),
        (10.5, 6.85,"REST\nAPI", ACCENT),
        (13.0, 6.85,"Logger\nService", ORANGE),
    ]
    for x, y, lbl, c in services:
        _box(ax, x, y, 2.2, 0.90, lbl, color=PANEL, fc=c, fs=8)

    # ── ML Pipeline ────────────────────────────────────────────────────────
    _box(ax, 0.5, 4.4, 3.5, 2.1,
         "ML Pipeline", "Decision Tree | Random Forest | XGBoost",
         color="#1e0a2e", fs=9)
    ml_steps = ["Feature Extraction", "Normalization",
                "Prediction", "Confidence Check"]
    for j, s in enumerate(ml_steps):
        ax.text(2.25, 5.95 - j*0.42, f"▶ {s}", ha="center",
                fontsize=7, color=MUTED, zorder=4)

    _box(ax, 4.5, 4.4, 3.5, 2.1,
         "QoS Policy Engine", "YAML rules | Priority | Queue | Meter",
         color="#2e0a0a", fs=9)
    qos_steps = ["Class → Policy", "Priority Assign",
                 "Queue Select", "FlowMod Build"]
    for j, s in enumerate(qos_steps):
        ax.text(6.25, 5.95 - j*0.42, f"▶ {s}", ha="center",
                fontsize=7, color=MUTED, zorder=4)

    _box(ax, 8.5, 4.4, 4.0, 2.1,
         "Flow State Machine", "New→Detected→Collecting→Predicted\n→QoS→Installed→Monitoring",
         color="#0a1e2e", fs=8.5)

    _box(ax, 13.0, 4.4, 4.5, 2.1,
         "Trained Models", "best_model.joblib\nlabel_encoder.joblib\nscaler.joblib",
         color="#0e1a10", fs=8.5)

    # ── Dashboard ─────────────────────────────────────────────────────────
    pages = ["Home","Live Traffic","Flow Stats","Topology","ML Predictions",
             "QoS Decisions","Bandwidth","Latency","Logs","Reports"]
    for k, pg in enumerate(pages):
        c = [ACCENT, GREEN, YELLOW, PURPLE, RED,
             ORANGE, "#79c0ff", "#e3b341", MUTED, GREEN][k]
        _box(ax, 0.5 + k*1.75, 1.6, 1.55, 0.65, pg, color=PANEL, fc=c, fs=7)

    _box(ax, 5.5, 2.55, 7.0, 0.95,
         "Flask Dashboard + WebSocket (Flask-SocketIO)",
         "13 pages | 10 REST APIs | Real-time push | Chart.js",
         color="#0a1a1a", fs=9)

    # ── Database ─────────────────────────────────────────────────────────
    _box(ax, 1.0, 0.35, 3.5, 0.75,
         "SQLite Database", "FlowHistory | Predictions | QoS | Metrics",
         color="#1a0a0a", fs=8)
    _box(ax, 5.0, 0.35, 3.5, 0.75,
         "CSV Export", "raw_flow_stats.csv | predictions.csv",
         color="#0a1a0a", fs=8)
    _box(ax, 9.0, 0.35, 3.5, 0.75,
         "Log Files", "controller.log | prediction.log | events.jsonl",
         color="#1a1a0a", fs=8)
    _box(ax, 13.0, 0.35, 4.0, 0.75,
         "Result Graphs", "graphs/ | report/ | docs/uml/",
         color="#0a0a1a", fs=8)

    # ── Arrows ────────────────────────────────────────────────────────────
    # Hosts → Switches
    for x in [2.4, 4.3, 9.3, 11.3]:
        _arrow(ax, x, 11.35, x, 9.85, color=GREEN, lw=1.5)
    # Switches → Controller
    _arrow(ax, 4.25, 9.2, 7.5, 8.5, color=YELLOW, lw=2, label="OF Packet-In")
    _arrow(ax, 11.25, 9.2, 10.0, 8.5, color=YELLOW, lw=2, label="OF Stats-Reply")
    # Controller → FlowMod back to switches
    _arrow(ax, 9.0, 7.5, 6.0, 9.2, color=RED, lw=2, label="FlowMod", rad=0.2)
    # Controller → ML
    _arrow(ax, 3.0, 6.85, 2.25, 6.5, color=PURPLE, lw=1.8)
    # Controller → QoS
    _arrow(ax, 5.5, 6.85, 6.25, 6.5, color=RED, lw=1.8)
    # ML → QoS
    _arrow(ax, 4.0, 5.5, 4.5, 5.5, color=PURPLE, lw=1.8, label="prediction")
    # QoS → FlowMod Mgr
    _arrow(ax, 8.0, 6.85, 9.0, 6.85, color=RED, lw=1.5)
    # REST API → Dashboard
    _arrow(ax, 11.0, 6.85, 9.0, 3.5, color=ACCENT, lw=1.8, label="WebSocket")
    # Dashboard → DB
    _arrow(ax, 7.5, 1.6, 2.75, 1.1, color=MUTED, lw=1.5)
    _arrow(ax, 8.5, 1.6, 6.75, 1.1, color=MUTED, lw=1.5)
    # Logger → files
    _arrow(ax, 14.0, 6.85, 10.75, 1.1, color=ORANGE, lw=1.3)

    _save(fig, out)


# ═════════════════════════════════════════════════════════════════════════════
# 2. RUNTIME WORKFLOW
# ═════════════════════════════════════════════════════════════════════════════
def runtime_workflow(out="docs/architecture/runtime_workflow.png"):
    fig, ax = _fig(12, 17)
    ax.set_xlim(0, 12); ax.set_ylim(0, 17)
    _title(ax, "End-to-End Runtime Workflow",
           "Complete packet lifecycle from arrival to performance monitoring")

    steps = [
        (15.5, "① Packet Arrives at Switch",          GREEN,  "Host generates traffic → OVS receives frame"),
        (14.5, "② Packet-In Event",                   ACCENT, "No matching flow entry → controller notified"),
        (13.5, "③ Controller Receives Packet",         YELLOW, "Ryu EventOFPPacketIn handler triggered"),
        (12.5, "④ Extract Flow 5-Tuple",               ACCENT, "src_ip, dst_ip, src_port, dst_port, protocol"),
        (11.5, "⑤ Poll Flow Statistics (2s interval)", GREEN,  "OFPFlowStatsRequest → OFPFlowStatsReply"),
        (10.5, "⑥ Compute 25+ Features",               ACCENT, "pps, bps, avg_pkt_size, inter_arrival, ..."),
        (9.5,  "⑦ Store to CSV + SQLite",              YELLOW, "dataset/raw_flow_stats.csv + FlowHistory table"),
        (8.5,  "⑧ Preprocess Features",                PURPLE, "Scale + encode + select top 20 features"),
        (7.5,  "⑨ ML Prediction",                      PURPLE, "Random Forest → class label + probability"),
        (6.5,  "⑩ Confidence Evaluation",              RED,    "confidence ≥ 0.60 → assign; else → unknown"),
        (5.5,  "⑪ Traffic Class Assignment",           RED,    "voip | video | gaming | web | ... | unknown"),
        (4.5,  "⑫ QoS Policy Lookup",                  ORANGE, "qos.yaml → priority, queue_id, bandwidth"),
        (3.5,  "⑬ Meter + Queue Selection",            ORANGE, "OpenFlow Meter Table + OVS HTB Queue"),
        (2.5,  "⑭ FlowMod Installation",               RED,    "OFPFlowMod → switch flow table updated"),
        (1.5,  "⑮ Dashboard WebSocket Push",           ACCENT, "Flask-SocketIO broadcasts to all clients"),
        (0.5,  "⑯ Database + Log + Repeat",            MUTED,  "SQLite write → log event → next poll cycle"),
    ]

    for y, label, color, detail in steps:
        # Main box
        p = FancyBboxPatch((1.0, y-0.38), 10.0, 0.72,
                            boxstyle="round,pad=0.05",
                            facecolor=PANEL, edgecolor=color,
                            linewidth=2, alpha=0.9, zorder=3)
        ax.add_patch(p)
        ax.text(1.6, y, label, ha="left", va="center",
                fontsize=9, fontweight="bold", color=color, zorder=4)
        ax.text(10.8, y, detail, ha="right", va="center",
                fontsize=7, color=MUTED, zorder=4)
        # Arrow down
        if y > 0.5:
            _arrow(ax, 6.0, y-0.38, 6.0, y-0.62, color=color, lw=2)

    # Feedback loop
    ax.annotate("", xy=(11.5, 15.5), xytext=(11.5, 0.5),
                arrowprops=dict(arrowstyle="->", color=GREEN,
                                lw=1.5, connectionstyle="arc3,rad=-0.4"),
                zorder=5)
    ax.text(11.8, 8.0, "Repeat\nevery\n2s", ha="center", fontsize=8,
            color=GREEN, rotation=90)

    _save(fig, out)


# ═════════════════════════════════════════════════════════════════════════════
# 3. SEQUENCE DIAGRAMS (4 diagrams)
# ═════════════════════════════════════════════════════════════════════════════
def _sequence(title, participants, messages, out):
    """Generic sequence diagram renderer."""
    n = len(participants)
    fig, ax = _fig(14, 9)
    ax.set_xlim(0, 14); ax.set_ylim(0, 9)
    _title(ax, title)

    # Participant boxes
    xs = np.linspace(1.0, 13.0, n)
    colors = [ACCENT, GREEN, YELLOW, PURPLE, RED, ORANGE, MUTED]
    for i, (name, sub) in enumerate(participants):
        c = colors[i % len(colors)]
        _box(ax, xs[i]-0.9, 7.9, 1.8, 0.85, name, sub, color=c, fs=8)
        ax.plot([xs[i], xs[i]], [0.3, 7.9], color=BORDER, lw=1, ls="--", zorder=1)

    # Messages
    y_start = 7.4
    dy = (y_start - 0.5) / max(len(messages), 1)

    for k, (frm, to, label, style) in enumerate(messages):
        y = y_start - k * dy
        x1, x2 = xs[frm], xs[to]
        c = colors[min(frm, to) % len(colors)]
        ls = "--" if style == "return" else "-"
        ax.annotate("", xy=(x2, y), xytext=(x1, y),
                    arrowprops=dict(arrowstyle="->", color=c, lw=1.8,
                                    linestyle=ls,
                                    connectionstyle="arc3,rad=0"), zorder=4)
        mx = (x1+x2)/2
        ax.text(mx, y+0.12, label, ha="center", fontsize=7.5, color=c,
                bbox=dict(boxstyle="round,pad=0.15", facecolor=BG,
                          edgecolor="none", alpha=0.85), zorder=5)

    _save(fig, out)


# ═════════════════════════════════════════════════════════════════════════════
# 4. FLOW STATE DIAGRAM
# ═════════════════════════════════════════════════════════════════════════════
def state_diagram(out="docs/uml/state_diagram.png"):
    fig, ax = _fig(14, 10)
    ax.set_xlim(0, 14); ax.set_ylim(0, 10)
    _title(ax, "Flow Lifecycle — State Machine",
           "Every network flow passes through these states")

    states = [
        (7.0, 9.0, "NEW FLOW",          ACCENT,  "Flow 5-tuple detected"),
        (7.0, 7.6, "DETECTED",          GREEN,   "Packet-In event fired"),
        (7.0, 6.2, "COLLECTING STATS",  YELLOW,  "Stats polling active"),
        (7.0, 4.8, "PREDICTING",        PURPLE,  "ML model running"),
        (7.0, 3.4, "QoS ASSIGNED",      RED,     "Policy applied"),
        (7.0, 2.0, "FLOWMOD INSTALLED", ORANGE,  "OF rule in switch"),
        (7.0, 0.7, "MONITORING",        MUTED,   "Periodic stats update"),
    ]

    # Error state
    _box(ax, 11.0, 4.5, 2.5, 0.75, "ERROR /\nFALLBACK", color="#2a0a0a",
         fc=RED, fs=8)

    for x, y, lbl, c, detail in states:
        _box(ax, x-2.0, y-0.3, 4.0, 0.55, lbl, color=PANEL, fc=c, fs=9)
        ax.text(x+2.2, y, f"← {detail}", ha="left", va="center",
                fontsize=7.5, color=MUTED)

    # Transitions
    for i in range(len(states)-1):
        _, y1, _, c, _ = states[i]
        _, y2, _, _, _ = states[i+1]
        _arrow(ax, 7.0, y1-0.3, 7.0, y2+0.25, color=states[i][3], lw=2)

    # Error transitions
    _arrow(ax, 9.0, 4.8-0.3, 11.0, 4.5+0.4, color=RED, lw=1.5, label="low conf")
    _arrow(ax, 9.0, 3.4-0.3, 11.0, 4.5, color=RED, lw=1.5, label="policy fail")
    _arrow(ax, 11.0, 4.5, 9.0, 6.2-0.3, color=MUTED, lw=1.5,
           label="retry/default", rad=-0.5)

    # Monitoring → loop back
    ax.annotate("", xy=(5.0, 9.0), xytext=(5.0, 0.7),
                arrowprops=dict(arrowstyle="->", color=GREEN, lw=1.5,
                                connectionstyle="arc3,rad=0.5"), zorder=4)
    ax.text(4.0, 4.8, "timeout /\nflow removed", ha="center", fontsize=7,
            color=GREEN, rotation=90)

    _save(fig, out)


# ═════════════════════════════════════════════════════════════════════════════
# MAIN
# ═════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    import os
    os.chdir(PROJECT_ROOT)
    print("Generating architecture diagrams...")

    system_architecture()
    runtime_workflow()
    state_diagram("docs/uml/state_diagram.png")

    # Sequence: Flow Classification
    _sequence(
        "Sequence — Traffic Classification",
        [("Host", ""), ("OVS Switch", "OF 1.3"), ("Ryu Controller", ""),
         ("ML Engine", "sklearn"), ("QoS Engine", ""), ("SQLite", "DB")],
        [
            (0, 1, "① Send Packet", "call"),
            (1, 2, "② Packet-In (no flow entry)", "call"),
            (2, 1, "③ Features-Request", "call"),
            (1, 2, "④ Stats-Reply", "return"),
            (2, 3, "⑤ classify(features)", "call"),
            (3, 2, "⑥ prediction + confidence", "return"),
            (2, 4, "⑦ get_policy(class)", "call"),
            (4, 2, "⑧ priority, queue, meter", "return"),
            (2, 1, "⑨ FlowMod + MeterMod", "call"),
            (2, 5, "⑩ INSERT flow record", "call"),
            (5, 2, "⑪ OK", "return"),
        ],
        "docs/uml/sequence_classification.png",
    )

    # Sequence: Stats Collection
    _sequence(
        "Sequence — Flow Statistics Collection",
        [("Timer (2s)", ""), ("Ryu App", ""), ("OVS Switch", ""),
         ("FeatureExtractor", ""), ("CSVWriter", ""), ("SQLite", "")],
        [
            (0, 1, "① poll() tick", "call"),
            (1, 2, "② OFPFlowStatsRequest", "call"),
            (2, 1, "③ OFPFlowStatsReply", "return"),
            (1, 3, "④ extract_features(stats)", "call"),
            (3, 1, "⑤ FlowRecord (25+ fields)", "return"),
            (1, 4, "⑥ write_row(record)", "call"),
            (1, 5, "⑦ insert(record)", "call"),
            (5, 1, "⑧ rowid", "return"),
        ],
        "docs/uml/sequence_stats.png",
    )

    # Sequence: Dashboard Update
    _sequence(
        "Sequence — Dashboard WebSocket Update",
        [("Browser", ""), ("Flask", ""), ("SocketIO", ""),
         ("DataStore", ""), ("Ryu REST", ""), ("Chart.js", "")],
        [
            (0, 1, "① GET /", "call"),
            (1, 0, "② index.html", "return"),
            (0, 2, "③ WebSocket connect", "call"),
            (1, 3, "④ get_live_data()", "call"),
            (3, 4, "⑤ GET /api/v1/flows", "call"),
            (4, 3, "⑥ JSON flows", "return"),
            (3, 1, "⑦ compiled payload", "return"),
            (2, 0, "⑧ emit('update', data)", "call"),
            (0, 5, "⑨ update charts", "call"),
        ],
        "docs/uml/sequence_dashboard.png",
    )

    # Sequence: QoS Assignment
    _sequence(
        "Sequence — QoS Policy Assignment",
        [("Classifier", ""), ("QoS Engine", ""), ("PolicyYAML", ""),
         ("FlowMod Mgr", ""), ("OVS Switch", ""), ("Logger", "")],
        [
            (0, 1, "① assign(class, flow_id)", "call"),
            (1, 2, "② lookup(class)", "call"),
            (2, 1, "③ {priority, queue, meter}", "return"),
            (1, 3, "④ build_flowmod(policy)", "call"),
            (3, 4, "⑤ OFPFlowMod", "call"),
            (4, 3, "⑥ BarrierReply", "return"),
            (3, 1, "⑦ install_ok", "return"),
            (1, 5, "⑧ log_decision()", "call"),
            (5, 1, "⑨ OK", "return"),
        ],
        "docs/uml/sequence_qos.png",
    )

    print("\n✅ All architecture diagrams generated.")
