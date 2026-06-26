"""
docs/architecture_diagram.py
=============================
Generates a high-quality system architecture diagram for the
Intelligent Traffic Classification & QoS Management in SDN project.

Uses NetworkX for the graph model and Matplotlib for rendering.

Outputs:
  docs/architecture_diagram.png  — Main system architecture
  docs/network_topology.png      — Mininet network topology

Run:
    python docs/architecture_diagram.py
"""

import sys
import os
from pathlib import Path

# Ensure project root is in path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib
matplotlib.use("Agg")  # Non-interactive backend for server-side rendering
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
import networkx as nx
import numpy as np

from utils.logger import get_logger

log = get_logger(__name__, "logs/docs.log")

# ---------------------------------------------------------------------------
# Color Palette
# ---------------------------------------------------------------------------
COLORS = {
    "mininet":     "#1a1a2e",
    "ovs":         "#16213e",
    "ryu":         "#0f3460",
    "ml":          "#533483",
    "qos":         "#e94560",
    "dashboard":   "#ff6b6b",
    "background":  "#0d1117",
    "text":        "#ffffff",
    "accent":      "#58a6ff",
    "arrow":       "#8b949e",
    "node_host":   "#238636",
    "node_switch": "#1f6feb",
    "node_ctrl":   "#d29922",
    "edge":        "#30363d",
}


# =============================================================================
# Architecture Diagram
# =============================================================================

def draw_architecture_diagram(output_path: str = "docs/architecture_diagram.png") -> None:
    """Draw the full system architecture as a layered diagram.
    
    Layers (top → bottom):
      1. Traffic Sources   — Mininet Hosts
      2. Data Plane        — OpenFlow Switches (OVS)
      3. Control Plane     — Ryu SDN Controller
      4. ML Engine         — Traffic Classification
      5. QoS Engine        — Policy + Flow Rules
      6. Dashboard         — Flask Monitoring UI
    """
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=(16, 12))
    fig.patch.set_facecolor(COLORS["background"])
    ax.set_facecolor(COLORS["background"])
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 12)
    ax.axis("off")

    # -----------------------------------------------------------------------
    # Helper: Draw a labeled box
    # -----------------------------------------------------------------------
    def draw_box(x: float, y: float, w: float, h: float,
                 label: str, sublabel: str = "", color: str = "#1f2937",
                 text_color: str = "white", fontsize: int = 10) -> None:
        box = FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.1",
            linewidth=1.5,
            edgecolor=COLORS["accent"],
            facecolor=color,
            alpha=0.85,
            zorder=3,
        )
        ax.add_patch(box)
        ax.text(
            x + w / 2, y + h / 2 + (0.15 if sublabel else 0),
            label,
            ha="center", va="center",
            color=text_color, fontsize=fontsize,
            fontweight="bold", zorder=4,
        )
        if sublabel:
            ax.text(
                x + w / 2, y + h / 2 - 0.25,
                sublabel,
                ha="center", va="center",
                color="#adbac7", fontsize=8, zorder=4,
            )

    # -----------------------------------------------------------------------
    # Helper: Draw a layer banner
    # -----------------------------------------------------------------------
    def draw_banner(y: float, label: str, color: str) -> None:
        banner = FancyBboxPatch(
            (0.3, y), 15.4, 1.6,
            boxstyle="round,pad=0.05",
            linewidth=1,
            edgecolor=color,
            facecolor=color,
            alpha=0.12,
            zorder=1,
        )
        ax.add_patch(banner)
        ax.text(
            0.65, y + 0.8, label,
            ha="left", va="center",
            color=color, fontsize=9, fontstyle="italic", alpha=0.9, zorder=2,
        )

    # -----------------------------------------------------------------------
    # Helper: Vertical arrow
    # -----------------------------------------------------------------------
    def vline(x: float, y1: float, y2: float) -> None:
        ax.annotate(
            "", xy=(x, y2), xytext=(x, y1),
            arrowprops=dict(arrowstyle="->", color=COLORS["accent"],
                            lw=1.5, connectionstyle="arc3,rad=0"),
            zorder=2,
        )

    # -----------------------------------------------------------------------
    # Title
    # -----------------------------------------------------------------------
    ax.text(
        8, 11.6,
        "Intelligent Traffic Classification & QoS Management in SDN",
        ha="center", va="center",
        color=COLORS["text"], fontsize=13, fontweight="bold",
    )
    ax.text(
        8, 11.2,
        "System Architecture Diagram",
        ha="center", va="center",
        color=COLORS["accent"], fontsize=10,
    )

    # -----------------------------------------------------------------------
    # Layer 1 — Traffic Sources (y=9.0..10.6)
    # -----------------------------------------------------------------------
    draw_banner(9.0, "① Traffic Sources — Mininet Hosts", "#58a6ff")
    hosts = [
        ("H1\nVoIP", 0.6), ("H2\nVideo", 2.4), ("H3\nWeb", 4.2),
        ("H4\nGaming", 6.0), ("H5\nFile", 7.8), ("H6\nEmail", 9.6),
    ]
    for label, x in hosts:
        draw_box(x, 9.2, 1.4, 1.1, label, color="#0d4c1e", fontsize=9)

    # -----------------------------------------------------------------------
    # Layer 2 — Data Plane (y=7.0..8.6)
    # -----------------------------------------------------------------------
    draw_banner(7.0, "② Data Plane — OpenFlow Switches (OVS)", "#1f6feb")
    draw_box(1.5, 7.2, 3.5, 1.2, "OVS Switch 1", "OpenFlow 1.3", color=COLORS["ovs"])
    draw_box(7.0, 7.2, 3.5, 1.2, "OVS Switch 2", "OpenFlow 1.3", color=COLORS["ovs"])
    draw_box(11.5, 7.2, 3.0, 1.2, "Flow Tables\n& Meters", "", color="#161b22")

    # -----------------------------------------------------------------------
    # Layer 3 — Control Plane (y=5.0..6.6)
    # -----------------------------------------------------------------------
    draw_banner(5.0, "③ Control Plane — Ryu SDN Controller", "#d29922")
    draw_box(0.6, 5.2, 3.5, 1.2, "Ryu App Core", "Event Handler", color=COLORS["ryu"])
    draw_box(4.8, 5.2, 3.5, 1.2, "REST API", "Port 8080", color=COLORS["ryu"])
    draw_box(9.0, 5.2, 2.5, 1.2, "Stats\nPoller", "", color=COLORS["ryu"])
    draw_box(12.0, 5.2, 3.2, 1.2, "Flow Mod\nManager", "", color=COLORS["ryu"])

    # -----------------------------------------------------------------------
    # Layer 4 — ML Engine (y=3.0..4.6)
    # -----------------------------------------------------------------------
    draw_banner(3.0, "④ ML Engine — Traffic Classification", "#bc8cff")
    draw_box(0.6, 3.2, 2.8, 1.2, "Feature\nExtractor", "", color="#21262d")
    draw_box(4.0, 3.2, 2.8, 1.2, "Random Forest\nClassifier", "Scikit-Learn", color="#21262d")
    draw_box(7.5, 3.2, 2.8, 1.2, "Prediction\nEngine", "Confidence %", color="#21262d")
    draw_box(11.0, 3.2, 4.0, 1.2, "Model Store\n(joblib)", ".pkl artifacts", color="#21262d")

    # -----------------------------------------------------------------------
    # Layer 5 — QoS Engine (y=1.0..2.6)
    # -----------------------------------------------------------------------
    draw_banner(1.0, "⑤ QoS Policy Engine", "#e94560")
    draw_box(0.6, 1.2, 3.0, 1.2, "Policy Lookup", "YAML rules", color="#2d1b1b")
    draw_box(4.2, 1.2, 3.0, 1.2, "Priority &\nQueue Assign", "", color="#2d1b1b")
    draw_box(7.8, 1.2, 3.0, 1.2, "Bandwidth\nAllocator", "Rate limits", color="#2d1b1b")
    draw_box(11.4, 1.2, 3.8, 1.2, "OpenFlow Rule\nInstallation", "FlowMod + Meter", color="#2d1b1b")

    # -----------------------------------------------------------------------
    # Vertical flow arrows between layers
    # -----------------------------------------------------------------------
    for x in [3.3, 8.8]:
        vline(x, 9.2, 8.45)   # Hosts → Switches
    for x in [3.3, 8.8]:
        vline(x, 7.2, 6.45)   # Switches → Controller
    for x in [3.3, 8.8]:
        vline(x, 5.2, 4.45)   # Controller → ML
    for x in [3.3, 8.8]:
        vline(x, 3.2, 2.45)   # ML → QoS

    # -----------------------------------------------------------------------
    # Legend
    # -----------------------------------------------------------------------
    legend_elements = [
        mpatches.Patch(color="#0d4c1e", label="Mininet Hosts"),
        mpatches.Patch(color=COLORS["ovs"], label="OVS Switches"),
        mpatches.Patch(color=COLORS["ryu"], label="Ryu Controller"),
        mpatches.Patch(color="#21262d", label="ML Engine"),
        mpatches.Patch(color="#2d1b1b", label="QoS Engine"),
    ]
    legend = ax.legend(
        handles=legend_elements,
        loc="lower right",
        facecolor="#161b22",
        edgecolor=COLORS["accent"],
        labelcolor=COLORS["text"],
        fontsize=8,
    )

    plt.tight_layout(pad=0.5)
    plt.savefig(output_path, dpi=150, bbox_inches="tight",
                facecolor=COLORS["background"])
    plt.close()
    log.info("Architecture diagram saved → %s", output_path)
    print(f"✅ Architecture diagram saved → {output_path}")


# =============================================================================
# Network Topology Diagram
# =============================================================================

def draw_topology_diagram(output_path: str = "docs/network_topology.png") -> None:
    """Draw the Mininet 6-host, 2-switch, 1-controller topology.
    
    Layout:
      - Controller at top center
      - Switch 1 (S1) middle-left, Switch 2 (S2) middle-right
      - Hosts H1-H3 below S1, Hosts H4-H6 below S2
      - S1 ↔ S2 inter-switch link
    """
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    G = nx.Graph()

    # Nodes
    controller = "Ryu\nController"
    switches   = ["S1\n(OVS)", "S2\n(OVS)"]
    hosts      = ["H1\n(VoIP)", "H2\n(Video)", "H3\n(Web)",
                  "H4\n(Game)", "H5\n(File)", "H6\n(Email)"]

    all_nodes = [controller] + switches + hosts
    for n in all_nodes:
        G.add_node(n)

    # Edges
    G.add_edge(controller, "S1\n(OVS)", label="OF1.3")
    G.add_edge(controller, "S2\n(OVS)", label="OF1.3")
    G.add_edge("S1\n(OVS)", "S2\n(OVS)", label="10 Mbps")
    for h in ["H1\n(VoIP)", "H2\n(Video)", "H3\n(Web)"]:
        G.add_edge("S1\n(OVS)", h)
    for h in ["H4\n(Game)", "H5\n(File)", "H6\n(Email)"]:
        G.add_edge("S2\n(OVS)", h)

    # Manual positions for clarity
    pos = {
        "Ryu\nController": (0, 3),
        "S1\n(OVS)":       (-2, 1.5),
        "S2\n(OVS)":       (2, 1.5),
        "H1\n(VoIP)":      (-3.5, 0),
        "H2\n(Video)":     (-2.0, 0),
        "H3\n(Web)":       (-0.5, 0),
        "H4\n(Game)":      (0.5, 0),
        "H5\n(File)":      (2.0, 0),
        "H6\n(Email)":     (3.5, 0),
    }

    node_colors = {
        "Ryu\nController": COLORS["node_ctrl"],
        "S1\n(OVS)":       COLORS["node_switch"],
        "S2\n(OVS)":       COLORS["node_switch"],
        "H1\n(VoIP)":      COLORS["node_host"],
        "H2\n(Video)":     COLORS["node_host"],
        "H3\n(Web)":       COLORS["node_host"],
        "H4\n(Game)":      COLORS["node_host"],
        "H5\n(File)":      COLORS["node_host"],
        "H6\n(Email)":     COLORS["node_host"],
    }

    node_sizes = {
        "Ryu\nController": 3000,
        "S1\n(OVS)":       2500,
        "S2\n(OVS)":       2500,
    }
    sizes = [node_sizes.get(n, 1800) for n in G.nodes()]
    colors = [node_colors.get(n, "#444") for n in G.nodes()]

    fig, ax = plt.subplots(figsize=(14, 8))
    fig.patch.set_facecolor(COLORS["background"])
    ax.set_facecolor(COLORS["background"])

    nx.draw_networkx(
        G,
        pos=pos,
        ax=ax,
        node_color=colors,
        node_size=sizes,
        font_color=COLORS["text"],
        font_size=8,
        font_weight="bold",
        edge_color=COLORS["accent"],
        width=2,
        alpha=0.9,
    )

    # Edge labels
    edge_labels = {
        ("Ryu\nController", "S1\n(OVS)"): "OF 1.3\n6653",
        ("Ryu\nController", "S2\n(OVS)"): "OF 1.3\n6653",
        ("S1\n(OVS)", "S2\n(OVS)"): "10 Mbps",
    }
    nx.draw_networkx_edge_labels(
        G, pos=pos, edge_labels=edge_labels,
        font_color=COLORS["accent"], font_size=7, ax=ax,
    )

    ax.set_title(
        "Mininet Network Topology — 6 Hosts | 2 OVS Switches | Ryu Controller",
        color=COLORS["text"], fontsize=12, fontweight="bold", pad=20,
    )
    ax.axis("off")

    # Legend
    legend_elements = [
        mpatches.Patch(color=COLORS["node_ctrl"],   label="SDN Controller (Ryu)"),
        mpatches.Patch(color=COLORS["node_switch"], label="OpenFlow Switch (OVS)"),
        mpatches.Patch(color=COLORS["node_host"],   label="Mininet Host"),
    ]
    ax.legend(handles=legend_elements, loc="upper right",
              facecolor="#161b22", edgecolor=COLORS["accent"],
              labelcolor=COLORS["text"], fontsize=9)

    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches="tight",
                facecolor=COLORS["background"])
    plt.close()
    log.info("Topology diagram saved → %s", output_path)
    print(f"✅ Network topology diagram saved → {output_path}")


# =============================================================================
# Entry Point
# =============================================================================

if __name__ == "__main__":
    print("Generating architecture and topology diagrams...")
    draw_architecture_diagram("docs/architecture_diagram.png")
    draw_topology_diagram("docs/network_topology.png")
    print("\nAll diagrams generated successfully.")
