"""
topology/topology_diagram.py
==============================
Generates high-quality visual diagrams of the SDN network topology.

Produces three diagrams:
  1. docs/network_topology.png        — Clean network graph (NetworkX)
  2. docs/topology_detailed.png       — Annotated diagram with link parameters
  3. docs/topology_flow_diagram.png   — OpenFlow message flow sequence

Run:
    python3 topology/topology_diagram.py
"""

import sys
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.patheffects as pe
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
import networkx as nx
import numpy as np

from utils.helpers import ConfigLoader
from utils.logger import get_logger

log = get_logger(__name__, "logs/topology.log")

# ---------------------------------------------------------------------------
# Shared Color Palette
# ---------------------------------------------------------------------------
PALETTE = {
    "bg":           "#0d1117",
    "panel":        "#161b22",
    "border":       "#30363d",
    "accent":       "#58a6ff",
    "accent2":      "#3fb950",
    "warn":         "#d29922",
    "danger":       "#f85149",
    "text":         "#e6edf3",
    "muted":        "#8b949e",
    # Node types
    "controller":   "#d29922",   # Gold
    "switch":       "#1f6feb",   # Blue
    "host_voip":    "#f85149",   # Red
    "host_video":   "#ff7b72",   # Salmon
    "host_web":     "#3fb950",   # Green
    "host_gaming":  "#d2a8ff",   # Purple
    "host_file":    "#ffa657",   # Orange
    "host_email":   "#79c0ff",   # Light blue
    # Link types
    "link_host":    "#30363d",
    "link_switch":  "#58a6ff",
    "link_ctrl":    "#d29922",
}

HOST_TRAFFIC = {
    "H1\n10.0.0.1": ("VoIP",           "host_voip"),
    "H2\n10.0.0.2": ("Video Stream",   "host_video"),
    "H3\n10.0.0.3": ("Web Browse",     "host_web"),
    "H4\n10.0.0.4": ("Gaming",         "host_gaming"),
    "H5\n10.0.0.5": ("File Transfer",  "host_file"),
    "H6\n10.0.0.6": ("Email",          "host_email"),
}


# =============================================================================
# Diagram 1: Clean Network Topology
# =============================================================================

def draw_network_topology(output_path: str = "docs/network_topology.png") -> None:
    """Draw a clean, publication-quality network topology diagram.
    
    Layout:
      - Controller at top center (gold diamond)
      - S1 (left) and S2 (right) connected by inter-switch link
      - H1, H2, H3 hanging below S1
      - H4, H5, H6 hanging below S2
      - Dashed lines from controller to both switches
    """
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    cfg = ConfigLoader()

    bw     = cfg.get("topology.link_bandwidth_mbps", 10)
    delay  = cfg.get("topology.link_delay_ms", 5)
    loss   = cfg.get("topology.link_loss_percent", 0)

    fig, ax = plt.subplots(figsize=(14, 9))
    fig.patch.set_facecolor(PALETTE["bg"])
    ax.set_facecolor(PALETTE["bg"])
    ax.set_xlim(-1, 13)
    ax.set_ylim(-1, 9)
    ax.axis("off")

    # -----------------------------------------------------------------------
    # Title
    # -----------------------------------------------------------------------
    ax.text(6, 8.5, "SDN Network Topology",
            ha="center", fontsize=15, fontweight="bold", color=PALETTE["text"])
    ax.text(6, 8.1, "6 Hosts  |  2 OVS Switches  |  Ryu Controller  |  OpenFlow 1.3",
            ha="center", fontsize=9, color=PALETTE["muted"])

    # -----------------------------------------------------------------------
    # Helper: Draw node
    # -----------------------------------------------------------------------
    def draw_node(ax, x, y, label, shape="circle", color="#333",
                  size=0.55, fontsize=9, sublabel=""):
        if shape == "diamond":
            diamond = plt.Polygon(
                [[x, y + size], [x + size, y], [x, y - size], [x - size, y]],
                closed=True, facecolor=color, edgecolor=PALETTE["accent"],
                linewidth=2, zorder=5,
            )
            ax.add_patch(diamond)
        elif shape == "rect":
            rect = FancyBboxPatch(
                (x - size * 1.2, y - size * 0.7),
                size * 2.4, size * 1.4,
                boxstyle="round,pad=0.05",
                facecolor=color, edgecolor=PALETTE["accent"],
                linewidth=1.5, zorder=5,
            )
            ax.add_patch(rect)
        else:
            circle = plt.Circle((x, y), size, color=color,
                                 ec=PALETTE["accent"], linewidth=1.5, zorder=5)
            ax.add_patch(circle)

        ax.text(x, y + (0.12 if sublabel else 0), label,
                ha="center", va="center",
                fontsize=fontsize, fontweight="bold",
                color=PALETTE["text"], zorder=6)
        if sublabel:
            ax.text(x, y - 0.22, sublabel,
                    ha="center", va="center",
                    fontsize=7, color=PALETTE["muted"], zorder=6)

    # -----------------------------------------------------------------------
    # Helper: Draw link
    # -----------------------------------------------------------------------
    def draw_link(ax, x1, y1, x2, y2, label="", color=PALETTE["link_host"],
                  style="-", lw=1.5, offset=0.0):
        ax.plot([x1, x2], [y1, y2], color=color, lw=lw,
                linestyle=style, zorder=2, alpha=0.85)
        if label:
            mx, my = (x1 + x2) / 2 + offset, (y1 + y2) / 2
            ax.text(mx, my, label, ha="center", va="center",
                    fontsize=7, color=PALETTE["accent"],
                    bbox=dict(boxstyle="round,pad=0.2", facecolor=PALETTE["panel"],
                              edgecolor="none", alpha=0.85),
                    zorder=7)

    # -----------------------------------------------------------------------
    # Controller
    # -----------------------------------------------------------------------
    cx, cy = 6.0, 7.2
    draw_node(ax, cx, cy, "Ryu Controller\n127.0.0.1:6653",
              shape="rect", color=PALETTE["controller"],
              size=0.6, fontsize=8.5)

    # -----------------------------------------------------------------------
    # Switches
    # -----------------------------------------------------------------------
    s1x, s1y = 3.0, 5.0
    s2x, s2y = 9.0, 5.0

    draw_node(ax, s1x, s1y, "S1\n(OVS)", shape="rect",
              color=PALETTE["switch"], size=0.55, fontsize=9,
              sublabel="dpid=0001")
    draw_node(ax, s2x, s2y, "S2\n(OVS)", shape="rect",
              color=PALETTE["switch"], size=0.55, fontsize=9,
              sublabel="dpid=0002")

    # Controller → Switches (OpenFlow control channel)
    draw_link(ax, cx - 0.7, cy - 0.6, s1x + 0.55, s1y + 0.55,
              label="OF 1.3\nTCP:6653", color=PALETTE["link_ctrl"],
              style="--", lw=2.0, offset=-0.3)
    draw_link(ax, cx + 0.7, cy - 0.6, s2x - 0.55, s2y + 0.55,
              label="OF 1.3\nTCP:6653", color=PALETTE["link_ctrl"],
              style="--", lw=2.0, offset=0.3)

    # Inter-switch link
    draw_link(ax, s1x + 0.66, s1y, s2x - 0.66, s2y,
              label=f"100 Mbps | {delay}ms delay",
              color=PALETTE["link_switch"], lw=3, offset=0.0)

    # -----------------------------------------------------------------------
    # Hosts — S1 side
    # -----------------------------------------------------------------------
    s1_hosts = [
        (1.0, 2.8, "H1\n10.0.0.1", "VoIP",         "host_voip"),
        (3.0, 2.8, "H2\n10.0.0.2", "Video Stream",  "host_video"),
        (5.0, 2.8, "H3\n10.0.0.3", "Web Browse",    "host_web"),
    ]
    for hx, hy, label, traffic, color_key in s1_hosts:
        draw_node(ax, hx, hy, label, shape="circle",
                  color=PALETTE[color_key], size=0.5, fontsize=8)
        # Traffic class badge
        ax.text(hx, hy - 0.85, traffic, ha="center",
                fontsize=7, color=PALETTE[color_key],
                bbox=dict(boxstyle="round,pad=0.2",
                          facecolor=PALETTE["panel"],
                          edgecolor=PALETTE[color_key], alpha=0.9),
                zorder=7)
        draw_link(ax, hx, hy + 0.5, s1x,
                  s1y - 0.55 if hx == 3.0 else s1y - 0.4,
                  label=f"{bw}M / {delay}ms",
                  color=PALETTE["link_host"], lw=1.5, offset=0.0)

    # -----------------------------------------------------------------------
    # Hosts — S2 side
    # -----------------------------------------------------------------------
    s2_hosts = [
        (7.0, 2.8, "H4\n10.0.0.4", "Gaming",        "host_gaming"),
        (9.0, 2.8, "H5\n10.0.0.5", "File Transfer",  "host_file"),
        (11.0, 2.8, "H6\n10.0.0.6", "Email",         "host_email"),
    ]
    for hx, hy, label, traffic, color_key in s2_hosts:
        draw_node(ax, hx, hy, label, shape="circle",
                  color=PALETTE[color_key], size=0.5, fontsize=8)
        ax.text(hx, hy - 0.85, traffic, ha="center",
                fontsize=7, color=PALETTE[color_key],
                bbox=dict(boxstyle="round,pad=0.2",
                          facecolor=PALETTE["panel"],
                          edgecolor=PALETTE[color_key], alpha=0.9),
                zorder=7)
        draw_link(ax, hx, hy + 0.5, s2x,
                  s2y - 0.55 if hx == 9.0 else s2y - 0.4,
                  label=f"{bw}M / {delay}ms",
                  color=PALETTE["link_host"], lw=1.5, offset=0.0)

    # -----------------------------------------------------------------------
    # Legend
    # -----------------------------------------------------------------------
    legend_items = [
        mpatches.Patch(color=PALETTE["controller"], label="Ryu SDN Controller"),
        mpatches.Patch(color=PALETTE["switch"],     label="OVS Switch (OpenFlow 1.3)"),
        mpatches.Patch(color=PALETTE["host_voip"],  label="VoIP Host"),
        mpatches.Patch(color=PALETTE["host_video"], label="Video Host"),
        mpatches.Patch(color=PALETTE["host_web"],   label="Web Host"),
        mpatches.Patch(color=PALETTE["host_gaming"],label="Gaming Host"),
        mpatches.Patch(color=PALETTE["host_file"],  label="File Transfer Host"),
        mpatches.Patch(color=PALETTE["host_email"], label="Email Host"),
    ]
    legend = ax.legend(
        handles=legend_items,
        loc="lower center",
        ncol=4,
        facecolor=PALETTE["panel"],
        edgecolor=PALETTE["border"],
        labelcolor=PALETTE["text"],
        fontsize=8,
        framealpha=0.9,
        bbox_to_anchor=(0.5, -0.02),
    )

    # -----------------------------------------------------------------------
    # Link type annotations
    # -----------------------------------------------------------------------
    ax.plot([], [], color=PALETTE["link_ctrl"],   lw=2, ls="--", label="OpenFlow Control")
    ax.plot([], [], color=PALETTE["link_switch"],  lw=3, ls="-",  label="Inter-switch ISL")
    ax.plot([], [], color=PALETTE["link_host"],    lw=1.5, ls="-",label="Host Access Link")

    plt.tight_layout(pad=1.0)
    plt.savefig(output_path, dpi=150, bbox_inches="tight",
                facecolor=PALETTE["bg"])
    plt.close()
    log.info("Network topology diagram → %s", output_path)
    print(f"✅ Network topology saved     → {output_path}")


# =============================================================================
# Diagram 2: Detailed Annotated Topology
# =============================================================================

def draw_detailed_topology(output_path: str = "docs/topology_detailed.png") -> None:
    """Draw a detailed annotated topology with IP/MAC table and QoS info."""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    cfg = ConfigLoader()

    fig = plt.figure(figsize=(18, 10))
    fig.patch.set_facecolor(PALETTE["bg"])

    # Left panel: topology graph
    ax_topo = fig.add_axes([0.0, 0.0, 0.60, 1.0])
    ax_topo.set_facecolor(PALETTE["bg"])
    ax_topo.axis("off")

    # Right panel: host info table
    ax_table = fig.add_axes([0.60, 0.05, 0.38, 0.90])
    ax_table.set_facecolor(PALETTE["panel"])
    ax_table.axis("off")

    # -----------------------------------------------------------------------
    # NetworkX graph in left panel
    # -----------------------------------------------------------------------
    G = nx.Graph()
    nodes = {
        "Ryu\nController": {"x": 0.0,  "y": 2.5,  "color": PALETTE["controller"], "size": 2500},
        "S1\n(OVS)":        {"x": -2.0, "y": 1.0,  "color": PALETTE["switch"],     "size": 2000},
        "S2\n(OVS)":        {"x": 2.0,  "y": 1.0,  "color": PALETTE["switch"],     "size": 2000},
        "H1\nVoIP":         {"x": -3.5, "y": -0.5, "color": PALETTE["host_voip"],  "size": 1500},
        "H2\nVideo":        {"x": -2.0, "y": -0.5, "color": PALETTE["host_video"], "size": 1500},
        "H3\nWeb":          {"x": -0.5, "y": -0.5, "color": PALETTE["host_web"],   "size": 1500},
        "H4\nGame":         {"x": 0.5,  "y": -0.5, "color": PALETTE["host_gaming"],"size": 1500},
        "H5\nFile":         {"x": 2.0,  "y": -0.5, "color": PALETTE["host_file"],  "size": 1500},
        "H6\nEmail":        {"x": 3.5,  "y": -0.5, "color": PALETTE["host_email"], "size": 1500},
    }
    for n, attrs in nodes.items():
        G.add_node(n)

    edges = [
        ("Ryu\nController", "S1\n(OVS)"),
        ("Ryu\nController", "S2\n(OVS)"),
        ("S1\n(OVS)", "S2\n(OVS)"),
        ("S1\n(OVS)", "H1\nVoIP"),
        ("S1\n(OVS)", "H2\nVideo"),
        ("S1\n(OVS)", "H3\nWeb"),
        ("S2\n(OVS)", "H4\nGame"),
        ("S2\n(OVS)", "H5\nFile"),
        ("S2\n(OVS)", "H6\nEmail"),
    ]
    G.add_edges_from(edges)

    pos = {n: (attrs["x"], attrs["y"]) for n, attrs in nodes.items()}
    node_colors = [nodes[n]["color"] for n in G.nodes()]
    node_sizes  = [nodes[n]["size"]  for n in G.nodes()]

    nx.draw_networkx(
        G, pos=pos, ax=ax_topo,
        node_color=node_colors, node_size=node_sizes,
        font_color=PALETTE["text"], font_size=7.5, font_weight="bold",
        edge_color=PALETTE["muted"], width=2, alpha=0.95,
    )

    edge_labels = {
        ("Ryu\nController", "S1\n(OVS)"): "OF1.3",
        ("Ryu\nController", "S2\n(OVS)"): "OF1.3",
        ("S1\n(OVS)", "S2\n(OVS)"):       "100Mbps",
    }
    nx.draw_networkx_edge_labels(G, pos=pos, edge_labels=edge_labels,
                                  font_color=PALETTE["accent"], font_size=7, ax=ax_topo)

    ax_topo.set_title("Detailed Network Topology", color=PALETTE["text"],
                       fontsize=13, fontweight="bold", pad=15)

    # -----------------------------------------------------------------------
    # Right panel: Host + QoS table
    # -----------------------------------------------------------------------
    bw  = cfg.get("topology.link_bandwidth_mbps", 10)
    dly = cfg.get("topology.link_delay_ms", 5)

    ax_table.set_xlim(0, 10)
    ax_table.set_ylim(0, 10)

    ax_table.text(5, 9.5, "Host Configuration & QoS Policy",
                  ha="center", fontsize=11, fontweight="bold",
                  color=PALETTE["text"])

    rows = [
        ["Host", "IP",       "Traffic Class",  "Priority", "Queue", "Max BW"],
        ["H1",  "10.0.0.1", "VoIP",           "65535",    "Q0",    "512K"],
        ["H2",  "10.0.0.2", "Video Stream",   "50000",    "Q1",    "8M"],
        ["H3",  "10.0.0.3", "Web Browsing",   "30000",    "Q3",    "4M"],
        ["H4",  "10.0.0.4", "Gaming",         "45000",    "Q2",    "2M"],
        ["H5",  "10.0.0.5", "File Transfer",  "15000",    "Q5",    "4M"],
        ["H6",  "10.0.0.6", "Email",          "10000",    "Q6",    "512K"],
    ]

    row_colors = [
        PALETTE["switch"],
        PALETTE["host_voip"],   PALETTE["host_video"],
        PALETTE["host_web"],    PALETTE["host_gaming"],
        PALETTE["host_file"],   PALETTE["host_email"],
    ]

    for i, row in enumerate(rows):
        y_pos = 8.8 - i * 1.1
        bg_color = row_colors[i] if i < len(row_colors) else PALETTE["panel"]
        rect = FancyBboxPatch((0.2, y_pos - 0.4), 9.6, 0.9,
                               boxstyle="round,pad=0.05",
                               facecolor=bg_color, edgecolor="none",
                               alpha=0.3, zorder=1)
        ax_table.add_patch(rect)

        col_widths = [1.2, 1.8, 2.5, 1.5, 1.0, 1.2]
        x = 0.5
        for j, cell in enumerate(row):
            ax_table.text(x, y_pos + 0.05, cell,
                          fontsize=8.5 if i == 0 else 8,
                          fontweight="bold" if i == 0 else "normal",
                          color=PALETTE["text"], va="center")
            x += col_widths[j]

    # Network params
    ax_table.text(5, 1.5, f"Link Parameters",
                  ha="center", fontsize=10, fontweight="bold", color=PALETTE["accent"])
    params = [
        f"Host→Switch BW : {bw} Mbps",
        f"Switch→Switch  : 100 Mbps",
        f"Propagation Delay : {dly} ms",
        f"OpenFlow Version  : 1.3",
        f"Controller Port   : 6653",
    ]
    for k, p in enumerate(params):
        ax_table.text(0.5, 1.1 - k * 0.22, p, fontsize=8.5, color=PALETTE["muted"])

    plt.savefig(output_path, dpi=150, bbox_inches="tight",
                facecolor=PALETTE["bg"])
    plt.close()
    log.info("Detailed topology diagram → %s", output_path)
    print(f"✅ Detailed topology saved    → {output_path}")


# =============================================================================
# Diagram 3: OpenFlow Message Flow Sequence
# =============================================================================

def draw_openflow_sequence(output_path: str = "docs/topology_flow_diagram.png") -> None:
    """Draw the OpenFlow 1.3 handshake and flow setup sequence diagram."""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=(14, 9))
    fig.patch.set_facecolor(PALETTE["bg"])
    ax.set_facecolor(PALETTE["bg"])
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 10)
    ax.axis("off")

    ax.text(7, 9.6, "OpenFlow 1.3 Message Flow Sequence",
            ha="center", fontsize=14, fontweight="bold", color=PALETTE["text"])
    ax.text(7, 9.2, "Handshake → Stats Collection → ML Classification → QoS FlowMod",
            ha="center", fontsize=9, color=PALETTE["muted"])

    # Participants
    participants = [
        (1.5,  "Mininet\nHost",   PALETTE["host_voip"]),
        (4.5,  "OVS\nSwitch",     PALETTE["switch"]),
        (7.0,  "Ryu\nController", PALETTE["controller"]),
        (9.5,  "ML\nEngine",      "#7c3aed"),
        (12.5, "QoS\nEngine",     PALETTE["danger"]),
    ]

    # Draw lifelines
    for x, label, color in participants:
        box = FancyBboxPatch((x - 0.7, 8.4), 1.4, 0.65,
                              boxstyle="round,pad=0.05",
                              facecolor=color, edgecolor=PALETTE["accent"],
                              linewidth=1.5, zorder=3)
        ax.add_patch(box)
        ax.text(x, 8.72, label, ha="center", va="center",
                fontsize=8, fontweight="bold", color=PALETTE["text"], zorder=4)
        ax.plot([x, x], [0.3, 8.4], color=PALETTE["border"],
                lw=1, ls="--", zorder=1)

    # Message arrows
    messages = [
        # (x1, x2, y,    label,                          style)
        (1.5, 4.5, 7.9, "① Packet-In (first packet)",    "solid",  PALETTE["accent"]),
        (4.5, 7.0, 7.4, "② Packet-In (forwarded)",       "solid",  PALETTE["accent"]),
        (7.0, 4.5, 6.9, "③ Features-Request",            "solid",  PALETTE["warn"]),
        (4.5, 7.0, 6.4, "④ Stats-Reply (flow counters)", "solid",  PALETTE["warn"]),
        (7.0, 9.5, 5.9, "⑤ Classify(flow_features)",    "solid",  "#a78bfa"),
        (9.5, 7.0, 5.4, "⑥ Prediction + Confidence",    "solid",  "#a78bfa"),
        (7.0, 12.5, 4.9,"⑦ Get QoS Policy(class)",      "solid",  PALETTE["danger"]),
        (12.5, 7.0, 4.4,"⑧ Priority, Queue, BW",        "solid",  PALETTE["danger"]),
        (7.0, 4.5, 3.9, "⑨ Flow-Mod (install rule)",    "solid",  PALETTE["accent2"]),
        (7.0, 4.5, 3.4, "⑩ Meter-Mod (rate limit)",     "solid",  PALETTE["accent2"]),
        (4.5, 1.5, 2.9, "⑪ Traffic forwarded with QoS", "solid",  PALETTE["accent2"]),
    ]

    for x1, x2, y, label, style, color in messages:
        direction = 1 if x2 > x1 else -1
        ax.annotate(
            "", xy=(x2 - 0.15 * direction, y),
            xytext=(x1 + 0.15 * direction, y),
            arrowprops=dict(arrowstyle="->", color=color, lw=1.8,
                            connectionstyle="arc3,rad=0"),
            zorder=4,
        )
        # Label above or below depending on direction
        mx = (x1 + x2) / 2
        ax.text(mx, y + 0.15, label, ha="center", va="bottom",
                fontsize=7.5, color=color, zorder=5,
                bbox=dict(boxstyle="round,pad=0.15", facecolor=PALETTE["bg"],
                          edgecolor="none", alpha=0.8))

    # Phase annotations on left
    phase_labels = [
        (8.2, 7.65, "HANDSHAKE",      PALETTE["accent"]),
        (8.2, 6.65, "STATS POLL",     PALETTE["warn"]),
        (8.2, 5.65, "CLASSIFICATION", "#a78bfa"),
        (8.2, 4.65, "QoS POLICY",     PALETTE["danger"]),
        (8.2, 3.65, "FLOW MOD",       PALETTE["accent2"]),
    ]
    for x, y, label, color in phase_labels:
        ax.text(x, y, f"── {label} ──", ha="center", va="center",
                fontsize=7, color=color, fontstyle="italic")

    plt.tight_layout(pad=0.5)
    plt.savefig(output_path, dpi=150, bbox_inches="tight",
                facecolor=PALETTE["bg"])
    plt.close()
    log.info("OpenFlow sequence diagram → %s", output_path)
    print(f"✅ OpenFlow flow diagram saved → {output_path}")


# =============================================================================
# Entry Point
# =============================================================================

if __name__ == "__main__":
    print("Generating topology diagrams...")
    draw_network_topology("docs/network_topology.png")
    draw_detailed_topology("docs/topology_detailed.png")
    draw_openflow_sequence("docs/topology_flow_diagram.png")
    print("\n✅ All topology diagrams generated in docs/")
