"""
ml/model_evaluator.py
======================
Evaluate trained models and generate all performance graphs.

Generates:
  graphs/confusion_matrix.png
  graphs/roc_curve.png
  graphs/feature_importance.png
  graphs/accuracy_comparison.png
  results/classification_report.txt

Usage:
    python3 ml/model_evaluator.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score, classification_report, confusion_matrix,
    f1_score, precision_score, recall_score,
    roc_auc_score, roc_curve,
)
from sklearn.preprocessing import label_binarize

from ml.data_preprocessor import DataPreprocessor
from utils.logger import get_logger
from utils.helpers import ConfigLoader

log = get_logger("sdn.ml", "logs/ml_pipeline.log")
cfg = ConfigLoader()

# ── Shared dark theme ──────────────────────────────────────────────────────
BG     = "#0d1117"
PANEL  = "#161b22"
TEXT   = "#e6edf3"
ACCENT = "#58a6ff"
GREEN  = "#3fb950"
RED    = "#f85149"
MUTED  = "#8b949e"

CLASS_COLORS = [
    "#f85149", "#ff7b72", "#3fb950", "#d2a8ff",
    "#ffa657", "#e3b341", "#79c0ff", "#8b949e", "#58a6ff",
]


class ModelEvaluator:
    """Load trained models and evaluate on the held-out test set.

    Generates all evaluation graphs automatically.
    """

    def __init__(
        self,
        models_dir: str = "models/",
        graphs_dir: str = "graphs/",
        results_dir: str = "results/",
    ) -> None:
        def _abs(p: str) -> Path:
            return Path(p) if Path(p).is_absolute() else PROJECT_ROOT / p
        self._models_dir  = _abs(models_dir)
        self._graphs_dir  = _abs(graphs_dir)
        self._results_dir = _abs(results_dir)
        for d in [self._graphs_dir, self._results_dir]:
            d.mkdir(parents=True, exist_ok=True)

    # ──────────────────────────────────────────────────────────────────────
    # Public
    # ──────────────────────────────────────────────────────────────────────

    def run(self) -> dict:
        """Full evaluation pipeline.

        Returns
        -------
        dict
            Summary metrics for the best model on the test set.
        """
        log.info("=== Model Evaluation Pipeline ===")

        # ── Prepare test set ─────────────────────────────────────────────
        pp = DataPreprocessor()
        _, _, X_test, _, _, y_test, feat_names = pp.run()

        scaler, encoder = DataPreprocessor.load_artefacts(str(self._models_dir))
        class_names = list(encoder.classes_)

        # ── Load models ──────────────────────────────────────────────────
        models = {}
        for slug, display in [("decision_tree", "Decision Tree"),
                               ("random_forest", "Random Forest")]:
            path = self._models_dir / f"{slug}.joblib"
            if path.exists():
                models[display] = joblib.load(path)
                log.info("Loaded %s from %s", display, path)

        if not models:
            raise FileNotFoundError(
                "No trained models found. Run: python3 ml/model_trainer.py"
            )

        # ── Evaluate each model ──────────────────────────────────────────
        all_metrics: dict = {}
        for name, model in models.items():
            y_pred = model.predict(X_test)
            metrics = {
                "accuracy":  accuracy_score(y_test, y_pred),
                "precision": precision_score(y_test, y_pred, average="weighted",
                                              zero_division=0),
                "recall":    recall_score(y_test, y_pred, average="weighted",
                                           zero_division=0),
                "f1":        f1_score(y_test, y_pred, average="weighted",
                                       zero_division=0),
            }
            all_metrics[name] = metrics
            log.info("%s | acc=%.4f f1=%.4f", name, metrics["accuracy"], metrics["f1"])

        # ── Graphs ───────────────────────────────────────────────────────
        best_name = max(all_metrics, key=lambda k: all_metrics[k]["f1"])
        best_model = models[best_name]
        y_pred_best = best_model.predict(X_test)

        self._plot_confusion_matrix(y_test, y_pred_best, class_names, best_name)
        self._plot_accuracy_comparison(all_metrics)
        self._plot_feature_importance(best_model, feat_names, best_name)
        self._plot_roc_curves(best_model, X_test, y_test, class_names)

        # ── Text Report ──────────────────────────────────────────────────
        report = classification_report(
            y_test, y_pred_best,
            target_names=class_names, zero_division=0
        )
        report_path = self._results_dir / "classification_report.txt"
        report_path.write_text(
            f"Model: {best_name}\n\n{report}", encoding="utf-8"
        )
        log.info("Classification report → %s", report_path)

        self._print_summary(all_metrics)
        return all_metrics

    # ──────────────────────────────────────────────────────────────────────
    # Graphs
    # ──────────────────────────────────────────────────────────────────────

    def _plot_confusion_matrix(
        self,
        y_true: np.ndarray,
        y_pred: np.ndarray,
        class_names: List[str],
        model_name: str,
    ) -> None:
        """Plot and save normalised confusion matrix."""
        cm = confusion_matrix(y_true, y_pred)
        cm_norm = cm.astype(float) / cm.sum(axis=1, keepdims=True)

        fig, ax = plt.subplots(figsize=(10, 8))
        fig.patch.set_facecolor(BG)
        ax.set_facecolor(BG)

        im = ax.imshow(cm_norm, cmap="Blues", vmin=0, vmax=1)
        plt.colorbar(im, ax=ax)

        ax.set_xticks(range(len(class_names)))
        ax.set_yticks(range(len(class_names)))
        ax.set_xticklabels(class_names, rotation=45, ha="right", color=TEXT)
        ax.set_yticklabels(class_names, color=TEXT)

        for i in range(len(class_names)):
            for j in range(len(class_names)):
                val = cm_norm[i, j]
                color = "white" if val > 0.5 else TEXT
                ax.text(j, i, f"{val:.2f}", ha="center", va="center",
                        fontsize=8, color=color)

        ax.set_title(f"Confusion Matrix — {model_name}", color=TEXT,
                     fontsize=13, fontweight="bold", pad=15)
        ax.set_xlabel("Predicted", color=TEXT)
        ax.set_ylabel("Actual", color=TEXT)
        ax.tick_params(colors=TEXT)

        out = self._graphs_dir / "confusion_matrix.png"
        plt.tight_layout()
        plt.savefig(out, dpi=150, bbox_inches="tight", facecolor=BG)
        plt.close()
        log.info("Confusion matrix → %s", out)
        print(f"  ✔ Confusion matrix saved → {out}")

    def _plot_accuracy_comparison(self, all_metrics: dict) -> None:
        """Bar chart comparing accuracy, precision, recall, F1 for all models."""
        fig, ax = plt.subplots(figsize=(10, 5))
        fig.patch.set_facecolor(BG)
        ax.set_facecolor(BG)

        metrics_keys = ["accuracy", "precision", "recall", "f1"]
        x = np.arange(len(metrics_keys))
        width = 0.35
        colors = [ACCENT, GREEN]

        for i, (name, metrics) in enumerate(all_metrics.items()):
            vals = [metrics[k] for k in metrics_keys]
            bars = ax.bar(x + i * width, vals, width,
                          label=name, color=colors[i % len(colors)],
                          alpha=0.85)
            for bar, val in zip(bars, vals):
                ax.text(bar.get_x() + bar.get_width()/2,
                        bar.get_height() + 0.01,
                        f"{val:.3f}", ha="center", va="bottom",
                        fontsize=8, color=TEXT)

        ax.set_xticks(x + width/2)
        ax.set_xticklabels([m.capitalize() for m in metrics_keys], color=TEXT)
        ax.set_ylim(0, 1.15)
        ax.set_title("Model Comparison — Accuracy, Precision, Recall, F1",
                     color=TEXT, fontsize=12, fontweight="bold")
        ax.set_ylabel("Score", color=TEXT)
        ax.tick_params(colors=TEXT)
        ax.legend(facecolor=PANEL, labelcolor=TEXT)
        ax.set_facecolor(BG)

        out = self._graphs_dir / "accuracy_comparison.png"
        plt.tight_layout()
        plt.savefig(out, dpi=150, bbox_inches="tight", facecolor=BG)
        plt.close()
        log.info("Accuracy comparison → %s", out)
        print(f"  ✔ Accuracy comparison  → {out}")

    def _plot_feature_importance(
        self,
        model: object,
        feat_names: List[str],
        model_name: str,
    ) -> None:
        """Horizontal bar chart of feature importances (if supported)."""
        if not hasattr(model, "feature_importances_"):
            return

        importances = model.feature_importances_
        idx = np.argsort(importances)[::-1]
        top_n = min(15, len(feat_names))
        idx = idx[:top_n]

        fig, ax = plt.subplots(figsize=(10, 6))
        fig.patch.set_facecolor(BG)
        ax.set_facecolor(BG)

        colors = [CLASS_COLORS[i % len(CLASS_COLORS)] for i in range(top_n)]
        bars = ax.barh(range(top_n), importances[idx][::-1], color=colors[::-1])

        ax.set_yticks(range(top_n))
        ax.set_yticklabels([feat_names[i] for i in idx][::-1], color=TEXT)
        ax.set_xlabel("Importance", color=TEXT)
        ax.set_title(f"Feature Importance — {model_name}",
                     color=TEXT, fontsize=12, fontweight="bold")
        ax.tick_params(colors=TEXT)

        out = self._graphs_dir / "feature_importance.png"
        plt.tight_layout()
        plt.savefig(out, dpi=150, bbox_inches="tight", facecolor=BG)
        plt.close()
        log.info("Feature importance → %s", out)
        print(f"  ✔ Feature importance   → {out}")

    def _plot_roc_curves(
        self,
        model: object,
        X_test: np.ndarray,
        y_test: np.ndarray,
        class_names: List[str],
    ) -> None:
        """One-vs-Rest ROC curves for all classes."""
        n_classes = len(class_names)
        y_bin = label_binarize(y_test, classes=range(n_classes))

        if not hasattr(model, "predict_proba"):
            return

        y_score = model.predict_proba(X_test)

        fig, ax = plt.subplots(figsize=(10, 7))
        fig.patch.set_facecolor(BG)
        ax.set_facecolor(BG)

        for i, cls_name in enumerate(class_names):
            if i >= y_score.shape[1]:
                break
            fpr, tpr, _ = roc_curve(y_bin[:, i], y_score[:, i])
            auc = roc_auc_score(y_bin[:, i], y_score[:, i])
            c = CLASS_COLORS[i % len(CLASS_COLORS)]
            ax.plot(fpr, tpr, color=c, lw=2,
                    label=f"{cls_name} (AUC={auc:.2f})")

        ax.plot([0, 1], [0, 1], color=MUTED, lw=1, ls="--")
        ax.set_xlabel("False Positive Rate", color=TEXT)
        ax.set_ylabel("True Positive Rate", color=TEXT)
        ax.set_title("ROC Curves — One-vs-Rest", color=TEXT,
                     fontsize=12, fontweight="bold")
        ax.legend(facecolor=PANEL, labelcolor=TEXT, fontsize=8)
        ax.tick_params(colors=TEXT)

        out = self._graphs_dir / "roc_curve.png"
        plt.tight_layout()
        plt.savefig(out, dpi=150, bbox_inches="tight", facecolor=BG)
        plt.close()
        log.info("ROC curves → %s", out)
        print(f"  ✔ ROC curves           → {out}")

    def _print_summary(self, all_metrics: dict) -> None:
        print("\n" + "=" * 55)
        print("  Evaluation Summary")
        print("=" * 55)
        for name, m in all_metrics.items():
            print(f"  {name}")
            print(f"    Accuracy  : {m['accuracy']:.4f}")
            print(f"    Precision : {m['precision']:.4f}")
            print(f"    Recall    : {m['recall']:.4f}")
            print(f"    F1 Score  : {m['f1']:.4f}")
        print("=" * 55 + "\n")


if __name__ == "__main__":
    ev = ModelEvaluator()
    ev.run()
    print("✅ Evaluation complete. Check graphs/ and results/")
