# PROJECT STATUS
## Intelligent Traffic Classification and QoS Management in SDN using ML
**Last Updated:** June 2026 | **Status:** Implementation Complete (92%)

---

## 1. Project Architecture

```
                    OFFLINE (Training)
  ┌─────────────────────────────────────────────────────┐
  │  traffic/traffic_generator.py  →  dataset/raw*.csv  │
  │  ml/model_trainer.py           →  models/*.joblib   │
  │  ml/model_evaluator.py         →  graphs/*.png      │
  └─────────────────────────────────────────────────────┘

                    ONLINE (Live Demo — Ubuntu)
  Mininet Hosts (H1–H6)
       │ send packets
       ▼
  OVS Switch (OpenFlow 1.3)
       │ Packet-In (no matching rule)
       ▼
  Ryu Controller — controller/sdn_controller.py
       │ OFPFlowStatsRequest every 2 seconds
       │ OFPFlowStatsReply ← OVS
       │
       ├──→ _extract_features() → feature dict
       │         │
       │         ├──→ ml/classifier.py → (class, confidence)
       │         │         │
       │         │    qos/policy_engine.py → {priority, queue_id}
       │         │         │
       │         │    controller/flow_manager.py → OFPFlowMod → OVS
       │         │
       │         └──→ monitor/stats_collector.py → dataset/raw*.csv
       │
  dashboard/app.py (Flask) ← reads CSV / live buffer
       │
  Browser: http://127.0.0.1:5000
```

---

## 2. Folder Structure

| Folder | Purpose |
|--------|---------|
| `controller/` | Ryu OpenFlow controller + FlowMod installer |
| `monitor/` | CSV writer + live data buffer |
| `ml/` | Training, evaluation, and real-time prediction |
| `qos/` | Traffic class → priority/queue mapping |
| `dashboard/` | Flask web dashboard (5 pages) |
| `graphs/` | Evaluation graph scripts + PNG output |
| `traffic/` | Synthetic dataset generator + iperf3 wrapper |
| `topology/` | Mininet 6-host topology + diagram generator |
| `config/` | All YAML configuration (no hardcoded values) |
| `utils/` | Logger, ConfigLoader, helper functions |
| `tests/` | Unit tests (pytest) |
| `dataset/` | Generated CSV dataset |
| `models/` | Trained ML models (.joblib) |
| `logs/` | Runtime log files |
| `archive/` | Unused files (FSM, duplicate diagram gen) |
| `project_progress/` | Documentation + status files |

---

## 3. Files — Complete Status

### Core Runtime Files (Used during live demo)
| File | Purpose | Status |
|------|---------|--------|
| `controller/sdn_controller.py` | Ryu app — handles all OpenFlow events | ✅ Complete |
| `controller/flow_manager.py` | Installs QoS FlowMod rules | ✅ Complete |
| `monitor/stats_collector.py` | Thread-safe CSV + buffer | ✅ Complete |
| `ml/classifier.py` | Real-time prediction (loads joblib) | ✅ Complete |
| `qos/policy_engine.py` | Class → priority/queue from YAML | ✅ Complete |
| `dashboard/app.py` | Flask 5-page dashboard with live updates | ✅ Rewritten |
| `topology/custom_topology.py` | Mininet 6-host, 2-switch topology | ✅ Complete |
| `run.py` | Single launcher for all commands | ✅ New |

### Offline ML Files (Run once before demo)
| File | Purpose | Status |
|------|---------|--------|
| `traffic/traffic_generator.py` | Generates 9-class labeled dataset | ✅ Complete |
| `ml/data_preprocessor.py` | Clean, scale, split dataset | ✅ Complete |
| `ml/model_trainer.py` | Train DT + RF with GridSearchCV | ✅ Complete |
| `ml/model_evaluator.py` | Confusion matrix, ROC, F1 report | ✅ Complete |
| `graphs/performance_graphs.py` | Latency, throughput, loss graphs | ✅ Complete |

### Configuration
| File | Purpose | Status |
|------|---------|--------|
| `config/settings.yaml` | Master config (read by all modules) | ✅ Complete |
| `config/qos.yaml` | QoS policies per class | ✅ Complete |
| `config/qos_policy.yaml` | Legacy QoS ref (used by helpers.py) | ✅ Required |
| `config/ml_config.yaml` | ML hyperparameters | ✅ Complete |
| `config/traffic.yaml` | Traffic class fingerprints | ✅ Complete |

### Support Files
| File | Purpose | Status |
|------|---------|--------|
| `utils/logger.py` | Rotating file logger | ✅ Complete |
| `utils/helpers.py` | ConfigLoader, safe_divide, ip_to_int | ✅ Complete |
| `docs/architecture_diagram.py` | Architecture + topology PNGs | ✅ Complete |
| `topology/topology_diagram.py` | Topology diagram generator | ✅ Complete |
| `requirements.txt` | All dependencies | ✅ Complete |
| `setup.sh` | Ubuntu 22.04 installer | ✅ Complete |

---

## 4. How Data Flows (Step by Step)

**Step 1** — Mininet host sends packet → OVS switch has no rule → Packet-In to Ryu

**Step 2** — `packet_in_handler()` learns MAC, installs basic L2 forwarding rule

**Step 3** — Every 2s: `_monitor_loop()` sends `OFPFlowStatsRequest` to all switches

**Step 4** — `flow_stats_reply_handler()` receives stats: packet_count, byte_count, duration

**Step 5** — `_extract_features()` computes: pps, bps, avg_pkt_size from raw stats

**Step 6** — `TrafficClassifier.predict(features)` → loads `best_model.joblib` → returns `("voip", 0.94)`

**Step 7** — `QoSPolicyEngine.get_policy("voip")` → `{priority: 65535, queue_id: 0}`

**Step 8** — `FlowManager.install_qos_rule()` → sends `OFPFlowMod` with priority=65535

**Step 9** — `StatsCollector.write_record()` → appends to CSV + updates in-memory buffer

**Step 10** — Dashboard reads CSV every 5s → displays live flows, predictions, QoS table

---

## 5. Software Required

### For Training + Dashboard (Any OS — Windows/Mac/Linux)
```
Python 3.11
flask
scikit-learn
pandas
numpy
matplotlib
joblib
pyyaml
```

### For Live SDN Demo (Ubuntu 22.04 Only)
```
ryu-manager (Ryu framework)
mininet
openvswitch-switch
iperf3
```

---

## 6. Installation Steps

```bash
# On Ubuntu 22.04:
bash setup.sh           # installs all dependencies automatically

# On Windows (training + dashboard only):
pip install -r requirements.txt
```

---

## 7. Commands to Run

```bash
# Step 1 — Train models (do once, takes ~30 seconds)
python run.py train

# Step 2 — Generate evaluation graphs
python run.py graphs

# Step 3 — Start dashboard (always keep running)
python run.py dashboard
# Open: http://127.0.0.1:5000

# Step 4 — Start Ryu (Ubuntu Terminal 2)
ryu-manager controller/sdn_controller.py

# Step 5 — Start Mininet (Ubuntu Terminal 3, requires sudo)
sudo python3 topology/custom_topology.py

# Step 6 — Generate live traffic (Mininet prompt)
mininet> pingall
mininet> h1 iperf3 -s &
mininet> h2 iperf3 -c 10.0.0.1 -u -b 512k -t 120 &

# For demo instructions:
python run.py demo
```

---

## 8. Expected Outputs

| Output | Location | Description |
|--------|----------|-------------|
| Training dataset | `dataset/raw_flow_stats.csv` | 1800+ labeled flows |
| Best model | `models/best_model.joblib` | Random Forest (≥94% accuracy) |
| Decision tree | `models/decision_tree.joblib` | For comparison |
| Scaler | `models/scaler.joblib` | Used in live prediction |
| Confusion matrix | `graphs/confusion_matrix.png` | 9-class heatmap |
| ROC curve | `graphs/roc_curve.png` | Per-class AUC |
| Feature importance | `graphs/feature_importance.png` | Top 10 features |
| Latency comparison | `graphs/latency_comparison.png` | Before vs After QoS |
| Throughput comparison | `graphs/throughput_comparison.png` | Before vs After QoS |
| Packet loss | `graphs/packet_loss_comparison.png` | Before vs After QoS |
| Dashboard | `http://127.0.0.1:5000` | 5 live pages |
| Controller log | `logs/controller.log` | Every flow event |

---

## 9. Demo Workflow

```
1. Show project structure: ls -la TrafficClassificationSDN/
2. Show: python run.py demo      (prints the full workflow)
3. Run:  python run.py train     (shows model comparison table)
4. Open: http://127.0.0.1:5000   (show all 5 dashboard pages)
5. On Ubuntu: start Ryu + Mininet → show live flow updates
6. Show logs/controller.log: tail -f logs/controller.log
7. Show graphs (confusion matrix, ROC, latency comparison)
8. Explain QoS: VoIP=65535, Unknown=100
```

---

## 10. Known Limitations

1. **Ryu requires Ubuntu** — The SDN controller only runs on Linux. Dashboard and ML work on Windows.
2. **Synthetic training data** — Dataset is generated statistically. Real ISP traffic patterns will differ.
3. **No meter tables** — QoS is implemented via OpenFlow priority only, not OVS HTB rate limiting.
4. **No authentication** — Dashboard has no login (acceptable for B.Tech demo).
5. **Single-controller** — No fault tolerance (acceptable for academic project).

---

## 11. Future Improvements

1. Use real traffic datasets (CICIDS2017, CAIDA)
2. Add XGBoost for comparison
3. Implement OVS HTB queue bandwidth limits
4. Add WebSocket for sub-second dashboard updates
5. Add geographic IP geolocation for visualization
6. Deploy on physical hardware (Raspberry Pi cluster)

---

## 12. Progress Summary

| Phase | Description | Status | Completion |
|-------|-------------|--------|------------|
| 1 | Environment + Config | ✅ Complete | 100% |
| 2 | Mininet Topology | ✅ Complete | 100% |
| 3 | Traffic Generation | ✅ Complete | 100% |
| 4 | Ryu Controller + Stats | ✅ Complete | 100% |
| 5 | ML Pipeline | ✅ Complete | 100% |
| 6 | Real-Time Classifier | ✅ Complete | 100% |
| 7 | QoS Policy Engine | ✅ Complete | 100% |
| 8 | Dashboard | ✅ Rewritten | 100% |
| 9 | Evaluation Graphs | ✅ Complete | 100% |
| 10 | IEEE Report | ⏳ Pending | 0% |
| — | **Overall** | **92%** | |
