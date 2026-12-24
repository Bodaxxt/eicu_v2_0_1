"""Thresholds for the rule flags, in one place so they can be reviewed.

Some bands are borrowed from published tables (SOFA platelet, bilirubin and
creatinine bands, SIRS criteria, GCS), and the comments say so where that is
true. The rest are judgement calls by the project team and have not been
reviewed by a clinician. Nothing here implements Sepsis-3, the Berlin ARDS
definition, KDIGO staging or an ISTH DIC score, because the cohort lacks the
inputs those definitions require.
"""

from typing import Dict, Any, List
import json as _json
from pathlib import Path as _Path

# =============================================================================
# 1. ORGAN DETECTOR THRESHOLDS (Grades 0 to 3)
# =============================================================================

RESPIRATORY_CONFIG: Dict[str, Any] = {
    # Hypoxemia cutoffs. No FiO2 or PEEP exists here, so no ARDS grading.
    "sao2_grade1": 95.0,        # SaO2 < 95% indicates mild impairment
    "sao2_grade2": 90.0,        # SaO2 < 90% moderate hypoxemia
    "sao2_grade3": 85.0,        # SaO2 < 85% severe hypoxemia
    "pao2_grade1": 80.0,        # PaO2 < 80 mmHg (mild)
    "pao2_grade2": 60.0,        # PaO2 < 60 mmHg (moderate)
    "pao2_grade3": 50.0,        # PaO2 < 50 mmHg (severe / impending arrest)
    "rr_high_grade1": 22.0,     # Tachypnea > 22
    "rr_high_grade2": 28.0,     # Tachypnea > 28
    "rr_high_grade3": 35.0,     # Severe tachypnea > 35
    "rr_low_grade3": 8.0,       # Bradypnea / respiratory exhaustion < 8
    # o2_reserve_low was removed in phase 2. The CSV column is
    # sao2_mean - sao2_min, so the threshold fired on stable patients.
}

HEMODYNAMIC_CONFIG: Dict[str, Any] = {
    # Perfusion pressure & shock index thresholds
    "map_grade1": 70.0,         # MAP < 70 mmHg (borderline perfusion)
    "map_grade2": 65.0,         # MAP < 65 mmHg (below the usual 65 mmHg target)
    "map_grade3": 50.0,         # MAP < 50 mmHg (profound collapse)
    "sbp_grade1": 90.0,         # SBP < 90 mmHg
    "sbp_grade2": 80.0,         # SBP < 80 mmHg
    "sbp_grade3": 70.0,         # SBP < 70 mmHg (refractory hypotension)
    "hr_high_grade1": 100.0,    # Tachycardia > 100 bpm
    "hr_high_grade2": 120.0,    # Marked tachycardia > 120 bpm
    "hr_high_grade3": 140.0,    # Extreme tachycardia > 140 bpm
    "hr_low_grade3": 45.0,      # Severe bradycardia < 45 bpm
    "shock_index_grade1": 0.7,  # Shock Index (HR/SBP) > 0.7 (compensated)
    "shock_index_grade2": 0.9,  # Shock Index > 0.9 (uncompensated)
    "shock_index_grade3": 1.3,  # Shock Index > 1.3 (high)
    # DECISION NEEDED (Abdallah / clinical supervisor): severe hypertension
    # is a flag, not cardiovascular failure. ACC/AHA 2017 puts >180 mmHg
    # systolic in hypertensive crisis and separates emergency from urgency
    # by acute end-organ damage, which these aggregates do not record; SOFA
    # does not score hypertension at all. 180 flags at grade 1, and only an
    # extreme 220 reaches grade 2. The old code graded any SBP >= 180 as
    # "uncompensated shock", which is how a hypertensive but otherwise
    # uncomplicated patient became half of a CRITICAL pair.
    "sbp_severe_hypertension_grade1": 180.0,
    "sbp_severe_hypertension_grade2": 220.0,
}

RENAL_CONFIG: Dict[str, Any] = {
    # SOFA-style creatinine bands. No baseline, so no KDIGO staging.
    "cr_grade1": 1.3,           # Serum Creatinine > 1.3 mg/dL 
    "cr_grade2": 2.0,           # Serum Creatinine > 2.0 mg/dL 
    "cr_grade3": 3.5,           # Serum Creatinine > 3.5 mg/dL 
    "bun_grade1": 25.0,         # BUN > 25 mg/dL
    "bun_grade2": 45.0,         # BUN > 45 mg/dL
    "bun_grade3": 70.0,         # BUN > 70 mg/dL (severe uremic burden)
    # KDIGO urine staging is rate AND duration: <0.5 for 6-12 h (stage 1),
    # <0.5 for >=12 h (stage 2), <0.3 for >=24 h or anuria >=12 h (stage 3).
    # A six-hour window can therefore support the stage-1 urine criterion
    # and no more, so the old grade-2/grade-3 urine thresholds are gone
    # rather than retuned. Creatinine bands above are the SOFA renal bands,
    # not KDIGO, because there is no baseline creatinine here.
    "urine_rate_grade1": 0.5,   # Recorded urine < 0.5 ml/kg/h over six hours
}

NEUROLOGICAL_CONFIG: Dict[str, Any] = {
    # Glasgow Coma Scale (GCS) severity spectrum
    "gcs_grade1": 14.0,         # GCS 13-14: Slightly reduced GCS
    "gcs_grade2": 12.0,         # GCS 9-12: Reduced GCS
    "gcs_grade3": 8.0,          # GCS <= 8: Low GCS; airway status unknown
}

SIRS_LACTATE_CONFIG: Dict[str, Any] = {
    # SIRS criteria plus lactate. Infection is not recorded.
    "temp_high": 38.0,          # Hyperthermia > 38.0 °C
    "temp_low": 36.0,           # Hypothermia < 36.0 °C 
    "hr_sirs": 90.0,            # Heart rate > 90 bpm
    "rr_sirs": 20.0,            # Respiratory rate > 20 bpm
    "wbc_high": 12.0,           # Leukocytosis > 12.0 x 10^9 / L
    "wbc_low": 4.0,             # Leukopenia < 4.0 x 10^9 / L
    "lactate_grade1": 2.0,      # Hyperlactatemia > 2.0 mmol/L 
    "lactate_grade2": 4.0,      # Elevated lactate > 4.0 mmol/L (severe cellular distress)
    "lactate_grade3": 6.0,      # Critical lactate > 6.0 mmol/L (high risk of mortality)
}

# ----------------- v5.0 NEW ORGAN DETECTORS -----------------

HEPATIC_CONFIG: Dict[str, Any] = {
    # SOFA bilirubin bands; bilirubin is absent from this cohort
    "bili_grade1": 1.2,         # Bilirubin > 1.2 mg/dL (20 umol/L) - Mild hyperbilirubinemia
    "bili_grade2": 2.0,         # Bilirubin > 2.0 mg/dL (33 umol/L) - SOFA liver band 2
    "bili_grade3": 6.0,         # Bilirubin > 6.0 mg/dL (102 umol/L) - Severe hepatic dysfunction / SOFA Grade 3-4
    "inr_grade1": 1.3,          # Impaired hepatic synthetic function
    "inr_grade2": 1.7,          # Moderate coagulopathy of liver disease
    "inr_grade3": 2.5,          # High INR
}

COAGULATION_CONFIG: Dict[str, Any] = {
    # SOFA platelet bands plus INR/PTT. No D-dimer or fibrinogen, so no DIC score.
    "plt_grade1": 150.0,        # Platelets < 150 x 10^9/L - Mild thrombocytopenia
    "plt_grade2": 100.0,        # Platelets < 100 x 10^9/L - SOFA Grade 2 
    "plt_grade3": 50.0,         # Platelets < 50 x 10^9/L - Severe bleeding hazard / SOFA Grade 3
    "inr_grade1": 1.4,          # INR prolongation > 1.4
    "inr_grade2": 1.8,          # INR > 1.8 (coagulopathic risk)
    "inr_grade3": 2.5,          # INR > 2.5 (severe coagulopathy)
    "ptt_grade1": 38.0,         # PTT > 38 s (mildly prolonged)
    "ptt_grade2": 50.0,         # PTT > 50 s (moderate prolongation)
    "ptt_grade3": 70.0,         # PTT > 70 s (critical bleeding risk)
}

METABOLIC_CONFIG: Dict[str, Any] = {
    # pH and lactate thresholds. No strong ion difference is computed.
    "ph_low_grade1": 7.35,      # Mild acidemia
    "ph_low_grade2": 7.25,      # Moderate acidemia
    "ph_low_grade3": 7.15,      # Severe acidemia / impending hemodynamic unresponsiveness
    "ph_high_grade1": 7.45,     # Mild alkalemia
    "ph_high_grade2": 7.55,     # Severe alkalemia (arrhythmogenic risk)
    "anion_gap_grade1": 12.0,   # Borderline anion gap
    "anion_gap_grade2": 16.0,   # High anion gap metabolic acidosis (HAGMA)
    "anion_gap_grade3": 22.0,   # Severe HAGMA (lactic / ketoacidosis / toxic)
    "lactate_grade1": 2.0,
    "lactate_grade2": 4.0,
    "lactate_grade3": 6.0,
}

ENDOCRINE_CONFIG: Dict[str, Any] = {
    # Glucose thresholds. No ketones, bicarbonate or osmolality.
    "glucose_hypo_grade1": 70.0, # Mild hypoglycemia (autonomic trigger)
    "glucose_hypo_grade2": 54.0, # Clinically significant hypoglycemia (neuroglycopenic risk)
    "glucose_hypo_grade3": 40.0, # Severe hypoglycemia / coma / seizure hazard
    "glucose_hyper_grade1": 180.0, # Target failure / stress hyperglycemia
    "glucose_hyper_grade2": 250.0, # Marked hyperglycemia
    "glucose_hyper_grade3": 400.0, # Very high glucose
}

HEMATOLOGIC_CONFIG: Dict[str, Any] = {
    # Hemoglobin thresholds. A number alone does not indicate transfusion.
    "hgb_grade1": 10.0,         # Mild anemia
    "hgb_grade2": 8.0,          # Moderate anemia / moderate anemia
    "hgb_grade3": 7.0,          # Severe anemia / severe anemia
}

NUTRITIONAL_CONFIG: Dict[str, Any] = {
    # BMI thresholds only
    "bmi_underweight_grade1": 18.5, # Malnutrition risk
    "bmi_underweight_grade2": 16.0, # Very low BMI
    "bmi_obese_grade1": 35.0,       # Class II obesity
    "bmi_obese_grade2": 40.0,       # Class III morbid obesity (altered pharmacokinetics & ventilatory mechanics)
    "albumin_grade1": 3.0,          # Hypoalbuminemia
    "albumin_grade2": 2.2,          # Severe hypoalbuminemia / oncotic pressure loss
}

# =============================================================================
# 2. ABSOLUTE RED FLAGS (Safety Override -> Immediate CRITICAL)
# =============================================================================

ABSOLUTE_RED_FLAGS: Dict[str, Any] = {
    "gcs_min": 8.0,             # GCS <= 8 (Airway loss)
    "meanbp_min": 50.0,         # MAP < 50 mmHg (Cerebral/coronary hypoperfusion)
    "sbp_min": 70.0,            # SBP < 70 mmHg (Cardiovascular collapse)
    "sao2_min": 50.0,           # SaO2 < 50% (Extreme anoxia)
    "pao2_min": 50.0,           # PaO2 < 50 mmHg (Very low PaO2)
    "lactate_max": 8.0,         # Lactate > 8.0 mmol/L (Severe lactic acidosis)
    "ph_min": 7.10,             # pH < 7.10 (Severe acidemia)
    "glucose_min": 40.0,        # Severe neuroglycopenia (< 40 mg/dL)
    "platelets_min": 20.0,      # Extreme spontaneous hemorrhage risk (< 20 x 10^9/L)
    "potassium_max": 6.5,       # Hyperkalemia cardiac arrest risk (> 6.5 mmol/L)
    "potassium_min": 2.5,       # Severe hypokalemia arrhythmia risk (< 2.5 mmol/L)
}

# =============================================================================
# 3. FLAG COMBINATIONS (16 rules, named for recorded findings)
# =============================================================================

PATTERN_CONFIG: Dict[str, Any] = {
    # Original 5 Patterns
    "sirs_perfusion": {
        "lactate_cutoff": 4.0,      # Lactate > 4.0 mmol/L
        "min_hemo_grade": 1,        # Requires hemodynamic instability
        "min_sirs_grade": 2,      # SIRS screen grade (infection unknown)
    },
    "hypoxemia": {
        "min_resp_grade": 2,        # Moderate to severe respiratory flag
        "pao2_cutoff": 60.0,        # Severe hypoxemia
    },
    "renal_dysfunction": {
        "min_renal_grade": 2,       # Grade >= 2 renal injury
    },
    "multi_system": {
        "min_affected_organs": 3,   # >= 3 organ systems
        "min_organ_grade": 2,       # each with grade >= 2
    },
    "consciousness_respiratory": {
        "min_neuro_grade": 2,       # GCS <= 12
        "min_resp_grade": 1,        # Respiratory compromise
    },
    # v5.0 11 New Patterns
    "narrow_pulse_pressure": {
        "map_cutoff": 65.0,
        "shock_index_cutoff": 0.9,
        "pulse_pressure_cutoff": 30.0, # Narrow pulse pressure
        "min_resp_grade": 1,           # Hydrostatic pulmonary congestion
    },
    "anemia_hypotension": {
        "hgb_cutoff": 8.0,
        "map_cutoff": 65.0,
        "hr_cutoff": 100.0,
        "shock_index_cutoff": 0.9,
    },
    "thrombocytopenia_coagulopathy": {
        "plt_cutoff": 100.0,
        "inr_cutoff": 1.5,
        "ptt_cutoff": 45.0,
    },
    "reduced_consciousness": {
        "gcs_max": 14.0,
        "gcs_min": 9.0,
        "min_neuro_grade": 1,
    },
    "hypotension_vasopressor": {
        "map_cutoff": 65.0,
        "lactate_cutoff": 4.0,
        "vasopressor_required": True,
    },
    "hypoxemia_no_hypercapnia": {
        "pao2_cutoff": 60.0,
        "sao2_cutoff": 90.0,
        "paco2_max": 45.0,          # PaCO2 not raised
    },
    "hypercapnia_acidemia": {
        "paco2_cutoff": 50.0,       # Raised PaCO2
        "ph_cutoff": 7.35,          # With respiratory acidosis
    },
    "hepatic_renal": {
        "min_hepatic_grade": 2,
        "min_renal_grade": 2,
        "exclude_shock": False,
    },
    "surgical_admission": {
        "min_hemo_or_resp_grade": 1,
    },
    "severe_acidemia": {
        "ph_cutoff": 7.20,
    },
    "hyperglycemia_acidemia": {
        "glucose_cutoff": 250.0,
    }
}

# =============================================================================
# 4. UNCERTAINTY QUANTIFICATION CONFIGURATION
# =============================================================================

UNCERTAINTY_CONFIG: Dict[str, Any] = {
    "bootstrap_samples": 100,
    "confidence_level": 0.95,
    "approximate_margin_note": "hand-set offsets, no coverage guarantee",
    "ood_mahalanobis_threshold": 3.0,
    "high_uncertainty_threshold": 0.40,
    "moderate_uncertainty_threshold": 0.20,
}

# =============================================================================
# 5. TRIAGE & SEVERITY LEVEL MAPPINGS
# =============================================================================

SEVERITY_LEVELS: List[str] = ["STABLE", "MODERATE", "HIGH", "CRITICAL"]

SEVERITY_ORDER: Dict[str, int] = {
    "STABLE": 0,
    "MODERATE": 1,
    "HIGH": 2,
    "CRITICAL": 3,
}

# The six organ systems SOFA actually grades (Vincent et al., Intensive
# Care Medicine 1996). Multi-system dysfunction and organ-burden arbitration
# count only these. The SIRS screen is not an organ, and
# metabolic / endocrine / hematologic / nutritional derangements are
# real findings that still are not organ failure: the old MOF pattern
# counted BMI >= 40, glucose >= 250 and chronic anemia as three failed
# organs. Those detectors still report, and extreme values still reach
# the tier through the red flags.
SOFA_SYSTEMS: List[str] = [
    "Respiratory", "Hemodynamic", "Renal",
    "Neurological", "Hepatic", "Coagulation",
]

# The v2 models, in one place. Two targets, not three: "severe" was not
# retrained because its label is a circular function of APACHE/lactate
# (model_artifacts_v2/REPORT.md). If a severity number is wanted, the
# dashboard shows APACHE itself, labelled as a first-24-hour score.
# Internal keys stay mortality/deterioration so the UI columns keep working;
# "artifact" is the real name in model_artifacts_v2/.
MODEL_TARGETS: Dict[str, Dict[str, str]] = {
    "mortality": {
        "artifact": "mortality",
        "label": "In-hospital mortality",
        "note": ("predicted at hour 6 from first-6-hour aggregates, calibrated; "
                 "not 28-day mortality. APACHE IV predicted mortality still "
                 "discriminates better on the same rows, having seen 24 hours "
                 "to this model's 6 (see REPORT.md)"),
    },
    "deterioration": {
        "artifact": "deterioration_24h",
        "label": "New vasopressor or ventilation in the next 24 h (exploratory)",
        "note": ("incident event in (360, 1800] minutes among patients on no "
                 "organ support at hour 6, calibrated; 61 events, so this is "
                 "an exploratory score, not a ready early-warning alarm"),
    },
}

# Tier floors are read from the file training/derive_tier_thresholds.py
# writes from the out-of-fold predictions, so no number here was typed by
# hand or tuned until the distribution looked nice. The rules were fixed
# first: mortality MODERATE is the shipped pre-specified 80%-sensitivity
# threshold, HIGH/CRITICAL are the smallest OOF thresholds at 90%/95%
# specificity, and the exploratory deterioration model only moves the tier
# at 80%/90% specificity and can never set CRITICAL (61 events, PPV at
# best ~0.16; its 80%-sensitivity threshold alerts on about half the
# eligible patients). Alerts/100, sensitivity and PPV for every rung are
# in tier_thresholds.json.
# DECISION NEEDED (Abdallah / clinical supervisor): the specificity rungs
# and the deterioration cap are judgement calls. Nothing here has been
# validated prospectively, and the old 0.70/0.85 cutoffs are gone because
# they were built on probabilities inflated about twofold.
_THRESHOLDS_FILE = _Path(__file__).resolve().parents[1] / "model_artifacts_v2" / "tier_thresholds.json"
TIER_THRESHOLDS_OOF: Dict[str, Any] = _json.loads(_THRESHOLDS_FILE.read_text())
ML_PROBABILITY_THRESHOLDS: Dict[str, Dict[str, float]] = {
    key: {rung: float(v["threshold"]) for rung, v in entry["rungs"].items()}
    for key, entry in TIER_THRESHOLDS_OOF["targets"].items()
}
