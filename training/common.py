"""Shared, deterministic feature preparation for ICU Guard v2 models.

Nothing in this module is fitted on data: it only recodes one sentinel
(gender == -1) and sets physiologically impossible values to NaN using
broad, pre-specified ranges.  All fitted preprocessing (imputation,
scaling) lives inside the sklearn pipelines in train.py, so it can never
see held-out rows.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# Broad plausibility ranges, fixed before any model was fitted.  They are
# deliberately wide: the point is to drop unit errors and artefacts
# (e.g. temperature 98.3 recorded in Fahrenheit, meanbp -8), not to trim
# genuinely sick patients.  Applied to *_mean/*_min/*_max columns only.
RANGES = {
    "heartrate": (20, 250), "respiration": (4, 80), "sao2": (50, 100),
    "temperature": (25, 45), "sbp": (40, 300), "dbp": (10, 200),
    "meanbp": (20, 250), "lactate": (0.2, 30), "creatinine": (0.1, 25),
    "wbc": (0.1, 200), "platelets": (5, 2000), "glucose": (20, 1500),
    "hemoglobin": (2, 25), "sodium": (100, 180), "potassium": (1.5, 10),
    "bun": (1, 300), "ph": (6.5, 8.0), "pao2": (20, 700),
    "paco2": (10, 150), "inr": (0.5, 15), "ptt": (10, 300),
    "gcs": (3, 15),
}
SINGLE_RANGES = {
    "age_clean": (18, 100), "bmi": (10, 80), "admissionweight": (25, 350),
    "admissionheight": (100, 230), "total_urine_6h": (0, 10000),
    "urine_rate_ml_kg_h": (0, 20), "shock_index": (0.2, 3.0),
}


def prepare_features(frame: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    """Return a float DataFrame with exactly `features`, in order.

    Missing columns become all-NaN (the models were trained with heavy
    missingness and XGBoost handles NaN natively; the logistic pipeline
    imputes).  Extra columns are ignored.  This is the ONLY preparation
    inference needs before the saved pipeline.
    """
    cols = {c: (pd.to_numeric(frame[c], errors="coerce") if c in frame
                else pd.Series(np.nan, index=frame.index)) for c in features}
    out = pd.DataFrame(cols, index=frame.index).astype(float)
    if "gender" in out:
        out.loc[~out["gender"].isin([0.0, 1.0]), "gender"] = np.nan
    for prefix, (lo, hi) in RANGES.items():
        for suffix in ("mean", "min", "max"):
            col = f"{prefix}_{suffix}"
            if col in out:
                out.loc[(out[col] < lo) | (out[col] > hi), col] = np.nan
    for col, (lo, hi) in SINGLE_RANGES.items():
        if col in out:
            out.loc[(out[col] < lo) | (out[col] > hi), col] = np.nan
    return out[features]


def apply_platt(raw_prob: np.ndarray, coef: float, intercept: float) -> np.ndarray:
    """Platt scaling fitted on logit(raw): p = sigmoid(a*logit(raw) + b)."""
    p = np.clip(np.asarray(raw_prob, dtype=float), 1e-6, 1 - 1e-6)
    logit = np.log(p / (1 - p))
    return 1.0 / (1.0 + np.exp(-(coef * logit + intercept)))
