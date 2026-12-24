"""
Data-quality layer for the rule engine (phase 2, 2026-12-18)
=============================================================
Everything the detectors, patterns, red flags and arbitration see passes
through :func:`clean_for_rules` first. The layer does four things, and it
records every change it makes instead of fixing data in silence:

1. **Canonical names.** The cohort CSV calls respiratory rate
   ``respiration_*`` while the detectors used to look for ``resprate_*``,
   so respiratory rate never reached a real patient. Known aliases from
   the simulator / HL7 path are mapped onto the cohort names when the
   canonical key is absent.
2. **Explicit units.** ``UNITS`` states the unit every threshold in
   ``config.py`` assumes. Temperature is the one field where the cohort
   provably mixes units (three patients carry 90.5-98.8, i.e. Fahrenheit
   in a Celsius column), so values in the Fahrenheit range are converted
   and flagged. No other conversion is guessed: a glucose of 5 might be
   mmol/L, but inventing that conversion would be worse than flagging it.
3. **Plausibility bounds.** Values outside ``PLAUSIBLE`` become missing
   (``None``), never clamped. The bounds are deliberately wide -- they
   exist to remove what cannot be a living patient or a working sensor
   (MAP -41, SaO2 0, respiratory rate 154, urine 25 L in six hours), not
   to trim inconvenient extremes. They follow the spirit of the eICU /
   MIMIC cleaning ranges used by Pollard et al. and the MIT-LCP code, and
   each field carries its reasoning below. A value inside the bounds can
   still be an artifact; aggregates over six hours cannot prove
   persistence, and that limit is stated in the phase-2 notes rather
   than hidden here.
4. **Unrecorded is not zero.** For every vital sign and laboratory field
   here, 0 is outside the plausibility bounds, because a heart rate,
   pH, creatinine or platelet count of 0 is not a measurement. Urine is
   the special case, because 0 mL *can* be real: the cohort already
   carries ``urine_missing``, and all 914 patients flagged missing have
   ``total_urine_6h == 0``. The old renal detector never read that flag
   and called them anuric. Now a flagged-unrecorded urine output is
   missing, while the 18 patients with a recorded 0 keep it.

Scope: rules only. The v2 models get their own deterministic preparation
inside training/predict.py, exactly as training applied it, so neither
layer cleans the other layer's inputs. ``o2_reserve`` is dropped from the rule inputs entirely: in the
CSV it equals ``sao2_mean - sao2_min`` exactly, so a *small* value means
stable oxygenation, while the old detector treated ``< 20`` as depleted
reserve and graded 95% of the cohort as moderate respiratory failure.
"""

from typing import Any, Dict, List, Tuple
import math

# Bump this whenever rule thresholds, bounds or arbitration change.
# The dashboard cache key includes it, so a rule change can no longer
# leave stale tiers on screen.
RULES_VERSION = "v2-models-2026-12-18.1"

UNITS: Dict[str, str] = {
    "heartrate": "bpm", "respiration": "breaths/min", "sao2": "% (pulse oximetry)",
    "temperature": "degC", "sbp": "mmHg", "dbp": "mmHg", "meanbp": "mmHg",
    "gcs": "points (3-15)", "glucose": "mg/dL", "creatinine": "mg/dL",
    "bun": "mg/dL", "wbc": "x10^9/L", "platelets": "x10^9/L",
    "hemoglobin": "g/dL", "sodium": "mmol/L", "potassium": "mmol/L",
    "ph": "pH units", "pao2": "mmHg", "paco2": "mmHg", "lactate": "mmol/L",
    "inr": "ratio", "ptt": "seconds", "bilirubin": "mg/dL", "albumin": "g/dL",
    "bmi": "kg/m^2", "urine_rate_ml_kg_h": "mL/kg/h", "total_urine_6h": "mL per 6 h",
    "shock_index": "ratio (HR/SBP)", "pulse_pressure": "mmHg",
}

# Wide "cannot be real" bounds, applied to _min/_mean/_max (not _std).
PLAUSIBLE: Dict[str, Tuple[float, float]] = {
    "heartrate": (20, 250),      # 0 = lead off; >250 is not a sustained adult rate
    "respiration": (4, 80),      # 0-3 over a window = sensor off; cohort max was 154
    "sao2": (50, 100),           # pulse oximeters do not read reliably below ~50%
    "temperature": (30, 45),     # after F->C conversion; 16.8 in the cohort is ambient
    "sbp": (30, 300), "dbp": (10, 200), "meanbp": (20, 200),
    "gcs": (3, 15),
    "glucose": (10, 2000), "creatinine": (0.1, 25), "bun": (1, 300),
    "wbc": (0.05, 600),          # leukemia can be genuinely extreme; keep it wide
    "platelets": (1, 2000), "hemoglobin": (2, 25),
    "sodium": (90, 180), "potassium": (1.5, 10),
    "ph": (6.5, 8.0), "pao2": (20, 700), "paco2": (5, 150),
    "lactate": (0.1, 40), "inr": (0.5, 15), "ptt": (10, 300),
    "bilirubin": (0.1, 60), "albumin": (0.5, 6.5),
    "bmi": (10, 100), "admissionweight": (20, 400), "admissionheight": (100, 230),
    "urine_rate_ml_kg_h": (0, 20), "total_urine_6h": (0, 10000),
    "shock_index": (0.1, 4.0),   # derived; 6.34 in the cohort came from an artifact SBP
    "pulse_pressure": (5, 150),  # negative pulse pressure is a recording error
    "bun_creatinine_ratio": (0.5, 200), "map_sbp_ratio": (0.2, 1.2),
}

# Simulator / HL7 / hand-written names -> cohort column names.
ALIASES: Dict[str, str] = {
    "resprate_max": "respiration_max", "resprate_min": "respiration_min",
    "resprate_mean": "respiration_mean", "resprate_std": "respiration_std",
    "respiration_rate": "respiration_mean", "resprate": "respiration_mean",
    "o2sat": "sao2_mean", "spo2_mean": "sao2_mean", "spo2_min": "sao2_min",
    "spo2_max": "sao2_max", "spo2": "sao2_mean",
    "systemicmean": "meanbp_mean", "systemicmean_mean": "meanbp_mean",
    "systemicmean_min": "meanbp_min", "systolicbp": "sbp_mean",
    "systolicbp_max": "sbp_max", "systolicbp_min": "sbp_min",
    "diastolicbp": "dbp_mean", "gcstotal": "gcs_min",
    "shock_index_max": "shock_index", "total_bilirubin": "bilirubin_max",
    # Bare names used by hand-written demo/test dicts: treat as the mean,
    # except where a single bedside reading is the value a detector grades.
    "heartrate": "heartrate_mean", "meanbp": "meanbp_mean", "sbp": "sbp_mean",
    "dbp": "dbp_mean", "sao2": "sao2_mean", "temperature": "temperature_mean",
    "creatinine": "creatinine_max", "bun": "bun_max", "wbc": "wbc_max",
    "lactate": "lactate_max", "platelets": "platelets_min",
    "glucose": "glucose_mean", "hemoglobin": "hemoglobin_min",
    "sodium": "sodium_mean", "potassium": "potassium_mean", "ph": "ph_min",
    "pao2": "pao2_min", "paco2": "paco2_max", "inr": "inr_max", "ptt": "ptt_max",
    "bilirubin": "bilirubin_max", "albumin": "albumin_min", "gcs": "gcs_min",
}


def _num(v: Any):
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _base(key: str) -> str:
    for suf in ("_min", "_max", "_mean"):
        if key.endswith(suf) and key[: -len(suf)] in PLAUSIBLE:
            return key[: -len(suf)]
    return key


def clean_for_rules(raw: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Return (cleaned copy, flags). The caller's dict is never mutated."""
    out = dict(raw)
    flags: List[str] = []

    for alias, canonical in ALIASES.items():
        if _num(out.get(canonical)) is None and _num(out.get(alias)) is not None:
            out[canonical] = out[alias]
            flags.append(f"name: {alias} -> {canonical}")

    # o2_reserve is sao2_mean - sao2_min in this cohort, i.e. the opposite
    # of what its name and the old threshold assumed. Rules must not see it.
    if _num(out.get("o2_reserve")) is not None:
        out["o2_reserve"] = None
        flags.append("dropped: o2_reserve (= sao2_mean - sao2_min; not an oxygen reserve)")

    # Temperature: Fahrenheit values sitting in a Celsius column.
    for k in ("temperature_min", "temperature_mean", "temperature_max"):
        v = _num(out.get(k))
        if v is not None and 80.0 <= v <= 115.0:
            out[k] = round((v - 32.0) * 5.0 / 9.0, 2)
            flags.append(f"unit: {k} {v} read as Fahrenheit -> {out[k]} degC")

    # Unrecorded urine is missing, not anuria. A recorded 0 stays 0.
    if _num(out.get("urine_missing")) == 1:
        if _num(out.get("total_urine_6h")) is not None or _num(out.get("urine_rate_ml_kg_h")) is not None:
            flags.append("missing: urine output not recorded (urine_missing=1), 0 mL not treated as anuria")
        out["total_urine_6h"] = None
        out["urine_rate_ml_kg_h"] = None

    for k in list(out):
        if k.endswith(("_std", "_missing")):
            continue
        base = _base(k)
        if base not in PLAUSIBLE:
            continue
        v = _num(out.get(k))
        if v is None:
            continue
        lo, hi = PLAUSIBLE[base]
        if not (lo <= v <= hi):
            out[k] = None
            flags.append(f"implausible: {k}={v:g} {UNITS.get(base, '')} outside [{lo:g}, {hi:g}] -> missing")

    # The simulator and HL7 path report a norepinephrine infusion rate
    # rather than the cohort's vasopressor flag, so a patient in septic
    # shock on pressors arrived at the rules looking unsupported.
    norepi = _num(out.get("norepinephrine_max")) or _num(out.get("norepinephrine"))
    if norepi and _num(out.get("vasopressor_6h")) is None:
        out["vasopressor_6h"] = 1
        flags.append(f"name: norepinephrine infusion ({norepi:g}) -> vasopressor_6h=1")

    # A derived shock index built from an artifact blood pressure is not
    # evidence. If both pressure inputs are gone, the ratio goes too.
    if _num(out.get("sbp_min")) is None and _num(out.get("sbp_mean")) is None \
            and _num(out.get("shock_index")) is not None:
        out["shock_index"] = None
        flags.append("dropped: shock_index without a plausible SBP")
    return out, flags
