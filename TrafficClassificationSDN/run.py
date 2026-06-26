"""
run.py
======
Project Launcher for: Intelligent Traffic Classification and QoS Management in SDN

Commands:
    python run.py train       Generate dataset + train ML models (offline, once)
    python run.py dashboard   Start the Flask monitoring dashboard
    python run.py graphs      Generate all evaluation graphs
    python run.py evaluate    Run model evaluation + print classification report
    python run.py demo        Print step-by-step demo instructions
    python run.py test        Run unit tests

Full Demo (4 terminals):
    Terminal 1 (Ubuntu): ryu-manager controller/sdn_controller.py
    Terminal 2 (Ubuntu): sudo python3 topology/custom_topology.py
    Terminal 3 (any OS): python run.py dashboard
    Terminal 4 (Mininet): h1 iperf3 -s & h2 iperf3 -c 10.0.0.1 -u -b 512k
"""

from __future__ import annotations

import sys
import os
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

# ── Windows UTF-8 fix: set encoding for all print/log output ──────────────
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# ── Always run from project root so relative paths resolve correctly ───────
os.chdir(PROJECT_ROOT)


# ── Banner ────────────────────────────────────────────────────────────────

def _banner(title: str) -> None:
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60)


# ── Commands ─────────────────────────────────────────────────────────────

def cmd_train() -> None:
    """Offline workflow: generate dataset then train ML models."""
    _banner("STEP 1/2 — Generate Synthetic Training Dataset")
    print("  Generating 1800 labeled flow records (200 per class x 9 classes)...")
    # Use subprocess so the generator's own argparse doesn't conflict
    import subprocess
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "traffic" / "traffic_generator.py"),
         "--mode", "synthetic", "--flows", "200"],
        cwd=str(PROJECT_ROOT),
        env=env,
    )
    csv_out = PROJECT_ROOT / "dataset" / "raw_flow_stats.csv"
    if not csv_out.exists():
        print("  ERROR: dataset generation failed - CSV not created")
        return
    print(f"  OK  Dataset saved --> dataset/raw_flow_stats.csv ({csv_out.stat().st_size//1024} KB)")

    _banner("STEP 2/2 — Train ML Models")
    print("  Training Decision Tree + Random Forest with GridSearchCV...")
    try:
        from ml.model_trainer import ModelTrainer
        trainer = ModelTrainer()
        best_path = trainer.run()   # run() is the correct method name
        print(f"\n  OK  Best model saved --> {best_path}")
    except Exception as exc:
        print(f"  ERROR: Training failed: {exc}")


def cmd_dashboard() -> None:
    """Start the Flask live dashboard."""
    _banner("Starting SDN Traffic Dashboard")
    print("  URL: http://127.0.0.1:5000")
    print("  Press Ctrl+C to stop.\n")
    try:
        from dashboard.app import app
        from utils.helpers import ConfigLoader
        cfg  = ConfigLoader()
        host = cfg.get("dashboard.host", "0.0.0.0")
        port = int(cfg.get("dashboard.port", 5000))
        app.run(host=host, port=port, debug=False)
    except ImportError:
        print("  ❌ Flask not installed. Run: pip install flask")


def cmd_graphs() -> None:
    """Generate all evaluation graphs."""
    _banner("Generating Evaluation Graphs")

    # 1. ML evaluation graphs (confusion matrix, ROC, feature importance)
    print("  [1/2] ML evaluation graphs...")
    try:
        from ml.model_evaluator import ModelEvaluator
        evaluator = ModelEvaluator()
        evaluator.run()
        print("       OK confusion_matrix.png, roc_curve.png, feature_importance.png")
    except Exception as exc:
        print(f"       WARN Evaluator: {exc}")

    # 2. Performance comparison graphs (functions confirmed in performance_graphs.py)
    print("  [2/2] Performance comparison graphs...")
    try:
        graphs_path = PROJECT_ROOT / "graphs" / "performance_graphs.py"
        if graphs_path.exists():
            import importlib.util
            spec = importlib.util.spec_from_file_location("perf_graphs", graphs_path)
            mod  = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.plot_latency_comparison()
            mod.plot_throughput_comparison()
            mod.plot_packet_loss_comparison()
            mod.plot_class_distribution()
            mod.plot_training_comparison()
            print("       OK latency/throughput/packet_loss/distribution/training saved")
        else:
            print("       WARN graphs/performance_graphs.py not found")
    except Exception as exc:
        print(f"       WARN Performance graphs: {exc}")

    print(f"\n  OK All graphs saved --> {PROJECT_ROOT / 'graphs'}")


def cmd_evaluate() -> None:
    """Run model evaluation and print classification report."""
    _banner("Model Evaluation")
    try:
        from ml.model_evaluator import ModelEvaluator
        evaluator = ModelEvaluator()
        evaluator.run()
        print("\n  ✅ Evaluation complete. See logs/ml_pipeline.log for details.")
    except Exception as exc:
        print(f"  ❌ Error: {exc}")


def cmd_test() -> None:
    """Run unit tests."""
    _banner("Running Unit Tests")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/", "-v", "--tb=short"],
        cwd=str(PROJECT_ROOT),
    )
    if result.returncode == 0:
        print("\n  ✅ All tests passed.")
    else:
        print("\n  ❌ Some tests failed.")


def cmd_demo() -> None:
    """Print step-by-step demo instructions."""
    _banner("Full Demo Instructions")
    print("""
  +----------------------------------------------------------+
  |         COMPLETE DEMO -- 4 TERMINAL SEQUENCE             |
  +----------------------------------------------------------+

  PRE-REQUISITE (run once, any OS):
    python run.py train      <- Generate dataset + train models

  TERMINAL A -- Dashboard (any OS):
    python run.py dashboard
    -> Open http://127.0.0.1:5000
    -> Data source: monitor.live_store (no CSV at runtime)

  TERMINAL B -- Ryu Controller (Ubuntu only):
    ryu-manager controller/sdn_controller.py
    -> Wait for: "SDNController initialised"
    -> Dashboard will show "ONLINE" within 2 seconds

  TERMINAL C -- Mininet Topology (Ubuntu, sudo):
    sudo python3 topology/custom_topology.py
    -> Wait for: "mininet>" prompt

  TERMINAL C (Mininet prompt) -- Generate Live Traffic:
    mininet> pingall
    mininet> h1 iperf3 -s &
    mininet> h2 iperf3 -c 10.0.0.1 -u -b 512k -t 120 &
    mininet> h3 iperf3 -c 10.0.0.1 -t 120 &

  WHAT TO SHOW:
    1. Dashboard Home     -> controller ONLINE + class distribution bars
    2. Live Flows         -> real-time table updating every 2s
    3. Predictions        -> Random Forest predictions + confidence
    4. QoS Status         -> OpenFlow priority + queue utilization chart
    5. Graphs             -> ML accuracy + live bandwidth/flow charts

  EXPECTED OUTPUT:
    - RF accuracy: >94% on test set
    - VoIP priority: 65,535 (highest)
    - Unknown priority: 100 (lowest)
    - Dashboard refresh: 2 seconds
    - Live graphs auto-update every 30s
    """)


def cmd_verify() -> None:
    """Verify all project modules are correctly wired and models are ready."""
    _banner("Project Module Verification")
    results = []

    def _check(name, fn):
        try:
            fn()
            results.append((name, "PASS", ""))
        except Exception as exc:
            results.append((name, "FAIL", str(exc)[:80]))

    # 1. Models
    def _chk_models():
        from ml.classifier import TrafficClassifier
        clf = TrafficClassifier()
        assert clf.is_ready(), "Model not loaded"
        cls, conf = clf.predict({"src_port":80,"dst_port":443,"protocol":6,
            "packet_count":100,"byte_count":50000,"flow_duration_sec":10,
            "packets_per_sec":10,"bytes_per_sec":5000,"avg_packet_size_bytes":500})
        assert isinstance(cls, str) and len(cls) > 0
    _check("TrafficClassifier (model load + predict)", _chk_models)

    # 2. QoS Engine
    def _chk_qos():
        from qos.policy_engine import QoSPolicyEngine
        eng = QoSPolicyEngine()
        p = eng.get_policy("voip")
        assert p["priority"] == 65535
    _check("QoSPolicyEngine", _chk_qos)

    # 3. live_store
    def _chk_store():
        from monitor.live_store import live_store
        live_store.push({"src_ip":"10.0.0.1","dst_ip":"10.0.0.2",
                         "predicted_class":"voip","confidence":0.95,
                         "bytes_per_sec":5000,"packets_per_sec":10})
        recs = live_store.get_recent(1)
        assert len(recs) >= 1
        sm = live_store.get_summary()
        assert "controller" in sm
    _check("LiveStore (push + get_recent + summary)", _chk_store)

    # 4. StatsCollector
    def _chk_stats():
        from monitor.stats_collector import StatsCollector
        sc = StatsCollector(output_path=str(PROJECT_ROOT / "logs" / "test_verify.csv"))
        ok = sc.write_record({"src_ip":"10.0.0.1","dst_ip":"10.0.0.2",
            "src_port":80,"dst_port":443,"protocol":6,
            "packet_count":10,"byte_count":5000,"flow_duration_sec":1.0,
            "packets_per_sec":10,"bytes_per_sec":5000,"avg_packet_size_bytes":500},
            predicted_class="web_browsing", confidence=0.9)
        assert ok
    _check("StatsCollector (write_record)", _chk_stats)

    # 5. Dashboard imports
    def _chk_dashboard():
        import dashboard.app as da
        assert hasattr(da, "app")
        assert hasattr(da, "api_status")
    _check("Dashboard (Flask app imports)", _chk_dashboard)

    # 6. Dataset exists
    def _chk_dataset():
        p = PROJECT_ROOT / "dataset" / "raw_flow_stats.csv"
        assert p.exists(), f"Not found: {p}"
        import csv
        with open(p) as f:
            rows = list(csv.DictReader(f))
        assert len(rows) >= 100, f"Only {len(rows)} rows"
    _check("Dataset (raw_flow_stats.csv)", _chk_dataset)

    # 7. Models exist
    def _chk_model_files():
        for fname in ["best_model.joblib","scaler.joblib","label_encoder.joblib"]:
            p = PROJECT_ROOT / "models" / fname
            assert p.exists(), f"Missing: {fname}"
    _check("Model files (models/*.joblib)", _chk_model_files)

    # 8. Graphs exist
    def _chk_graphs():
        gdir = PROJECT_ROOT / "graphs"
        pngs = list(gdir.glob("*.png"))
        assert len(pngs) >= 5, f"Only {len(pngs)} PNGs in graphs/"
    _check("Graphs (graphs/*.png)", _chk_graphs)

    # Print results
    print(f"\n  {'Module':<45} {'Result':<8} Notes")
    print("  " + "-"*70)
    all_pass = True
    for name, result, note in results:
        icon = "PASS" if result == "PASS" else "FAIL"
        print(f"  {name:<45} {icon:<8} {note}")
        if result != "PASS":
            all_pass = False
    print("  " + "-"*70)
    print(f"\n  Result: {'ALL PASS' if all_pass else 'SOME FAILURES DETECTED'}")


def cmd_live_graphs() -> None:
    """Generate live runtime graphs (can also use dummy data for preview)."""
    _banner("Live Graph Generation")
    try:
        # Run as subprocess to avoid import issues with matplotlib backend
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        result = subprocess.run(
            [sys.executable, str(PROJECT_ROOT / "graphs" / "live_graphs.py")],
            cwd=str(PROJECT_ROOT), env=env
        )
        if result.returncode == 0:
            print("  OK Live graphs saved to graphs/")
        else:
            print("  WARN Non-zero exit (check output above)")
    except Exception as exc:
        print(f"  ERROR: {exc}")


# ── Main ─────────────────────────────────────────────────────────────────

COMMANDS = {
    "train":       (cmd_train,       "Generate dataset + train ML models (offline)"),
    "dashboard":   (cmd_dashboard,   "Start the real-time Flask dashboard"),
    "graphs":      (cmd_graphs,      "Generate ML evaluation graphs (offline)"),
    "live-graphs": (cmd_live_graphs, "Generate live runtime graphs (from live_store)"),
    "evaluate":    (cmd_evaluate,    "Run model evaluation + classification report"),
    "verify":      (cmd_verify,      "Verify all modules are working correctly"),
    "test":        (cmd_test,        "Run unit tests (pytest)"),
    "demo":        (cmd_demo,        "Print full 4-terminal demo instructions"),
}


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print("\nUsage: python run.py <command>\n")
        print("Commands:")
        for name, (_, desc) in COMMANDS.items():
            print(f"  {name:12s}  {desc}")
        print()
        return

    cmd_name = sys.argv[1]
    fn, _ = COMMANDS[cmd_name]
    fn()


if __name__ == "__main__":
    main()
