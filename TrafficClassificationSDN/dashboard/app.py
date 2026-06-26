"""
dashboard/app.py
================
Real-Time SDN Traffic Classification Dashboard.

Data source: monitor.live_store (shared in-process buffer)
             Written by Ryu controller via StatsCollector
             NEVER reads training CSV at runtime

Pages:
    /              Home        — KPIs + controller status + live class chart
    /live          Live Flows  — auto-refresh table (2s) with all flow details
    /predictions   Predictions — ML prediction log with confidence scores
    /qos           QoS         — priority table + active policy assignments
    /graphs        Graphs      — static ML + live runtime PNG charts

REST API:
    GET /api/flows       latest flows (JSON)
    GET /api/predictions prediction history (JSON)
    GET /api/summary     dashboard KPIs (JSON)
    GET /api/status      controller / switch / model health (JSON)
    GET /api/live-stats  time-series data for Chart.js (JSON)
    GET /api/live-graphs regenerate live graphs on demand (JSON)

Run:
    python dashboard/app.py
    Open: http://127.0.0.1:5000
"""

from __future__ import annotations

import sys
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from flask import Flask, jsonify, render_template_string, send_from_directory, abort
from utils.logger import get_logger
from utils.helpers import ConfigLoader, get_timestamp
from monitor.live_store import live_store

log = get_logger("sdn.dashboard", "logs/dashboard.log")
cfg = ConfigLoader()

app = Flask(__name__)

GRAPHS_DIR = PROJECT_ROOT / "graphs"

QOS_PRIORITY = {
    "voip": 65535, "video_streaming": 50000, "gaming": 45000,
    "web_browsing": 30000, "cloud_storage": 20000,
    "file_transfer": 15000, "email": 10000,
    "background": 5000, "unknown": 100,
}

QOS_COLOR = {
    "voip": "danger", "video_streaming": "warning", "gaming": "info",
    "web_browsing": "success", "cloud_storage": "primary",
    "file_transfer": "secondary", "email": "secondary",
    "background": "dark", "unknown": "light",
}

CLASS_HEX = {
    "voip": "#f85149", "video_streaming": "#ff7b72", "gaming": "#d2a8ff",
    "web_browsing": "#3fb950", "cloud_storage": "#79c0ff",
    "file_transfer": "#ffa657", "email": "#e3b341",
    "background": "#8b949e", "unknown": "#6e7681",
}


# =============================================================================
# Background live-graph updater (runs every 30s)
# =============================================================================

def _live_graph_updater() -> None:
    """Background thread: regenerate live PNGs every 30 seconds."""
    while True:
        time.sleep(30)
        try:
            from graphs.live_graphs import update_live_graphs
            update_live_graphs()
        except Exception as exc:
            log.error("Live graph update failed: %s", exc)


_updater_thread = threading.Thread(target=_live_graph_updater, daemon=True)
_updater_thread.start()


# =============================================================================
# Base HTML Template
# =============================================================================

_CHART_JS = "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"

_BASE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>{{ title }} — SDN Dashboard</title>
  <link rel="stylesheet"
    href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css"/>
  <script src="{{ chart_js }}"></script>
  <style>
    :root {
      --bg:#0d1117; --panel:#161b22; --border:#30363d;
      --text:#e6edf3; --muted:#8b949e; --accent:#58a6ff;
      --green:#3fb950; --red:#f85149; --yellow:#d29922;
    }
    body { background:var(--bg); color:var(--text); font-family:'Segoe UI',sans-serif; margin:0; }
    .navbar { background:#010409!important; border-bottom:1px solid var(--border); }
    .navbar-brand { font-weight:700; color:var(--accent)!important; letter-spacing:1px; }
    .nav-link { color:var(--muted)!important; transition:color .2s; }
    .nav-link:hover,.nav-link.active { color:var(--accent)!important; font-weight:600; }
    .card { background:var(--panel); border:1px solid var(--border); border-radius:10px; }
    .card-header { background:#21262d; border-bottom:1px solid var(--border); font-weight:600; font-size:.9rem; }
    .kpi-card { border-left:3px solid var(--accent); }
    .kpi-num  { font-size:2rem; font-weight:700; color:var(--accent); line-height:1.1; }
    .kpi-sub  { font-size:.75rem; color:var(--muted); margin-top:2px; }
    .status-online  { color:var(--green)!important; font-weight:700; }
    .status-offline { color:var(--red)!important; font-weight:700; }
    .status-dot { width:8px;height:8px;border-radius:50%;display:inline-block;margin-right:6px; }
    .dot-online  { background:var(--green); box-shadow:0 0 6px var(--green); }
    .dot-offline { background:var(--red); }
    .table { color:var(--text); }
    .table th { color:var(--muted); border-color:var(--border); font-size:.75rem; text-transform:uppercase; font-weight:600; }
    .table td { border-color:#21262d; font-size:.82rem; vertical-align:middle; }
    .table-hover tbody tr:hover { background:#21262d; }
    .badge { font-size:.7rem; }
    footer { border-top:1px solid var(--border); color:var(--muted); font-size:.78rem; }
    .chart-container { position:relative; height:220px; }
    .live-indicator { animation:pulse 2s infinite; }
    @keyframes pulse {
      0%,100% { opacity:1; } 50% { opacity:.4; }
    }
    {{ extra_css }}
  </style>
</head>
<body>
<nav class="navbar navbar-expand-lg px-3">
  <span class="navbar-brand">
    <span class="live-indicator" style="color:var(--green)">&#9679;</span>
    &nbsp;SDN Traffic Dashboard
  </span>
  <div class="collapse navbar-collapse">
    <ul class="navbar-nav ms-auto gap-1">
      <li class="nav-item"><a class="nav-link {% if page=='home' %}active{% endif %}" href="/">Home</a></li>
      <li class="nav-item"><a class="nav-link {% if page=='live' %}active{% endif %}" href="/live">Live Flows</a></li>
      <li class="nav-item"><a class="nav-link {% if page=='predictions' %}active{% endif %}" href="/predictions">Predictions</a></li>
      <li class="nav-item"><a class="nav-link {% if page=='qos' %}active{% endif %}" href="/qos">QoS</a></li>
      <li class="nav-item"><a class="nav-link {% if page=='graphs' %}active{% endif %}" href="/graphs">Graphs</a></li>
    </ul>
  </div>
</nav>
<div class="container-fluid py-4 px-4">{{ content }}</div>
<footer class="text-center py-3 mt-3">
  Intelligent Traffic Classification &amp; QoS in SDN &mdash; B.Tech Final Year Project
  &nbsp;|&nbsp;<span id="clock"></span>
</footer>
<script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/js/bootstrap.bundle.min.js"></script>
<script>
  function tick(){ document.getElementById('clock').textContent = new Date().toLocaleTimeString(); }
  setInterval(tick,1000); tick();
</script>
{{ extra_js }}
</body>
</html>"""


def _render(page, title, content, extra_css="", extra_js=""):
    from jinja2 import Template
    return Template(_BASE).render(
        page=page, title=title, content=content,
        chart_js=_CHART_JS,
        extra_css=extra_css, extra_js=extra_js,
    )


def _available_graphs() -> List[str]:
    if not GRAPHS_DIR.exists():
        return []
    return sorted(p.name for p in GRAPHS_DIR.glob("*.png"))


# =============================================================================
# Pages
# =============================================================================

@app.route("/")
def home():
    summary = live_store.get_summary()
    status  = live_store.get_status()
    ctrl    = summary.get("controller", "offline")
    ctrl_cls = "status-online" if ctrl == "online" else "status-offline"
    dot_cls  = "dot-online" if ctrl == "online" else "dot-offline"
    model    = summary.get("model", "unknown")
    switches = summary.get("switches", 0)

    # Class distribution mini-bars
    class_counts = summary.get("class_counts", {})
    total_flows  = max(sum(class_counts.values()), 1)
    bars = ""
    for cls, cnt in sorted(class_counts.items(), key=lambda x: -x[1]):
        pct   = round(cnt / total_flows * 100)
        color = QOS_COLOR.get(cls, "secondary")
        bars += f"""
        <div class="d-flex align-items-center mb-2">
          <div style="width:120px;font-size:.82rem;color:var(--text)">{cls}</div>
          <div class="progress flex-grow-1 me-2" style="height:12px;background:#21262d">
            <div class="progress-bar bg-{color}" style="width:{pct}%"></div>
          </div>
          <div style="width:40px;text-align:right;font-size:.82rem;color:var(--muted)">{cnt}</div>
        </div>"""

    if not bars:
        bars = '<p class="text-muted small">Waiting for live data from Ryu controller...</p>'

    # Status indicator for each subsystem
    def _status_row(label, value, is_ok):
        color = "status-online" if is_ok else "status-offline"
        return f'<tr><td class="text-muted">{label}</td><td class="{color}">{value}</td></tr>'

    status_rows = (
        _status_row("Controller", ctrl.upper(), ctrl == "online") +
        _status_row("Switches",   f"{switches} connected", switches > 0) +
        _status_row("ML Model",   model.upper(), model == "loaded") +
        _status_row("Dashboard",  "RUNNING", True) +
        f'<tr><td class="text-muted">Total Flows</td><td>{summary.get("flows_total", 0):,}</td></tr>' +
        f'<tr><td class="text-muted">Uptime</td><td>{_fmt_uptime(summary.get("uptime_sec", 0))}</td></tr>' +
        f'<tr><td class="text-muted">Last Flow</td><td class="small">{summary.get("last_seen", "—")}</td></tr>'
    )

    content = f"""
    <div class="d-flex justify-content-between align-items-center mb-4">
      <h4 class="mb-0">System Overview</h4>
      <span class="small text-muted">
        <span class="status-dot {dot_cls}"></span>
        Controller: <span class="{ctrl_cls}">{ctrl.upper()}</span>
        &nbsp;|&nbsp; {switches} switch(es) connected
      </span>
    </div>
    <div class="row g-3 mb-4">
      <div class="col-6 col-md-3">
        <div class="card kpi-card p-3">
          <div class="kpi-sub">Total Flows (session)</div>
          <div class="kpi-num" id="kpi-total">{summary.get('flows_total', 0):,}</div>
        </div>
      </div>
      <div class="col-6 col-md-3">
        <div class="card kpi-card p-3">
          <div class="kpi-sub">Traffic Classes</div>
          <div class="kpi-num" id="kpi-classes">{summary.get('unique_classes', 0)}</div>
        </div>
      </div>
      <div class="col-6 col-md-3">
        <div class="card kpi-card p-3">
          <div class="kpi-sub">Avg Bandwidth</div>
          <div class="kpi-num" style="font-size:1.4rem" id="kpi-bps">{summary.get('avg_bps', '0 B/s')}</div>
        </div>
      </div>
      <div class="col-6 col-md-3">
        <div class="card kpi-card p-3">
          <div class="kpi-sub">Top Class</div>
          <div class="kpi-num" style="font-size:1.4rem;color:var(--green)" id="kpi-top">{summary.get('top_class', '—')}</div>
        </div>
      </div>
    </div>

    <div class="row g-3">
      <div class="col-md-4">
        <div class="card h-100">
          <div class="card-header">Live Traffic Distribution</div>
          <div class="card-body">{bars}</div>
        </div>
      </div>
      <div class="col-md-4">
        <div class="card h-100">
          <div class="card-header">Real-Time Bandwidth</div>
          <div class="card-body p-2">
            <div class="chart-container">
              <canvas id="bwChart"></canvas>
            </div>
          </div>
        </div>
      </div>
      <div class="col-md-4">
        <div class="card h-100">
          <div class="card-header">System Status</div>
          <div class="card-body p-0">
            <table class="table table-borderless mb-0" style="font-size:.85rem">
              {status_rows}
            </table>
          </div>
        </div>
      </div>
    </div>"""

    extra_js = """<script>
    // Live bandwidth sparkline
    const bwCtx = document.getElementById('bwChart').getContext('2d');
    const bwChart = new Chart(bwCtx, {
      type: 'line',
      data: { labels: [], datasets: [{
        label: 'KB/s', data: [],
        borderColor: '#58a6ff', backgroundColor: 'rgba(88,166,255,0.15)',
        borderWidth: 1.5, tension: 0.4, fill: true, pointRadius: 0
      }]},
      options: {
        responsive: true, maintainAspectRatio: false,
        animation: false,
        plugins: { legend: { display: false } },
        scales: {
          x: { ticks: { color: '#8b949e', font:{size:9} }, grid: { color:'#21262d' } },
          y: { ticks: { color: '#8b949e', font:{size:9} }, grid: { color:'#21262d' } }
        }
      }
    });

    function refreshHome() {
      fetch('/api/live-stats')
        .then(r => r.json())
        .then(d => {
          // Update bandwidth chart
          bwChart.data.labels = d.labels;
          bwChart.data.datasets[0].data = d.bandwidth.map(v => (v/1024).toFixed(1));
          bwChart.update();
        });
      fetch('/api/summary')
        .then(r => r.json())
        .then(d => {
          document.getElementById('kpi-total').textContent   = (d.flows_total||0).toLocaleString();
          document.getElementById('kpi-classes').textContent = d.unique_classes||0;
          document.getElementById('kpi-bps').textContent     = d.avg_bps||'0 B/s';
          document.getElementById('kpi-top').textContent     = d.top_class||'—';
        });
    }
    refreshHome();
    setInterval(refreshHome, 2000);
    </script>"""

    return _render("home", "Home", content, extra_js=extra_js)


@app.route("/live")
def live():
    content = """
    <div class="d-flex justify-content-between align-items-center mb-3">
      <h4 class="mb-0">Live Network Flows</h4>
      <div>
        <span class="badge bg-success live-indicator">LIVE</span>
        <span class="text-muted small ms-2" id="flow-ts">Updating every 2s</span>
      </div>
    </div>
    <div class="row g-3 mb-3">
      <div class="col-md-8">
        <div class="card">
          <div class="card-header d-flex justify-content-between">
            <span>Recent Flows (last 50)</span>
            <span class="text-muted small" id="flow-count">—</span>
          </div>
          <div class="card-body p-0">
            <div class="table-responsive" style="max-height:480px;overflow-y:auto">
              <table class="table table-hover mb-0">
                <thead style="position:sticky;top:0;background:#21262d">
                  <tr>
                    <th>Time</th><th>Switch</th><th>Src IP</th><th>Dst IP</th>
                    <th>Proto</th><th>Pkt/s</th><th>KB/s</th><th>Avg Pkt</th>
                    <th>Class</th><th>Conf</th><th>Priority</th>
                  </tr>
                </thead>
                <tbody id="flow-body">
                  <tr><td colspan="11" class="text-center text-muted py-4">
                    Waiting for live data from Ryu controller...
                  </td></tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
      <div class="col-md-4">
        <div class="card mb-3">
          <div class="card-header">Flow Rate</div>
          <div class="card-body p-2">
            <div class="chart-container" style="height:160px">
              <canvas id="flowRateChart"></canvas>
            </div>
          </div>
        </div>
        <div class="card">
          <div class="card-header">Controller Status</div>
          <div class="card-body small" id="ctrl-status-live">
            <p class="text-muted">Loading...</p>
          </div>
        </div>
      </div>
    </div>"""

    extra_js = """<script>
    const QOS = {voip:65535,video_streaming:50000,gaming:45000,web_browsing:30000,
                  cloud_storage:20000,file_transfer:15000,email:10000,background:5000,unknown:100};
    const CC  = {voip:'danger',video_streaming:'warning',gaming:'info',
                 web_browsing:'success',cloud_storage:'primary',
                 file_transfer:'secondary',email:'secondary',background:'dark',unknown:'light'};

    const frCtx = document.getElementById('flowRateChart').getContext('2d');
    const frChart = new Chart(frCtx, {
      type: 'bar',
      data: { labels: [], datasets: [{
        label: 'Flows', data: [],
        backgroundColor: 'rgba(63,185,80,0.6)', borderColor: '#3fb950', borderWidth: 1
      }]},
      options: {
        responsive:true, maintainAspectRatio:false, animation:false,
        plugins:{legend:{display:false}},
        scales:{
          x:{ticks:{color:'#8b949e',font:{size:8}},grid:{color:'#21262d'}},
          y:{ticks:{color:'#8b949e',font:{size:8}},grid:{color:'#21262d'}}
        }
      }
    });

    let prevCount = 0;
    function refreshLive() {
      fetch('/api/flows')
        .then(r => r.json())
        .then(d => {
          const flows = d.flows || [];
          document.getElementById('flow-count').textContent = flows.length + ' flows';
          document.getElementById('flow-ts').textContent = 'Updated: ' + new Date().toLocaleTimeString();
          const tbody = document.getElementById('flow-body');
          if (!flows.length) {
            tbody.innerHTML = '<tr><td colspan="11" class="text-center text-muted py-4">No live flows yet. Start Ryu + Mininet.</td></tr>';
            return;
          }
          tbody.innerHTML = [...flows].reverse().map(f => {
            const cls   = f.predicted_class||'unknown';
            const color = CC[cls]||'secondary';
            const conf  = f.confidence ? (parseFloat(f.confidence)*100).toFixed(0)+'%' : '—';
            const pps   = parseFloat(f.packets_per_sec||0).toFixed(1);
            const kbps  = (parseFloat(f.bytes_per_sec||0)/1024).toFixed(1);
            const pkt   = f.avg_packet_size_bytes ? parseFloat(f.avg_packet_size_bytes).toFixed(0)+'B' : '—';
            const ts    = (f.timestamp||'').slice(11,19);
            const sw    = (f.switch_id||'?').slice(-4);
            const pri   = (QOS[cls]||100).toLocaleString();
            const proto = {6:'TCP',17:'UDP',1:'ICMP'}[parseInt(f.protocol)||0]||f.protocol||'?';
            return `<tr>
              <td class="text-muted">${ts}</td><td>${sw}</td>
              <td>${f.src_ip||'—'}</td><td>${f.dst_ip||'—'}</td>
              <td><span class="badge bg-secondary">${proto}</span></td>
              <td>${pps}</td><td>${kbps}</td><td>${pkt}</td>
              <td><span class="badge bg-${color}">${cls}</span></td>
              <td><small>${conf}</small></td>
              <td><small class="text-muted">${pri}</small></td>
            </tr>`;
          }).join('');

          // Flow rate chart
          frChart.data.labels = flows.map((_,i)=>i+1);
          frChart.data.datasets[0].data = flows.map(f=>parseFloat(f.bytes_per_sec||0)/1024);
          frChart.update();
        });

      fetch('/api/status')
        .then(r => r.json())
        .then(s => {
          const online  = s.controller === 'online';
          const sdot    = online ? '<span class="status-dot dot-online"></span>' : '<span class="status-dot dot-offline"></span>';
          const stext   = online ? '<span class="status-online">ONLINE</span>' : '<span class="status-offline">OFFLINE</span>';
          document.getElementById('ctrl-status-live').innerHTML = `
            <div class="mb-1">${sdot} Controller: ${stext}</div>
            <div class="text-muted">Switches: <strong>${s.switches||0}</strong></div>
            <div class="text-muted">Model: <strong>${s.model||'unknown'}</strong></div>
            <div class="text-muted">Buffer: <strong>${s.live_buffer_size||0}</strong> flows</div>
            <div class="text-muted">Uptime: <strong>${s.uptime_sec||0}s</strong></div>`;
        });
    }
    refreshLive();
    setInterval(refreshLive, 2000);
    </script>"""

    return _render("live", "Live Flows", content, extra_js=extra_js)


@app.route("/predictions")
def predictions():
    content = """
    <h4 class="mb-4">ML Prediction Log</h4>
    <div class="row g-3">
      <div class="col-md-8">
        <div class="card">
          <div class="card-header d-flex justify-content-between">
            Random Forest Predictions (live)
            <span class="badge bg-success live-indicator">AUTO-REFRESH 2s</span>
          </div>
          <div class="card-body p-0">
            <div class="table-responsive" style="max-height:500px;overflow-y:auto">
              <table class="table table-hover mb-0">
                <thead style="position:sticky;top:0;background:#21262d">
                  <tr>
                    <th>Time</th><th>Flow</th><th>Protocol</th>
                    <th>Pkt/s</th><th>KB/s</th>
                    <th>Predicted Class</th><th>Confidence</th><th>OF Priority</th>
                  </tr>
                </thead>
                <tbody id="pred-body">
                  <tr><td colspan="8" class="text-center text-muted py-4">Waiting for predictions...</td></tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
      <div class="col-md-4">
        <div class="card">
          <div class="card-header">Confidence Distribution</div>
          <div class="card-body p-2">
            <div class="chart-container" style="height:200px">
              <canvas id="confChart"></canvas>
            </div>
          </div>
        </div>
      </div>
    </div>"""

    extra_js = """<script>
    const QOS2 = {voip:65535,video_streaming:50000,gaming:45000,web_browsing:30000,
                   cloud_storage:20000,file_transfer:15000,email:10000,background:5000,unknown:100};
    const CC2  = {voip:'danger',video_streaming:'warning',gaming:'info',
                  web_browsing:'success',cloud_storage:'primary',
                  file_transfer:'secondary',email:'secondary',background:'dark',unknown:'light'};

    const confCtx = document.getElementById('confChart').getContext('2d');
    const confChart = new Chart(confCtx, {
      type: 'doughnut',
      data: { labels: [], datasets: [{ data: [], backgroundColor: [] }] },
      options: {
        responsive:true, maintainAspectRatio:false, animation:false,
        plugins: { legend: { labels: { color:'#e6edf3', font:{size:9} } } }
      }
    });

    const CLASS_HEX2 = {
      voip:'#f85149',video_streaming:'#ff7b72',gaming:'#d2a8ff',
      web_browsing:'#3fb950',cloud_storage:'#79c0ff',file_transfer:'#ffa657',
      email:'#e3b341',background:'#8b949e',unknown:'#6e7681'
    };

    function refreshPreds() {
      fetch('/api/predictions')
        .then(r => r.json())
        .then(d => {
          const flows = d.predictions || [];
          const tbody = document.getElementById('pred-body');
          if (!flows.length) {
            tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted py-4">No predictions yet. Start Ryu controller.</td></tr>';
            return;
          }
          tbody.innerHTML = [...flows].reverse().map(f => {
            const cls  = f.predicted_class||'unknown';
            const col  = CC2[cls]||'secondary';
            const conf = f.confidence ? (parseFloat(f.confidence)*100).toFixed(1)+'%' : '—';
            const pri  = (QOS2[cls]||100).toLocaleString();
            const ts   = (f.timestamp||'').slice(11,19);
            const route= `${f.src_ip||'?'} -> ${f.dst_ip||'?'}`;
            const pps  = parseFloat(f.packets_per_sec||0).toFixed(1);
            const kbps = (parseFloat(f.bytes_per_sec||0)/1024).toFixed(1);
            const proto= {6:'TCP',17:'UDP',1:'ICMP'}[parseInt(f.protocol)||0]||f.protocol||'?';
            return `<tr>
              <td class="text-muted">${ts}</td><td class="small">${route}</td>
              <td><span class="badge bg-secondary">${proto}</span></td>
              <td>${pps}</td><td>${kbps}</td>
              <td><span class="badge bg-${col}">${cls}</span></td>
              <td><strong>${conf}</strong></td>
              <td class="text-muted">${pri}</td>
            </tr>`;
          }).join('');

          // Confidence doughnut
          const counts = {};
          flows.forEach(f => { const c=f.predicted_class||'unknown'; counts[c]=(counts[c]||0)+1; });
          confChart.data.labels = Object.keys(counts);
          confChart.data.datasets[0].data = Object.values(counts);
          confChart.data.datasets[0].backgroundColor = Object.keys(counts).map(c=>CLASS_HEX2[c]||'#6e7681');
          confChart.update();
        });
    }
    refreshPreds();
    setInterval(refreshPreds, 2000);
    </script>"""

    return _render("predictions", "Predictions", content, extra_js=extra_js)


@app.route("/qos")
def qos():
    rows = ""
    for cls, pri in sorted(QOS_PRIORITY.items(), key=lambda x: -x[1]):
        color   = QOS_COLOR.get(cls, "secondary")
        bar_w   = int(pri / 65535 * 100)
        queue   = _queue_for(cls)
        bw_map  = {"voip": "512", "video_streaming": "8192", "gaming": "2048",
                   "web_browsing": "4096", "cloud_storage": "4096",
                   "file_transfer": "4096", "email": "512", "background": "256", "unknown": "256"}
        bw = bw_map.get(cls, "256")
        rows += f"""
        <tr>
          <td><span class="badge bg-{color}">{cls}</span></td>
          <td><strong>{pri:,}</strong></td>
          <td>
            <div class="progress" style="height:8px;background:#21262d">
              <div class="progress-bar bg-{color}" style="width:{bar_w}%"></div>
            </div>
          </td>
          <td class="text-muted">Q{queue}</td>
          <td class="text-muted">{bw} kbps</td>
        </tr>"""

    content = f"""
    <h4 class="mb-4">QoS Policy Status</h4>
    <div class="row g-3">
      <div class="col-md-6">
        <div class="card">
          <div class="card-header">OpenFlow Priority Assignments</div>
          <div class="card-body p-0">
            <table class="table table-hover mb-0">
              <thead><tr><th>Class</th><th>Priority</th><th>Priority Bar</th><th>Queue</th><th>Max BW</th></tr></thead>
              <tbody>{rows}</tbody>
            </table>
          </div>
        </div>
      </div>
      <div class="col-md-3">
        <div class="card mb-3">
          <div class="card-header">How QoS Works</div>
          <div class="card-body small">
            <ol class="ps-3 mb-0">
              <li>Ryu polls OVS for flow stats every 2s</li>
              <li>Random Forest classifies each flow</li>
              <li>QoS Engine maps class to priority</li>
              <li>FlowMod sent to OVS switch</li>
              <li>OVS processes higher-priority flows first</li>
            </ol>
          </div>
        </div>
        <div class="card">
          <div class="card-header">DSCP Marking</div>
          <div class="card-body p-0">
            <table class="table table-sm mb-0">
              <thead><tr><th>Class</th><th>DSCP</th><th>PHB</th></tr></thead>
              <tbody>
                <tr><td>VoIP</td><td>46</td><td>EF</td></tr>
                <tr><td>Video</td><td>34</td><td>AF41</td></tr>
                <tr><td>Gaming</td><td>26</td><td>AF31</td></tr>
                <tr><td>Web</td><td>18</td><td>AF21</td></tr>
                <tr><td>Others</td><td>0</td><td>BE</td></tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
      <div class="col-md-3">
        <div class="card">
          <div class="card-header">Live Queue Utilization</div>
          <div class="card-body p-2">
            <div class="chart-container" style="height:260px">
              <canvas id="queueChart"></canvas>
            </div>
          </div>
        </div>
      </div>
    </div>"""

    extra_js = """<script>
    const QOS3 = {voip:65535,video_streaming:50000,gaming:45000,web_browsing:30000,
                   cloud_storage:20000,file_transfer:15000,email:10000,background:5000,unknown:100};
    const QMAP3 = {voip:0,video_streaming:1,gaming:2,web_browsing:3,
                   cloud_storage:4,file_transfer:5,email:6,background:7,unknown:7};
    const QNAMES = ['Q0 VoIP','Q1 Video','Q2 Gaming','Q3 Web',
                    'Q4 Cloud','Q5 File','Q6 Email','Q7 BG/Unk'];
    const QCOLS  = ['#f85149','#ff7b72','#d2a8ff','#3fb950',
                    '#79c0ff','#ffa657','#e3b341','#8b949e'];

    const qCtx = document.getElementById('queueChart').getContext('2d');
    const qChart = new Chart(qCtx, {
      type: 'bar',
      data: { labels: QNAMES, datasets: [{
        data: [0,0,0,0,0,0,0,0],
        backgroundColor: QCOLS, borderRadius: 4
      }]},
      options: {
        indexAxis: 'y',
        responsive:true, maintainAspectRatio:false, animation:false,
        plugins:{legend:{display:false}},
        scales:{
          x:{ticks:{color:'#8b949e',font:{size:8}},grid:{color:'#21262d'}},
          y:{ticks:{color:'#e6edf3',font:{size:8}},grid:{display:false}}
        }
      }
    });

    function refreshQoS() {
      fetch('/api/flows')
        .then(r => r.json())
        .then(d => {
          const qc = [0,0,0,0,0,0,0,0];
          (d.flows||[]).forEach(f => {
            const q = QMAP3[f.predicted_class||'unknown']||7;
            qc[q]++;
          });
          qChart.data.datasets[0].data = qc;
          qChart.update();
        });
    }
    refreshQoS();
    setInterval(refreshQoS, 2000);
    </script>"""

    return _render("qos", "QoS", content, extra_js=extra_js)


def _queue_for(cls: str) -> int:
    m = {"voip": 0, "video_streaming": 1, "gaming": 2, "web_browsing": 3,
         "cloud_storage": 4, "file_transfer": 5, "email": 6,
         "background": 7, "unknown": 7}
    return m.get(cls, 7)


@app.route("/graphs")
def graphs():
    pngs = _available_graphs()

    # Separate live runtime graphs from static ML graphs
    live_pngs   = [p for p in pngs if "_live" in p]
    static_pngs = [p for p in pngs if "_live" not in p]

    def _card(png: str) -> str:
        label = png.replace("_", " ").replace(".png", "").title()
        return f"""
        <div class="col-md-6 col-lg-4">
          <div class="card">
            <div class="card-header small">{label}</div>
            <div class="card-body p-1">
              <img src="/graph-img/{png}" class="img-fluid rounded" alt="{label}"
                   onerror="this.parentElement.innerHTML='<p class=text-muted>Graph not yet generated</p>'"/>
            </div>
          </div>
        </div>"""

    live_cards   = "".join(_card(p) for p in live_pngs) or """
        <div class="col-12 text-muted small p-3">
          Live graphs will appear here once the Ryu controller sends data.<br>
          Run: <code>python run.py graphs</code> to generate with dummy data preview.
        </div>"""

    static_cards = "".join(_card(p) for p in static_pngs) or """
        <div class="col-12 text-muted small p-3">
          Static graphs not found. Run: <code>python run.py graphs</code>
        </div>"""

    content = f"""
    <div class="d-flex justify-content-between align-items-center mb-4">
      <h4 class="mb-0">Performance Evaluation Graphs</h4>
      <button class="btn btn-sm btn-outline-info" onclick="updateLiveGraphs()">
        Refresh Live Graphs
      </button>
    </div>

    <h6 class="text-muted mb-2">Live Runtime Graphs (from Ryu controller data)</h6>
    <div class="row g-3 mb-4">{live_cards}</div>

    <h6 class="text-muted mb-2">Static ML Evaluation Graphs (offline training)</h6>
    <div class="row g-3">{static_cards}</div>"""

    extra_js = """<script>
    function updateLiveGraphs() {
      fetch('/api/live-graphs')
        .then(r=>r.json())
        .then(d=>{ if(d.status==='ok') setTimeout(()=>location.reload(), 1500); });
    }
    </script>"""

    return _render("graphs", "Graphs", content, extra_js=extra_js)


@app.route("/graph-img/<filename>")
def graph_img(filename: str):
    safe = filename.replace("..", "").replace("/", "").replace("\\", "")
    if not safe.endswith(".png"):
        abort(404)
    return send_from_directory(str(GRAPHS_DIR), safe)


# =============================================================================
# REST API
# =============================================================================

@app.route("/api/flows")
def api_flows():
    """Last 50 live flows — always from live_store (never CSV)."""
    flows = live_store.get_recent(50)
    return jsonify({
        "flows":  flows,
        "count":  len(flows),
        "source": "live_ryu" if live_store.is_controller_online() else "buffer",
    })


@app.route("/api/predictions")
def api_predictions():
    """Flows that have a non-unknown prediction."""
    flows = live_store.get_recent(100)
    preds = [f for f in flows if f.get("predicted_class", "unknown") != "unknown"]
    return jsonify({"predictions": preds, "count": len(preds)})


@app.route("/api/summary")
def api_summary():
    """Dashboard KPI summary."""
    summary = live_store.get_summary()
    summary["timestamp"] = get_timestamp()
    return jsonify(summary)


@app.route("/api/status")
def api_status():
    """Controller / switch / model health."""
    status = live_store.get_status()
    status["dashboard"]  = "online"
    status["timestamp"]  = get_timestamp()
    return jsonify(status)


@app.route("/api/live-stats")
def api_live_stats():
    """Time-series data for Chart.js real-time graphs."""
    ts = live_store.get_time_series(points=30)
    return jsonify(ts)


@app.route("/api/live-graphs")
def api_live_graphs():
    """Trigger live graph regeneration on demand."""
    try:
        from graphs.live_graphs import update_live_graphs
        update_live_graphs()
        return jsonify({"status": "ok", "message": "Live graphs updated"})
    except Exception as exc:
        log.error("Live graph error: %s", exc)
        return jsonify({"status": "error", "message": str(exc)}), 500


# =============================================================================
# Helpers
# =============================================================================

def _fmt_uptime(secs: int) -> str:
    if secs < 60:
        return f"{secs}s"
    elif secs < 3600:
        return f"{secs//60}m {secs%60}s"
    else:
        return f"{secs//3600}h {(secs%3600)//60}m"


# =============================================================================
# Entry Point
# =============================================================================

if __name__ == "__main__":
    host  = cfg.get("dashboard.host", "0.0.0.0")
    port  = int(cfg.get("dashboard.port", 5000))
    debug = bool(cfg.get("dashboard.debug", False))

    print(f"\n{'='*55}")
    print(f"  SDN Traffic Classification Dashboard")
    print(f"  URL : http://127.0.0.1:{port}")
    print(f"  Data: monitor.live_store (real-time, no CSV)")
    print(f"{'='*55}\n")

    app.run(host=host, port=port, debug=debug)
