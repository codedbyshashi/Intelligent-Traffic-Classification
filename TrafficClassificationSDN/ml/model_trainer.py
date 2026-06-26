"""
ml/model_trainer.py
====================
Train Decision Tree and Random Forest classifiers on the processed dataset.

Steps:
  1. Run DataPreprocessor to get train/val/test splits
  2. Train Decision Tree (with GridSearch)
  3. Train Random Forest (with GridSearch)
  4. Compare on validation set
  5. Save best model as models/best_model.joblib
  6. Print comparison table

Usage:
    python3 ml/model_trainer.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import joblib
import numpy as np
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GridSearchCV, StratifiedKFold
from sklearn.metrics import accuracy_score, f1_score

from ml.data_preprocessor import DataPreprocessor
from utils.logger import get_logger
from utils.helpers import ConfigLoader

log = get_logger("sdn.ml", "logs/ml_pipeline.log")
cfg = ConfigLoader()


class ModelTrainer:
    """Train, tune, compare, and save Decision Tree + Random Forest models.

    Follows SRP — only responsible for model training.
    Evaluation details (graphs, reports) are in ModelEvaluator.
    """

    def __init__(self) -> None:
        models_rel = cfg.get("ml.models_dir", "models/")
        self._models_dir = Path(models_rel) if Path(models_rel).is_absolute() else PROJECT_ROOT / models_rel
        self._models_dir.mkdir(parents=True, exist_ok=True)
        self._random_state = int(cfg.get("ml.random_state", 42))
        self._cv_folds     = int(cfg.get("ml.cv_folds", 5))

    # ──────────────────────────────────────────────────────────────────────
    # Public
    # ──────────────────────────────────────────────────────────────────────

    def run(self) -> str:
        """Execute the full training pipeline.

        Returns
        -------
        str
            Path to the saved best model.
        """
        log.info("=== Model Training Pipeline ===")

        # ── 1. Preprocess ───────────────────────────────────────────────
        pp = DataPreprocessor()
        X_train, X_val, X_test, y_train, y_val, y_test, feat_names = pp.run()

        # ── 2. Train both models ─────────────────────────────────────────
        results: Dict[str, dict] = {}

        dt_model, dt_time = self._train_decision_tree(X_train, y_train)
        results["Decision Tree"] = {
            "model":   dt_model,
            "val_acc": accuracy_score(y_val, dt_model.predict(X_val)),
            "val_f1":  f1_score(y_val, dt_model.predict(X_val), average="weighted"),
            "train_time": dt_time,
        }

        rf_model, rf_time = self._train_random_forest(X_train, y_train)
        results["Random Forest"] = {
            "model":   rf_model,
            "val_acc": accuracy_score(y_val, rf_model.predict(X_val)),
            "val_f1":  f1_score(y_val, rf_model.predict(X_val), average="weighted"),
            "train_time": rf_time,
        }

        # ── 3. Compare and select best ───────────────────────────────────
        best_name, best_result = max(
            results.items(), key=lambda kv: kv[1]["val_f1"]
        )
        log.info("Best model: %s (val_f1=%.4f)", best_name, best_result["val_f1"])

        # ── 4. Save models ───────────────────────────────────────────────
        for name, res in results.items():
            slug = name.lower().replace(" ", "_")
            path = self._models_dir / f"{slug}.joblib"
            joblib.dump(res["model"], path)
            log.info("Saved %s → %s", name, path)

        best_path = self._models_dir / "best_model.joblib"
        joblib.dump(best_result["model"], best_path)
        log.info("Best model saved → %s", best_path)

        # ── 5. Save metadata ─────────────────────────────────────────────
        metadata = {
            "best_model_name":  best_name,
            "feature_names":    feat_names,
            "val_accuracy":     best_result["val_acc"],
            "val_f1_weighted":  best_result["val_f1"],
        }
        joblib.dump(metadata, self._models_dir / "model_metadata.joblib")

        # ── 6. Print comparison table ────────────────────────────────────
        self._print_comparison(results)

        return str(best_path)

    # ──────────────────────────────────────────────────────────────────────
    # Model Training
    # ──────────────────────────────────────────────────────────────────────

    def _train_decision_tree(
        self, X_train: np.ndarray, y_train: np.ndarray
    ) -> Tuple[DecisionTreeClassifier, float]:
        """Train Decision Tree with GridSearchCV."""
        log.info("Training Decision Tree...")

        param_grid = {
            "max_depth":        [5, 10, 20, None],
            "min_samples_split": [2, 5],
            "criterion":        ["gini", "entropy"],
        }
        base  = DecisionTreeClassifier(random_state=self._random_state)
        cv    = StratifiedKFold(n_splits=self._cv_folds, shuffle=True,
                                random_state=self._random_state)

        t0    = time.time()
        gs    = GridSearchCV(base, param_grid, cv=cv,
                             scoring="f1_weighted", n_jobs=-1, refit=True)
        gs.fit(X_train, y_train)
        elapsed = time.time() - t0

        log.info("DT best params: %s | val_score=%.4f | time=%.1fs",
                 gs.best_params_, gs.best_score_, elapsed)
        return gs.best_estimator_, elapsed

    def _train_random_forest(
        self, X_train: np.ndarray, y_train: np.ndarray
    ) -> Tuple[RandomForestClassifier, float]:
        """Train Random Forest with GridSearchCV."""
        log.info("Training Random Forest...")

        param_grid = {
            "n_estimators": [50, 100],
            "max_depth":    [10, 20, None],
            "max_features": ["sqrt", "log2"],
        }
        base = RandomForestClassifier(random_state=self._random_state,
                                      n_jobs=-1)
        cv   = StratifiedKFold(n_splits=self._cv_folds, shuffle=True,
                               random_state=self._random_state)

        t0   = time.time()
        gs   = GridSearchCV(base, param_grid, cv=cv,
                            scoring="f1_weighted", n_jobs=-1, refit=True)
        gs.fit(X_train, y_train)
        elapsed = time.time() - t0

        log.info("RF best params: %s | val_score=%.4f | time=%.1fs",
                 gs.best_params_, gs.best_score_, elapsed)
        return gs.best_estimator_, elapsed

    def _print_comparison(self, results: Dict[str, dict]) -> None:
        """Print a formatted model comparison table."""
        print("\n" + "=" * 60)
        print(f"  {'Model':<20} {'Val Acc':>10} {'Val F1':>10} {'Time (s)':>10}")
        print("=" * 60)
        for name, res in results.items():
            print(f"  {name:<20} "
                  f"{res['val_acc']:>10.4f} "
                  f"{res['val_f1']:>10.4f} "
                  f"{res['train_time']:>10.1f}")
        print("=" * 60 + "\n")


if __name__ == "__main__":
    trainer = ModelTrainer()
    best = trainer.run()
    print(f"✅ Training complete. Best model → {best}")
