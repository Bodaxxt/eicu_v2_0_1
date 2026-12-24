#!/usr/bin/env python3
"""Derive ML tier floors from out-of-fold predictions, never from the tier mix.

Rules fixed before any cohort distribution was measured with the v2 models:

* mortality MODERATE = the shipped alert threshold (pre-specified
  80%-sensitivity rule on inner out-of-fold scores, manifest.json). A
  screening floor should catch most deaths; the tier it sets is only
  MODERATE, so the ~34 alerts/100 it costs do not page anyone.
* mortality HIGH / CRITICAL = smallest OOF threshold reaching 90% / 95%
  specificity. Escalating a tier on a probability alone needs the false-
  positive rate stated, and specificity states it directly.
* deterioration_24h is exploratory (61 events; PPV never exceeds ~0.16 at
  any useful threshold, and its 80%-sensitivity threshold alerts on
  49/100 patients). It therefore cannot set CRITICAL at all, and it only
  moves the tier at 80% specificity (MODERATE) / 90% (HIGH). Immediate
  danger is the rule layer's job, not this model's.

DECISION NEEDED (Abdallah / clinical supervisor): the specificity rungs and
the deterioration cap are judgement calls, documented here rather than
hidden in tuned numbers. Nobody has validated any of this prospectively.

Writes model_artifacts_v2/tier_thresholds.json, which severity_agent/config.py
reads at import time, so the numbers in the code cannot drift from this file.
"""
from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "model_artifacts_v2"

def stats(p, y, thr):
    a = p >= thr
    tp = int((a & (y == 1)).sum()); fp = int((a & (y == 0)).sum())
    fn = int((~a & (y == 1)).sum()); tn = int((~a & (y == 0)).sum())
    return {"threshold": float(thr), "alerts_per_100": round(100*float(a.mean()),1),
            "sensitivity": round(tp/(tp+fn),3), "specificity": round(tn/(tn+fp),3),
            "ppv": round(tp/(tp+fp),3) if tp+fp else None,
            "npv": round(tn/(tn+fn),3), "tp":tp,"fp":fp,"fn":fn,"tn":tn}

def smallest_at_specificity(p, y, target):
    # Candidates are observed scores; pick the smallest whose specificity
    # (score < thr among non-events) reaches the target.
    for thr in np.sort(np.unique(p)):
        if float((p[y==0] < thr).mean()) >= target:
            return float(thr)
    return float(np.max(p))

def main():
    manifest = json.loads((ART/"manifest.json").read_text())
    out = {"generated_by": "training/derive_tier_thresholds.py",
           "source": "*_oof_predictions.csv (nested 5-fold, calibrated) + manifest shipped thresholds",
           "note": "OOF operating points describe models trained on 80% of the data; the shipped models saw everyone, so in-cohort scores are slightly more extreme and the dashboard tier mix is not a validation.",
           "targets": {}}
    plan = {"mortality": {"moderate": ("shipped", None), "high": ("specificity", .90),
                          "critical": ("specificity", .95)},
            "deterioration": {"moderate": ("specificity", .80), "high": ("specificity", .90)}}
    files = {"mortality": "mortality", "deterioration": "deterioration_24h"}
    for key, rungs in plan.items():
        art = files[key]
        d = pd.read_csv(ART/f"{art}_oof_predictions.csv")
        p, y = d.xgboost_calibrated.values, d.y.values
        shipped = manifest["targets"][art]["models"]["xgboost"]["threshold"]
        entry = {"artifact": art, "n_oof": int(len(d)), "events": int(y.sum()),
                 "shipped_80pct_sensitivity_threshold": stats(p,y,shipped), "rungs": {}}
        for rung,(kind,val) in rungs.items():
            thr = shipped if kind=="shipped" else smallest_at_specificity(p,y,val)
            s = stats(p,y,thr)
            s["rule"] = ("shipped pre-specified 80%-sensitivity threshold" if kind=="shipped"
                         else f"smallest OOF threshold with specificity >= {val:.2f}")
            entry["rungs"][rung] = s
        out["targets"][key] = entry
    out["targets"]["deterioration"]["critical"] = "none by design: exploratory model, 61 events, PPV <= ~0.16; CRITICAL comes from mortality at 95% specificity or from the rules"
    (ART/"tier_thresholds.json").write_text(json.dumps(out, indent=2)+"\n")
    print(json.dumps(out, indent=2))

if __name__ == "__main__":
    main()
