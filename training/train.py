#!/usr/bin/env python3
"""Honest training and evaluation for ICU Guard (model_artifacts_v2).

Run from the repository root, one command, no network, no absolute paths:

    python training/train.py

What this replaces and why
--------------------------
The original training code is lost, and the reviews showed the old
artifacts could not be defended anyway: 345 of 428 "deterioration"
events had already happened at or before the prediction time, the
"severe" target was a circular function of APACHE/lactate, APACHE IV
(which looks at the first 24 hours) was a feature in a model that
claims to stand at hour 6, the XGBoost models used a large
scale_pos_weight with no calibrator in the inference path, and there
were no baselines at all.

Targets trained here
--------------------
1. mortality (primary): in-hospital death, predicted at t = 360 min
   from first-6-hour aggregates only, for patients still in the ICU
   and alive at t.  APACHE columns are baselines, never features.
2. deterioration_24h (secondary, exploratory): NEW vasopressor or
   invasive ventilation starting in (360, 1800] minutes, among
   patients who had not already started either by t.  Discharge or
   death without the event inside the window is a competing event and
   counts as "event did not occur in this ICU stay within 24 h" --
   the estimand is cumulative incidence in the unit, stated plainly
   in the manifest.  61 events: the confidence intervals are wide and
   the report says so.

"severe" is NOT trained.  Its stored definition (78.5% positive) and
its notebook redefinition (APACHE >= 50 or lactate_max > 4, 41.2%)
are both severity labels built from the same physiology (and, for
APACHE, from hours 6-24).  Predicting a score from its own ingredients
is not prediction.  If a severity display is wanted, show APACHE
itself, labelled with its 24-hour window.

Design (small data: 145 deaths, 61 deterioration events)
----------------------------------------------------------
A single train/test split would leave ~29 deaths in test and make
every comparison noise, so evaluation is nested cross-validation:

* Outer: stratified 5-fold.  Every patient gets exactly one
  out-of-fold prediction from a model that never saw them.
* Inside each outer training set, an inner stratified 5-fold produces
  out-of-fold scores used ONLY to fit the Platt calibrator and to pick
  the alert threshold (pre-specified rule: highest threshold that
  still reaches 80% sensitivity on those inner scores).  The base
  model is then refit on the full outer training set, calibrated, and
  applied to the outer fold.
* Hyperparameters are fixed in advance and heavily regularised.  There
  is no tuning loop, because tuning on 145 events would mostly tune
  to noise, and any tuning that touched the outer folds would leak.
* The shipped artifact refits the same recipe on all eligible
  patients (calibrator and threshold from inner out-of-fold scores on
  the full cohort).  Reported performance is the nested-CV estimate,
  which describes models trained on 80% of the data.

Uncertainty is a patient-level bootstrap (2,000 resamples, fixed seed)
over the out-of-fold predictions.  It captures sampling uncertainty of
the evaluation, not the extra variance of refitting, so true intervals
are a little wider still.  No temporal or hospital-level validation is
possible: the cohort has no hospital id and no calendar time.

Outputs (model_artifacts_v2/, old model_artifacts/ untouched)
--------------------------------------------------------------
manifest.json            full definitions, exclusions, splits, metrics
<target>.json            per-target contract: features, Platt, threshold
<target>_pipeline.pkl    fitted XGBoost pipeline (sklearn + xgboost only)
<target>_logistic_pipeline.pkl   fitted logistic-regression pipeline
<target>_oof_predictions.csv     out-of-fold scores (no patient ids)
REPORT.md                human-readable results, old vs new
"""
from __future__ import annotations

import hashlib
import json
import pickle
import platform
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
import xgboost
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import apply_platt, prepare_features  # noqa: E402

warnings.filterwarnings("ignore", category=FutureWarning)  # sklearn C->alpha notice

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "multilabel_cohort.csv"
OUT = ROOT / "model_artifacts_v2"
SEED = 20261218
T_PREDICT = 360          # minutes from ICU admission
DET_WINDOW_END = 360 + 24 * 60
TARGET_SENSITIVITY = 0.80
N_BOOTSTRAP = 2000

# ---------------------------------------------------------------- columns
# Every column of the CSV is accounted for: either it is a feature, or it
# appears here with the reason it cannot be one.  train.py asserts the
# partition, so a new column in the cohort cannot slip in silently.
EXCLUDED = {
    # identifiers / bookkeeping
    "patientunitstayid": "identifier",
    "uniquepid": "identifier",
    "age": "exact duplicate of age_clean",
    "unitadmitsource": "raw string; the admissiontype_* one-hots carry it",
    # outcomes and anything that encodes them
    "y_mortality": "target (mortality)",
    "y_deterioration": "old prevalent-event target; rebuilt from det_event_offset",
    "y_severe": "circular severity label; not trained",
    "y_any": "composite of the targets",
    "hospitaldischargestatus": "the mortality outcome itself (Alive/Expired)",
    # the future: discharge times, event times, lead times
    "unitdischargeoffset": "future: when the patient leaves the ICU",
    "hospitaldischargeoffset": "future: when the patient leaves hospital / dies",
    "leadtime_mortality": "future: time from t to death",
    "det_event_offset": "defines the deterioration target",
    "leadtime_deterioration": "future: time from t to the event (negative for 345 patients)",
    "lac_crit_offset": "future/pre-window critical-lactate timing, spans the whole stay",
    "severe_event_offset": "timing of the circular severe label, spans the whole stay",
    "leadtime_severe": "future: derived from severe_event_offset",
    # APACHE IV: computed from the worst values of the first 24 hours, so it
    # has seen hours 6-24 that a t=360 model has not.  Baselines only.
    "apachescore": "APACHE IV, first 24 h -> baseline, not a feature",
    "acutephysiologyscore": "APACHE physiology component, first 24 h",
    "predictedicumortality": "APACHE IV's own mortality prediction -> baseline",
    "predictediculos": "APACHE IV predicted length of stay, first 24 h",
    # unknown provenance: if these came from eICU `diagnosis`, they are
    # recorded across the stay and sometimes at discharge.  Without the
    # extraction script nobody can prove they were known at hour 6, so
    # they stay out of the primary model rather than in on hope.
    "has_diabetes": "comorbidity of unverifiable timing (no extraction code)",
    "has_ckd": "comorbidity of unverifiable timing (no extraction code)",
    "has_chf": "comorbidity of unverifiable timing (no extraction code)",
    "has_copd": "comorbidity of unverifiable timing (no extraction code)",
    "has_hypertension": "comorbidity of unverifiable timing (no extraction code)",
}
# Constant (all zero) once prevalent events are excluded.
DET_EXTRA_EXCLUDED = {
    "vasopressor_6h": "eligibility criterion: 0 for every eligible patient",
    "ventilation_6h": "eligibility criterion: 0 for every eligible patient",
}

OLD_METRICS = {  # model_artifacts/metrics_*.json, single 80/20 split, n_test=342
    "mortality": {"auroc": 0.834637, "auprc": 0.420804, "brier": 0.074034,
                  "note": "APACHE IV + predictedicumortality were features; "
                          "scale_pos_weight=10.66, no calibrator; train AUROC 0.9999"},
    "deterioration": {"auroc": 0.864663, "auprc": 0.682150, "brier": 0.121638,
                      "note": "345/428 events already present at t=360; largely "
                              "detecting current ventilation/vasopressors"},
    "severe": {"auroc": 0.759130, "auprc": 0.900184, "brier": 0.182724,
               "note": "circular label, 78.5% positive; AUPRC 0.90 is mostly prevalence"},
}


def make_xgboost() -> Pipeline:
    """Heavily regularised, fixed in advance.  No scale_pos_weight: it
    distorts probabilities, and calibration should fix small bias, not
    undo a 10x weight.  min_child_weight=2 is a Hessian sum, not a patient
    count: at 4.5% prevalence one patient contributes ~0.04, so a
    "20 patients per leaf" reading (20) would forbid almost every split
    and ship a constant.  2 asks for roughly 25-50 patients per leaf.
    NaN stays NaN -- XGBoost learns a default
    direction, and 'this lab was never ordered' is real information."""
    return Pipeline([("model", XGBClassifier(
        n_estimators=250, learning_rate=0.03, max_depth=2,
        min_child_weight=2, reg_lambda=5.0, reg_alpha=0.0, gamma=0.0,
        subsample=0.8, colsample_bytree=0.6, scale_pos_weight=1.0,
        objective="binary:logistic", eval_metric="logloss",
        tree_method="hist", n_jobs=1, random_state=SEED))])


def make_logistic() -> Pipeline:
    """Fitted preprocessing lives here, inside the pipeline: the imputer
    and scaler only ever see training folds."""
    return Pipeline([
        ("impute", SimpleImputer(strategy="median", add_indicator=True)),
        ("scale", StandardScaler()),
        ("model", LogisticRegression(C=0.05, max_iter=2000, random_state=SEED)),
    ])


MAKERS = {"xgboost": make_xgboost, "logistic": make_logistic}


# ---------------------------------------------------------------- metrics
def fit_platt(y: np.ndarray, raw: np.ndarray) -> tuple[float, float]:
    p = np.clip(raw, 1e-6, 1 - 1e-6)
    logit = np.log(p / (1 - p)).reshape(-1, 1)
    lr = LogisticRegression(C=1e6, max_iter=1000).fit(logit, y)
    return float(lr.coef_[0][0]), float(lr.intercept_[0])


def threshold_for_sensitivity(y: np.ndarray, p: np.ndarray, target: float) -> float:
    """Highest threshold whose sensitivity on these (inner) scores is
    still >= target.  Chosen before seeing any outer fold."""
    positives = np.sort(p[y == 1])
    k = int(np.floor((1 - target) * len(positives)))
    return float(positives[min(k, len(positives) - 1)])


def calibration_slope_intercept(y: np.ndarray, p: np.ndarray) -> tuple[float, float]:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    logit = np.log(p / (1 - p)).reshape(-1, 1)
    lr = LogisticRegression(C=1e6, max_iter=1000).fit(logit, y)
    return float(lr.coef_[0][0]), float(lr.intercept_[0])


def point_metrics(y, p, alert) -> dict:
    y, p, alert = np.asarray(y), np.asarray(p), np.asarray(alert, dtype=bool)
    tp = int((alert & (y == 1)).sum()); fp = int((alert & (y == 0)).sum())
    fn = int((~alert & (y == 1)).sum()); tn = int((~alert & (y == 0)).sum())
    slope, intercept = calibration_slope_intercept(y, p)
    return {
        "n": int(len(y)), "events": int(y.sum()), "prevalence": float(y.mean()),
        "auroc": float(roc_auc_score(y, p)),
        "auprc": float(average_precision_score(y, p)),
        "brier": float(brier_score_loss(y, p)),
        "mean_predicted": float(p.mean()),
        "calibration_slope": slope, "calibration_intercept": intercept,
        "alerts_per_100_patients": float(100 * alert.mean()),
        "sensitivity": tp / (tp + fn) if tp + fn else None,
        "specificity": tn / (tn + fp) if tn + fp else None,
        "ppv": tp / (tp + fp) if tp + fp else None,
        "npv": tn / (tn + fn) if tn + fn else None,
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
    }


def bootstrap_cis(y, scores: dict[str, np.ndarray], alert, rng) -> dict:
    """Patient-level bootstrap.  `scores` holds every score to compare on
    exactly these rows, so differences are paired."""
    y = np.asarray(y); alert = np.asarray(alert, dtype=bool)
    keys = list(scores)
    draws = {f"{k}_{m}": [] for k in keys for m in ("auroc", "auprc", "brier")}
    draws.update({m: [] for m in ("ppv", "sensitivity", "specificity", "alerts_per_100_patients")})
    for other in keys[1:]:
        draws[f"auroc_diff_{keys[0]}_minus_{other}"] = []
    n = len(y)
    for _ in range(N_BOOTSTRAP):
        idx = rng.integers(0, n, n)
        yb = y[idx]
        if yb.min() == yb.max():
            continue
        aurocs = {}
        for k in keys:
            pb = np.asarray(scores[k])[idx]
            aurocs[k] = roc_auc_score(yb, pb)
            draws[f"{k}_auroc"].append(aurocs[k])
            draws[f"{k}_auprc"].append(average_precision_score(yb, pb))
            draws[f"{k}_brier"].append(brier_score_loss(yb, np.clip(pb, 0, 1)))
        for other in keys[1:]:
            draws[f"auroc_diff_{keys[0]}_minus_{other}"].append(aurocs[keys[0]] - aurocs[other])
        ab = alert[idx]
        tp = (ab & (yb == 1)).sum(); fp = (ab & (yb == 0)).sum()
        fn = (~ab & (yb == 1)).sum(); tn = (~ab & (yb == 0)).sum()
        draws["ppv"].append(tp / (tp + fp) if tp + fp else np.nan)
        draws["sensitivity"].append(tp / (tp + fn) if tp + fn else np.nan)
        draws["specificity"].append(tn / (tn + fp) if tn + fp else np.nan)
        draws["alerts_per_100_patients"].append(100 * ab.mean())
    return {k: [float(np.nanpercentile(v, 2.5)), float(np.nanpercentile(v, 97.5))]
            for k, v in draws.items()}


def calibration_curve(y, p, bins=5) -> list[dict]:
    """Quintiles of predicted risk -- deciles would hold ~15 deaths each
    at best and single digits at the bottom."""
    order = np.argsort(p)
    out = []
    for chunk in np.array_split(order, bins):
        out.append({"n": int(len(chunk)), "events": int(np.asarray(y)[chunk].sum()),
                    "mean_predicted": float(np.asarray(p)[chunk].mean()),
                    "observed": float(np.asarray(y)[chunk].mean())})
    return out


# ---------------------------------------------------------------- fitting
def inner_oof(make, X, y, seed) -> np.ndarray:
    scores = np.full(len(y), np.nan)
    skf = StratifiedKFold(5, shuffle=True, random_state=seed)
    for tr, te in skf.split(X, y):
        model = make().fit(X.iloc[tr], y[tr])
        scores[te] = model.predict_proba(X.iloc[te])[:, 1]
    return scores


def fit_recipe(make, X, y, seed):
    """Calibrator + threshold from inner out-of-fold scores, then the base
    model refit on everything it is allowed to see."""
    oof = inner_oof(make, X, y, seed)
    coef, intercept = fit_platt(y, oof)
    threshold = threshold_for_sensitivity(y, apply_platt(oof, coef, intercept),
                                          TARGET_SENSITIVITY)
    model = make().fit(X, y)
    return model, coef, intercept, threshold, oof


def nested_cv(X, y, seed=SEED) -> dict:
    """Outer 5-fold; each fold gets its own calibrator and threshold,
    fitted without it.  Returns calibrated out-of-fold scores per model
    plus the XGBoost alert flags (fold-specific thresholds)."""
    result = {name: np.full(len(y), np.nan) for name in MAKERS}
    raw_xgb = np.full(len(y), np.nan)
    alert = np.zeros(len(y), dtype=bool)
    thresholds, fold_rows = [], []
    skf = StratifiedKFold(5, shuffle=True, random_state=seed)
    for fold, (tr, te) in enumerate(skf.split(X, y)):
        fold_rows.append({"fold": fold, "n_train": int(len(tr)), "n_test": int(len(te)),
                          "events_train": int(y[tr].sum()), "events_test": int(y[te].sum())})
        for name, make in MAKERS.items():
            model, coef, intercept, thr, _ = fit_recipe(
                make, X.iloc[tr].reset_index(drop=True), y[tr], seed + fold)
            raw = model.predict_proba(X.iloc[te])[:, 1]
            result[name][te] = apply_platt(raw, coef, intercept)
            if name == "xgboost":
                raw_xgb[te] = raw
                thresholds.append(thr)
                alert[te] = result[name][te] >= thr
    return {"scores": result, "raw_xgboost": raw_xgb, "alert": alert,
            "fold_thresholds": thresholds, "folds": fold_rows}


def evaluate(name, y, cv, baselines: dict[str, pd.Series], rng) -> dict:
    scores = {"xgboost": cv["scores"]["xgboost"], "logistic": cv["scores"]["logistic"]}
    report = {
        "xgboost": point_metrics(y, scores["xgboost"], cv["alert"]),
        "logistic": point_metrics(y, scores["logistic"], cv["alert"]),
        "xgboost_uncalibrated_brier": float(brier_score_loss(y, cv["raw_xgboost"])),
        "xgboost_uncalibrated_mean_predicted": float(cv["raw_xgboost"].mean()),
        "calibration_curve_quintiles": calibration_curve(y, scores["xgboost"]),
        "fold_thresholds": cv["fold_thresholds"], "folds": cv["folds"],
        "bootstrap_95ci_all_patients": bootstrap_cis(y, scores, cv["alert"], rng),
        "same_sample_baselines": {},
    }
    # APACHE is missing for a sixth of the cohort, so the only fair
    # comparison restricts every score to the rows that have it.
    for bname, series in baselines.items():
        mask = series.notna().to_numpy()
        sub = {"xgboost": scores["xgboost"][mask], "logistic": scores["logistic"][mask],
               bname: series.to_numpy(float)[mask]}
        entry = {"n": int(mask.sum()), "events": int(y[mask].sum()),
                 "excluded_missing_baseline": int((~mask).sum()),
                 "bootstrap_95ci": bootstrap_cis(y[mask], sub, cv["alert"][mask], rng)}
        for k, v in sub.items():
            entry[k] = {"auroc": float(roc_auc_score(y[mask], v)),
                        "auprc": float(average_precision_score(y[mask], v))}
            if k != "apachescore":  # a score, not a probability: no Brier
                entry[k]["brier"] = float(brier_score_loss(y[mask], np.clip(v, 0, 1)))
        report["same_sample_baselines"][bname] = entry
    return report


# ---------------------------------------------------------------- cohorts
def build_cohorts(df: pd.DataFrame, features: list[str]) -> tuple[dict, dict]:
    audit: dict = {"rows_in_csv": int(len(df)), "columns": int(df.shape[1])}
    still_here = (df.unitdischargeoffset > T_PREDICT) & (df.hospitaldischargeoffset > T_PREDICT)
    audit["excluded_not_in_icu_or_not_alive_at_t360"] = int((~still_here).sum())
    audit["excluded_detail"] = (
        "1 patient discharged alive at exactly 360 min; 1 patient whose hospital "
        "discharge (death) is recorded at 328 min, i.e. before the prediction time, "
        "although the unit discharge says 406.  Both are unscoreable at t=360.")
    base = df[still_here].reset_index(drop=True)

    det = base.det_event_offset
    eligible = ~(det <= T_PREDICT)          # NaN (never had the event) stays in
    windows = {}
    for hours in (6, 12, 24, 48, 72):
        end = T_PREDICT + hours * 60
        event = eligible & (det > T_PREDICT) & (det <= end)
        left = eligible & ~event & (base.unitdischargeoffset <= end)
        windows[f"{hours}h"] = {
            "events": int(event.sum()),
            "left_icu_without_event_before_window_end": int(left.sum()),
            "of_those_died_in_hospital": int((left & (base.y_mortality == 1)).sum()),
            "still_in_icu_event_free_at_window_end": int((eligible & ~event & ~left).sum())}
    windows["rest_of_icu_stay"] = {"events": int((eligible & (det > T_PREDICT)).sum())}
    audit["deterioration"] = {
        "events_in_csv": int((df.y_deterioration == 1).sum()),
        "already_at_or_before_t360": int((df.det_event_offset <= T_PREDICT).sum()),
        "eligible_at_t360": int(eligible.sum()),
        "on_vasopressor_or_ventilation_in_first_6h": int(
            ((df.vasopressor_6h == 1) | (df.ventilation_6h == 1)).sum()),
        "prevalent_but_flags_say_no": int(((df.det_event_offset <= T_PREDICT)
                                           & (df.vasopressor_6h == 0)
                                           & (df.ventilation_6h == 0)).sum()),
        "windows_after_t360": windows,
        "chosen": "24h: 61 events.  12h holds 46, too few to calibrate and "
                  "threshold honestly; 48h adds only 8 events while most of the 1,360 "
                  "eligible patients have left the unit, so the label becomes "
                  "mostly length of stay.",
    }
    audit["severe_not_trained"] = {
        "stored_y_severe_positive": int(df.y_severe.sum()),
        "notebook_redefinition_apache50_or_lactate4": int(
            ((df.apachescore >= 50) | (df.lactate_max > 4)).sum()),
        "apache_ge_50": int((df.apachescore >= 50).sum()),
        "lactate_max_gt_4_in_first_6h": int((df.lactate_max > 4).sum()),
        "decision": "dropped as a prediction target; show APACHE itself if a "
                    "severity number is needed, labelled as a 24-hour score."}
    audit["missingness_percent"] = {
        c: round(float(100 * df[c].isna().mean()), 1)
        for c in ("temperature_mean", "lactate_mean", "ph_mean", "pao2_mean",
                  "inr_mean", "ptt_mean", "creatinine_mean", "wbc_mean",
                  "platelets_mean", "gcs_mean", "apachescore", "predictedicumortality")}
    audit["apache_missing"] = {"apachescore": int(df.apachescore.isna().sum()),
                               "predictedicumortality": int(df.predictedicumortality.isna().sum())}
    audit["news2_sofa_not_computed"] = (
        "NEWS2 needs temperature (93.2% missing), consciousness (only GCS, 48.8% "
        "missing, and sedated ventilated patients score low for the wrong reason) "
        "and supplemental-oxygen status (absent); it would also be a score of "
        "6-hour means, not of a set of observations.  SOFA needs FiO2 and "
        "bilirubin, neither in the cohort, plus platelets (70.2% missing).  A "
        "score built by imputing most of its components is not NEWS2 or SOFA, so "
        "neither is reported.  The baselines are APACHE IV, its predicted "
        "mortality, and regularised logistic regression.")

    det_frame = base[eligible].reset_index(drop=True)
    det_y = ((det_frame.det_event_offset > T_PREDICT)
             & (det_frame.det_event_offset <= DET_WINDOW_END)).to_numpy(int)
    cohorts = {
        "mortality": {
            "frame": base, "y": base.y_mortality.to_numpy(int),
            "features": features,
            "definition": "in-hospital death (hospitaldischargestatus == Expired), "
                          "predicted at t=360 min from first-6-hour aggregates, "
                          "patients still in the ICU and alive at t",
            "baselines": {"predictedicumortality": base.predictedicumortality,
                          "apachescore": base.apachescore},
        },
        "deterioration_24h": {
            "frame": det_frame, "y": det_y,
            "features": [f for f in features if f not in DET_EXTRA_EXCLUDED],
            "definition": "new vasopressor or invasive ventilation starting in "
                          "(360, 1800] min, among patients with no such event at or "
                          "before t=360.  Discharge or death without the event in "
                          "the window is a competing event counted as no event: the "
                          "estimand is cumulative incidence in this ICU stay.",
            "baselines": {"apachescore": det_frame.apachescore},
        },
    }
    return cohorts, audit


def main() -> None:
    df = pd.read_csv(DATA)
    features = [c for c in df.columns if c not in EXCLUDED]
    assert set(features) | set(EXCLUDED) == set(df.columns), "column partition broken"
    assert not (set(features) & set(EXCLUDED))
    cohorts, audit = build_cohorts(df, features)
    OUT.mkdir(exist_ok=True)
    rng = np.random.default_rng(SEED)
    manifest = {
        "generated_by": "training/train.py",
        "data": {"file": DATA.name,
                 "sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(), **audit},
        "prediction_time_minutes": T_PREDICT,
        "design": {
            "evaluation": "nested stratified 5-fold CV; inner 5-fold out-of-fold "
                          "scores fit the Platt calibrator and the threshold",
            "threshold_rule": f"highest threshold reaching {TARGET_SENSITIVITY:.0%} "
                              "sensitivity on inner out-of-fold scores, fixed in advance",
            "hyperparameters": "fixed in advance, no tuning loop (145/61 events)",
            "xgboost": make_xgboost().named_steps["model"].get_params(),
            "logistic": "median impute + missing indicators -> scale -> L2 C=0.05",
            "bootstrap": f"{N_BOOTSTRAP} patient-level resamples of out-of-fold "
                         "predictions; excludes refitting variance, so intervals "
                         "are slightly optimistic",
            "seed": SEED,
            "not_possible": "temporal or hospital-level validation (no hospital id, "
                            "no calendar time); external validation",
        },
        "excluded_columns": EXCLUDED,
        "old_artifacts_for_comparison": OLD_METRICS,
        "environment": {"python": platform.python_version(),
                        "scikit_learn": sklearn.__version__,
                        "xgboost": xgboost.__version__, "numpy": np.__version__,
                        "pandas": pd.__version__},
        "limits": [
            "eICU-CRD Demo sample, US ICUs 2014-2015; not validated anywhere else, "
            "and not a clinical device.",
            "The cohort extraction script is lost.  That the aggregates really cover "
            "only the first 6 hours cannot be proved from this repository; the "
            "missingness pattern is consistent with it, which is weaker evidence.",
            "Labs are mostly absent (lactate 85%, blood gases ~79%, creatinine 63%), "
            "so the models learn largely from vitals, GCS, organ support, and which "
            "tests were ordered.  Ordering patterns are local practice, not biology.",
            "Deterioration is a treatment decision (starting a drug or a ventilator), "
            "shaped by staffing and local thresholds, and the two components are "
            "pooled only because 61 events cannot support splitting them.",
            "Random folds flatter performance compared with a new hospital or a "
            "later year.  Expect worse numbers prospectively.",
            "Comorbidities were excluded for unverifiable timing; a rebuilt "
            "extraction that timestamps them would probably help mortality a little.",
        ],
        "targets": {},
    }

    for name, cohort in cohorts.items():
        X = prepare_features(cohort["frame"], cohort["features"])
        y = cohort["y"]
        print(f"\n== {name}: n={len(y)} events={y.sum()} features={X.shape[1]}")
        cv = nested_cv(X, y)
        report = evaluate(name, y, cv, cohort["baselines"], rng)
        # shipped models: same recipe, all eligible patients
        shipped = {}
        for model_name, make in MAKERS.items():
            model, coef, intercept, thr, _ = fit_recipe(make, X, y, SEED)
            suffix = "" if model_name == "xgboost" else "_logistic"
            path = OUT / f"{name}{suffix}_pipeline.pkl"
            with open(path, "wb") as fh:
                pickle.dump(model, fh)
            shipped[model_name] = {"pipeline": path.name, "platt_coef": coef,
                                   "platt_intercept": intercept, "threshold": thr}
            if model_name == "xgboost":
                imp = model.named_steps["model"].feature_importances_
                order = np.argsort(imp)[::-1][:20]
                shipped[model_name]["top_features_gain_share"] = {
                    cohort["features"][i]: float(imp[i]) for i in order if imp[i] > 0}
        contract = {
            "target": name, "definition": cohort["definition"],
            "prediction_time_minutes": T_PREDICT,
            "features": cohort["features"], "n_features": len(cohort["features"]),
            "models": shipped, "primary_model": "xgboost",
            "threshold_rule": manifest["design"]["threshold_rule"],
            "training_n": int(len(y)), "training_events": int(y.sum()),
            "prevalence": float(y.mean()),
            "eligibility": ("still in ICU and alive at t=360" if name == "mortality"
                            else "still in ICU and alive at t=360 AND no vasopressor "
                                 "or invasive ventilation started at or before t=360; "
                                 "do not score patients already on organ support"),
            "input": "first-6-hour aggregates with these exact column names; missing "
                     "values as NaN, never invented defaults",
            "output": "calibrated probability in [0,1] via training/predict.py",
        }
        (OUT / f"{name}.json").write_text(json.dumps(contract, indent=2) + "\n")
        pd.DataFrame({"y": y, "xgboost_calibrated": cv["scores"]["xgboost"],
                      "logistic_calibrated": cv["scores"]["logistic"],
                      "alert_at_fold_threshold": cv["alert"].astype(int)}
                     ).to_csv(OUT / f"{name}_oof_predictions.csv", index=False)
        manifest["targets"][name] = {**contract, "evaluation": report}
        m = report["xgboost"]
        print(f"   XGB  AUROC {m['auroc']:.3f} AUPRC {m['auprc']:.3f} Brier {m['brier']:.4f} "
              f"slope {m['calibration_slope']:.2f} alerts/100 {m['alerts_per_100_patients']:.1f} "
              f"PPV {m['ppv']:.3f} sens {m['sensitivity']:.3f}")
        lg = report["logistic"]
        print(f"   LR   AUROC {lg['auroc']:.3f} AUPRC {lg['auprc']:.3f} Brier {lg['brier']:.4f}")
        for bname, entry in report["same_sample_baselines"].items():
            print(f"   same rows as {bname} (n={entry['n']}, events={entry['events']}): "
                  f"XGB {entry['xgboost']['auroc']:.3f} vs {bname} {entry[bname]['auroc']:.3f}")

    (OUT / "manifest.json").write_text(
        json.dumps(manifest, indent=2, default=str) + "\n")
    (OUT / "REPORT.md").write_text(render_report(manifest))
    print(f"\nwrote {OUT}/manifest.json, REPORT.md, per-target contracts and pipelines")


def ci(entry: dict, key: str) -> str:
    lo, hi = entry[key]
    return f"[{lo:.3f}, {hi:.3f}]"


def render_report(man: dict) -> str:
    lines = ["# ICU Guard v2 models — honest retraining report", "",
             "Generated by `training/train.py`; every number below is in "
             "`manifest.json`. Prediction time t = 360 minutes, first-6-hour "
             "features only, APACHE IV as a baseline and never as a feature, "
             "nested 5-fold cross-validation with Platt calibration fitted on "
             "inner out-of-fold scores, 2,000-resample patient bootstrap.", ""]
    for name, t in man["targets"].items():
        ev, m, lg = t["evaluation"], t["evaluation"]["xgboost"], t["evaluation"]["logistic"]
        cis = ev["bootstrap_95ci_all_patients"]
        lines += [f"## {name}", "", t["definition"], "",
                  f"n = {t['training_n']}, events = {t['training_events']} "
                  f"({t['prevalence']:.1%}), features = {t['n_features']}.", "",
                  "| model | AUROC (95% CI) | AUPRC (95% CI) | Brier |",
                  "|---|---|---|---|",
                  f"| XGBoost, calibrated | {m['auroc']:.3f} {ci(cis,'xgboost_auroc')} | "
                  f"{m['auprc']:.3f} {ci(cis,'xgboost_auprc')} | {m['brier']:.4f} |",
                  f"| Logistic regression | {lg['auroc']:.3f} {ci(cis,'logistic_auroc')} | "
                  f"{lg['auprc']:.3f} {ci(cis,'logistic_auprc')} | {lg['brier']:.4f} |", ""]
        for bname, e in ev["same_sample_baselines"].items():
            b = e["bootstrap_95ci"]
            lines += [f"**Same rows as {bname}** (n = {e['n']}, events = {e['events']}, "
                      f"{e['excluded_missing_baseline']} excluded for missing APACHE; "
                      "APACHE IV has seen the first 24 hours, this model 6): "
                      f"XGBoost AUROC {e['xgboost']['auroc']:.3f} {ci(b,'xgboost_auroc')}, "
                      f"AUPRC {e['xgboost']['auprc']:.3f}; {bname} AUROC "
                      f"{e[bname]['auroc']:.3f} {ci(b, bname + '_auroc')}, AUPRC "
                      f"{e[bname]['auprc']:.3f}. Paired difference (XGBoost − {bname}) "
                      f"95% CI {ci(b, 'auroc_diff_xgboost_minus_' + bname)}.", ""]
        c = m["confusion"]
        lines += [f"Calibration: slope {m['calibration_slope']:.2f}, intercept "
                  f"{m['calibration_intercept']:.2f}, mean predicted "
                  f"{m['mean_predicted']:.3f} vs observed {m['prevalence']:.3f} "
                  f"(uncalibrated mean {ev['xgboost_uncalibrated_mean_predicted']:.3f}, "
                  f"Brier {ev['xgboost_uncalibrated_brier']:.4f}).", "",
                  f"At the pre-specified 80%-sensitivity threshold (fold thresholds "
                  f"{min(ev['fold_thresholds']):.3f}–{max(ev['fold_thresholds']):.3f}, "
                  f"shipped {t['models']['xgboost']['threshold']:.3f}): "
                  f"{m['alerts_per_100_patients']:.1f} alerts per 100 patients, "
                  f"sensitivity {m['sensitivity']:.3f}, specificity "
                  f"{m['specificity']:.3f}, PPV {m['ppv']:.3f} {ci(cis,'ppv')}, "
                  f"NPV {m['npv'] if m['npv'] is None else round(m['npv'],3)} (TP {c['tp']}, FP {c['fp']}, FN {c['fn']}, "
                  f"TN {c['tn']}).", "",
                  "| risk quintile | n | events | mean predicted | observed |",
                  "|---|---:|---:|---:|---:|"]
        for i, q in enumerate(ev["calibration_curve_quintiles"], 1):
            lines.append(f"| {i} | {q['n']} | {q['events']} | {q['mean_predicted']:.3f} "
                         f"| {q['observed']:.3f} |")
        lines.append("")
    d = man["data"]["deterioration"]
    lines += ["## What happened to the other two targets", "",
              f"Deterioration: {d['already_at_or_before_t360']} of "
              f"{d['events_in_csv']} recorded events started at or before t = 360, so "
              f"only {d['eligible_at_t360']} patients were still at risk. Events after "
              "t: " + ", ".join(f"{k} {v['events']}" for k, v in d["windows_after_t360"].items())
              + ". " + d["chosen"], "",
              "Severe: not trained. " + man["data"]["severe_not_trained"]["decision"]
              + f" Stored label {man['data']['severe_not_trained']['stored_y_severe_positive']} "
              f"positive, notebook redefinition "
              f"{man['data']['severe_not_trained']['notebook_redefinition_apache50_or_lactate4']}, "
              "of which APACHE ≥ 50 supplies nearly all.", "",
              man["data"]["news2_sofa_not_computed"], "",
              "## Old artifacts vs these", "",
              "| target | old AUROC (single split, n=342) | new AUROC (nested CV) | why they differ |",
              "|---|---|---|---|"]
    new = {k: v["evaluation"]["xgboost"]["auroc"] for k, v in man["targets"].items()}
    lines += [f"| mortality | {OLD_METRICS['mortality']['auroc']:.3f} | {new['mortality']:.3f} "
              f"| {OLD_METRICS['mortality']['note']} |",
              f"| deterioration | {OLD_METRICS['deterioration']['auroc']:.3f} | "
              f"{new['deterioration_24h']:.3f} (24 h incident event, different question) "
              f"| {OLD_METRICS['deterioration']['note']} |",
              f"| severe | {OLD_METRICS['severe']['auroc']:.3f} | not trained "
              f"| {OLD_METRICS['severe']['note']} |", "",
              "The old and new numbers are not two measurements of one thing. The old "
              "deterioration score mostly recognised patients already on a ventilator "
              "or vasopressor; the new one has to see it coming. Lower is what honesty "
              "costs here, and it is also the only version that survives a question.", "",
              "## Limits", ""] + [f"- {x}" for x in man["limits"]] + [""]
    return "\n".join(lines)


if __name__ == "__main__":
    main()
