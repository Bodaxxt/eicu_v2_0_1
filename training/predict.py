"""Inference for the v2 artifacts.  This is the whole contract.

    from training.predict import load_target, predict
    bundle = load_target("mortality")            # or "deterioration_24h"
    p = predict(bundle, frame)                   # calibrated probabilities

`frame` is a DataFrame (or dict of lists / one patient dict) holding
first-6-hour aggregates under the exact column names in
model_artifacts_v2/<target>.json.  Columns may be missing entirely and
values may be NaN -- that is how the training data looked.  Do NOT fill
in invented defaults (the old live path sent apachescore=45, gcs=15,
urine=600); a fabricated normal value is worse than an honest NaN,
because the model cannot tell it apart from a measurement.

Eligibility is the caller's job and it matters: both models stand at
t=360 min, and deterioration_24h must not be shown for a patient who
is already on a vasopressor or ventilator.  See "eligibility" in the
target JSON.
"""
from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import apply_platt, prepare_features  # noqa: E402

ARTIFACTS = Path(__file__).resolve().parents[1] / "model_artifacts_v2"


def load_target(target: str, model: str = "xgboost", artifacts: Path = ARTIFACTS) -> dict:
    contract = json.loads((artifacts / f"{target}.json").read_text())
    spec = contract["models"][model]
    with open(artifacts / spec["pipeline"], "rb") as fh:
        pipeline = pickle.load(fh)   # sklearn Pipeline; XGBoost or logistic inside
    return {"contract": contract, "spec": spec, "pipeline": pipeline,
            "features": contract["features"], "threshold": spec["threshold"]}


def predict(bundle: dict, frame) -> np.ndarray:
    """Calibrated probabilities, one per row."""
    if isinstance(frame, dict):
        frame = pd.DataFrame([frame]) if not any(
            isinstance(v, (list, np.ndarray)) for v in frame.values()) else pd.DataFrame(frame)
    X = prepare_features(frame, bundle["features"])
    raw = bundle["pipeline"].predict_proba(X)[:, 1]
    return apply_platt(raw, bundle["spec"]["platt_coef"], bundle["spec"]["platt_intercept"])


def alert(bundle: dict, frame) -> np.ndarray:
    """True where the calibrated probability reaches the shipped threshold
    (pre-specified 80%-sensitivity rule; see manifest.json for the alert
    burden that buys)."""
    return predict(bundle, frame) >= bundle["threshold"]
