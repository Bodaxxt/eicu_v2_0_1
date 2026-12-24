#!/usr/bin/env python3
"""Rewrite the model numbers in README.md from the artifacts themselves.

Every performance figure comes from model_artifacts_v2/manifest.json, every
tier rung from tier_thresholds.json, and the distribution from
tier_distribution.json. Nothing here is typed from memory, because the old
README's AUROCs did not even match its own artifacts.
"""
from __future__ import annotations
import json, re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; A=ROOT/"model_artifacts_v2"
man=json.loads((A/"manifest.json").read_text())
thr=json.loads((A/"tier_thresholds.json").read_text())
dist=json.loads((A/"tier_distribution.json").read_text())
m=man["targets"]["mortality"]; d=man["targets"]["deterioration_24h"]
me, de = m["evaluation"], d["evaluation"]
mc=me["bootstrap_95ci_all_patients"]; dc=de["bootstrap_95ci_all_patients"]
same=me["same_sample_baselines"]["predictedicumortality"]
def ci(x): return f"[{x[0]:.3f}, {x[1]:.3f}]"
def rungs(k):
    return "; ".join(f"{r.upper()} {v['threshold']:.3f} ({v['alerts_per_100']:.1f} alerts/100, "
                     f"sensitivity {v['sensitivity']:.2f}, specificity {v['specificity']:.2f}, PPV {v['ppv']:.2f})"
                     for r,v in thr["targets"][k]["rungs"].items())
v2=dist["v2_models"]; old=dist["after_phase2_old_models"]; ml=dist["v2_ml_layer_alone"]
block=f'''## The models, and what they scored

Two calibrated XGBoost models stand at hour 6 (`training/train.py` rebuilds
them, `model_artifacts_v2/REPORT.md` and `manifest.json` hold every number;
`training/update_docs.py` writes this section from those files). Evaluation is
nested 5-fold cross-validation with a patient bootstrap, APACHE IV is a
baseline and never a feature, and there is no external validation.

- **In-hospital mortality** — n={m['training_n']:,}, {m['training_events']} deaths
  ({m['prevalence']*100:.1f}%). AUROC {me['xgboost']['auroc']:.3f} {ci(mc['xgboost_auroc'])},
  AUPRC {me['xgboost']['auprc']:.3f}, Brier {me['xgboost']['brier']:.4f}, calibration
  slope {me['xgboost']['calibration_slope']:.2f}. **APACHE IV predicted mortality still
  wins on the same rows** (n={same['n']:,}: this model {same['xgboost']['auroc']:.3f} against
  APACHE {same['predictedicumortality']['auroc']:.3f}), which isn't surprising, since APACHE
  saw the first 24 hours and this model saw 6. Anyone quoting the first number
  without the second is selling something.
- **New vasopressor or ventilation in the next 24 hours, exploratory** —
  n={d['training_n']:,}, {d['training_events']} events ({d['prevalence']*100:.1f}%). AUROC
  {de['xgboost']['auroc']:.3f} {ci(dc['xgboost_auroc'])}, AUPRC {de['xgboost']['auprc']:.3f}. At its
  shipped 80%-sensitivity threshold it alerts on {de['xgboost']['alerts_per_100_patients']:.1f} of every
  100 eligible patients for a PPV of {de['xgboost']['ppv']:.3f}, so it is not a ready
  early-warning alarm and the interface doesn't call it one. It is shown only
  where the question exists: {dist['scored']['deterioration']:,} of 1,706 records, because the
  rest were already on organ support by hour 6, or gone. Those records read
  "not applicable", never zero.
- **Severity wasn't retrained.** Its label was a circular function of APACHE
  and lactate, so the dashboard shows APACHE itself, labelled as a
  first-24-hour score, instead of predicting a score from its own ingredients.

Tier rungs for the model layer come from out-of-fold operating points
(`training/derive_tier_thresholds.py`), not from adjusting numbers until the
distribution looked pleasant. Mortality: {rungs('mortality')}.
Deterioration: {rungs('deterioration')}, and no CRITICAL rung at all, because
{d['training_events']} events can't carry that word. DECISION NEEDED: the specificity
rungs and that cap are judgement calls, documented in the script.

The dashboard distribution is now {v2['CRITICAL']} CRITICAL / {v2['HIGH']} HIGH /
{v2['MODERATE']} MODERATE / {v2['STABLE']} STABLE, against {old['CRITICAL']} / {old['HIGH']} /
{old['MODERATE']} / {old['STABLE']} after Phase 2 with the old models and 1,552 CRITICAL
before that. The model layer alone calls {ml['CRITICAL']} records CRITICAL; the rules
and red flags ({dist['red_flag_patients']} patients carry one) do the rest, which is why
persistence of an extreme six-hour value remains the biggest open question.
This distribution is in-cohort — the shipped models saw these patients — so it
describes the dashboard rather than validating anything.

Older numbers stay in `model_artifacts/` as an archive of what that run
produced. They aren't comparable with the ones above, because the old
deterioration score mostly recognised patients already on a ventilator.'''
p=ROOT/"README.md"; t=p.read_text()
t=re.sub(r"## Performance numbers: pending redefinition\n.*?\n## Licence", block+"\n\n## Licence", t, flags=re.S) \
  if "pending redefinition\n" in t else re.sub(r"## The models, and what they scored\n.*?\n## Licence", block+"\n\n## Licence", t, flags=re.S)
t=t.replace("three uncalibrated models","two calibrated hour-6 models")
t=re.sub(r"- \*\*Three model scores\*\*.*?\n- \*\*Eleven rules\*\*",
 "- **Two calibrated hour-6 probabilities**, each shown only where its\n  question applies; see the model section below for the numbers and for\n  APACHE still winning on mortality.\n- **Eleven rules**", t, flags=re.S)
t=t.replace('''  record you opened, and its curve is the larger of a model score and a hand
  formula — both facts are stated on the page.''',
'''  record you opened. Its curves are the real models now — the hand formula
  is deleted and the scenario uses real column names — but the inputs are
  invented and the models ask one hour-6 question, so re-scoring every five
  minutes is a demonstration rather than continuous prediction.''')
t=re.sub(r"Tier distribution after the Phase 2 arbitration fix:.*?instrument\.\n",
 "The tier distribution lives in the model section above, generated from the\nmeasured run rather than typed here.\n", t, flags=re.S)
t=t.replace('''or a network call. Cohort extraction and training code are not in this
repository yet, so a clean clone can run the stored artifacts but cannot
rebuild them.''',
'''or a network call. Training code is in `training/` and rebuilds
`model_artifacts_v2/` from the cohort; the original cohort extraction script
is still lost, so that the aggregates really cover only the first six hours
can't be proved from this repository.''')
t=t.replace("3. Threshold judgements from Phase 2: uncalibrated model-score cutoffs, the",
            "3. Threshold judgements: the specificity rungs and the deterioration cap\n   in `training/derive_tier_thresholds.py`, the")
t=t.replace("4. What comes next: training/extraction code (or confirmation it's lost),\n   label redefinition, and whether this stays a university demo or becomes a",
            "4. What comes next: the lost extraction code, whether Live Prediction gets\n   bound to a real record, and whether this stays a university demo or becomes a")
p.write_text(t); print("README updated from manifest")
