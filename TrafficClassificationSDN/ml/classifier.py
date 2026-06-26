"""
ml/classifier.py
================
Real-Time Traffic Classifier — Phase 6.

Loads the trained model and scaler from disk.
Provides a single predict() method called by the SDN controller
for every new flow.

Usage:
    clf = TrafficClassifier()
    predicted_class, confidence = clf.predict(feature_dict)
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, Optional, Tuple, Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import joblib
import numpy as np

from ml.data_preprocessor import EXTENDED_FEATURE_COLS, FEATURE_COLS
from utils.logger import get_logger
from utils.helpers import ConfigLoader, safe_divide

log = get_logger("sdn.prediction", "logs/prediction.log")
cfg = ConfigLoader()

CONFIDENCE_THRESHOLD = float(cfg.get("ml.confidence_threshold", 0.60))


class TrafficClassifier:
    """Load and run the trained ML model for real-time flow classification.

    Responsible for:
      - Loading model, scaler, and label encoder from models/
      - Preprocessing a single feature dict to match training format
      - Returning (class_label, confidence) for every flow
      - Falling back to "unknown" if confidence < threshold or model missing

    Parameters
    ----------
    models_dir : str | None
        Path to models directory. Defaults to config value.
    """

    def __init__(self, models_dir: Optional[str] = None) -> None:
        raw = models_dir or cfg.get("ml.models_dir", "models/")
        self._models_dir = Path(raw) if Path(raw).is_absolute() else PROJECT_ROOT / raw
        self._model         = None
        self._scaler        = None
        self._label_encoder = None
        self._feature_names = None
        self._load_model()

    # ──────────────────────────────────────────────────────────────────────
    # Loading
    # ──────────────────────────────────────────────────────────────────────

    def _load_model(self) -> None:
        """Load model, scaler, and label encoder from disk.

        If any artefact is missing, classifier stays in fallback mode
        (always returns "unknown") — never crashes the controller.
        """
        model_path   = self._models_dir / "best_model.joblib"
        scaler_path  = self._models_dir / "scaler.joblib"
        encoder_path = self._models_dir / "label_encoder.joblib"
        meta_path    = self._models_dir / "model_metadata.joblib"

        missing = [str(p) for p in [model_path, scaler_path, encoder_path]
                   if not p.exists()]
        if missing:
            log.warning(
                "ML artefacts missing — classifier in fallback mode: %s", missing
            )
            return

        try:
            self._model         = joblib.load(model_path)
            self._scaler        = joblib.load(scaler_path)
            self._label_encoder = joblib.load(encoder_path)

            if meta_path.exists():
                meta = joblib.load(meta_path)
                self._feature_names = meta.get("feature_names", EXTENDED_FEATURE_COLS)
            else:
                self._feature_names = FEATURE_COLS

            log.info(
                "Classifier ready | model=%s | classes=%s",
                model_path.name, list(self._label_encoder.classes_),
            )
        except Exception as exc:
            log.error("Failed to load ML model: %s", exc, exc_info=True)
            self._model = None

    # ──────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────

    def predict(self, features: Dict[str, Any]) -> Tuple[str, float]:
        """Classify a flow and return (class_label, confidence).

        Parameters
        ----------
        features : dict
            Feature dict from SDNController._extract_features().
            Keys must include at least the FEATURE_COLS names.

        Returns
        -------
        (str, float)
            Predicted traffic class and confidence probability.
            Returns ("unknown", 0.0) if model is unavailable or confidence
            is below CONFIDENCE_THRESHOLD.
        """
        if self._model is None:
            return "unknown", 0.0

        try:
            X = self._dict_to_vector(features)
            X_scaled = self._scaler.transform([X])

            # Predict probabilities
            proba = self._model.predict_proba(X_scaled)[0]
            class_idx = int(np.argmax(proba))
            confidence = float(proba[class_idx])

            if confidence < CONFIDENCE_THRESHOLD:
                log.debug(
                    "Low confidence (%.2f < %.2f) → unknown",
                    confidence, CONFIDENCE_THRESHOLD,
                )
                return "unknown", confidence

            label = str(self._label_encoder.inverse_transform([class_idx])[0])
            log.info("Prediction: class=%s conf=%.3f", label, confidence)
            return label, confidence

        except Exception as exc:
            log.error("Prediction error: %s", exc, exc_info=True)
            return "unknown", 0.0

    def is_ready(self) -> bool:
        """Return True if the model is loaded and ready for predictions."""
        return self._model is not None

    @property
    def classes(self):
        """Return the list of known traffic class names."""
        if self._label_encoder is None:
            return []
        return list(self._label_encoder.classes_)

    # ──────────────────────────────────────────────────────────────────────
    # Feature Vector Construction
    # ──────────────────────────────────────────────────────────────────────

    def _dict_to_vector(self, features: Dict[str, Any]) -> list:
        """Convert a feature dict to an ordered numeric vector.

        Columns must match the order used during training.
        Missing features default to 0.
        """
        col_order = self._feature_names or FEATURE_COLS
        return [float(features.get(col, 0)) for col in col_order]
