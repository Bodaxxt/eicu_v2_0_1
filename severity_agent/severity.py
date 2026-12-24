"""
ICU Guard v4.2 — Severity Evaluator & arbitration
============================================================
Computes final patient clinical triage tier (STABLE, MODERATE, HIGH, CRITICAL)
by combining:
1. Calibrated v2 model probabilities (mortality; deterioration only when eligible)
2. Organ System Failure Burden (Max organ grade, count of compromised organs)
3. Combinations of rule flags that fired in the same window
4. Absolute Physiological Red Flags (Safety Overrides that force CRITICAL status)

CLINICAL SAFETY PRINCIPLE:
The arbitration is strictly non-downgrading. It can escalate a patient's
triage tier (e.g. from MODERATE to CRITICAL upon discovering MAP < 50), but will
NEVER demote a patient to a lower tier than what machine learning risk thresholds prescribe.
"""

from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
import math
import logging

from severity_agent.detectors import OrganAssessment
from severity_agent.patterns import PatternMatch
from severity_agent.config import (
    SEVERITY_LEVELS,
    SEVERITY_ORDER,
    ABSOLUTE_RED_FLAGS,
    ML_PROBABILITY_THRESHOLDS,
    SOFA_SYSTEMS
)

logger = logging.getLogger(__name__)


@dataclass
class SeverityAssessment:
    """Final clinical severity classification and escalation audit."""
    final_tier: str                  # "STABLE", "MODERATE", "HIGH", "CRITICAL"
    ml_base_tier: str                # Baseline tier purely from ML probabilities
    organ_driven_tier: str           # Tier indicated by organ failure burden
    escalation_occurred: bool        # True if safety override or organ rule bumped tier
    escalation_reasons: List[str] = field(default_factory=list)
    active_red_flags: List[str] = field(default_factory=list)
    overall_score: float = 0.0       # Composite severity index (0.0 to 10.0)
    recommended_clinical_action: str = ""
    # Systems the data could not support. A tier built on three assessed
    # systems is a different claim from one built on eleven, so the tier
    # travels with what it does not know.
    insufficient_systems: List[str] = field(default_factory=list)

    @property
    def is_critical(self) -> bool:
        return self.final_tier == "CRITICAL"


class SeverityEvaluator:
    """Evaluates multi-modal physiological severity with non-downgrading arbitration."""

    def __init__(self):
        self.levels = SEVERITY_LEVELS
        self.order = SEVERITY_ORDER

    def evaluate(
        self,
        probabilities: Dict[str, float],
        organ_assessments: Dict[str, OrganAssessment],
        patterns: List[PatternMatch],
        vitals: Dict[str, Any]
    ) -> SeverityAssessment:
        """
        Synthesize multi-modal severity and apply absolute safety overrides.
        
        Args:
            probabilities: Dict that may hold 'p_mortality' and 'p_deterioration'. A missing key means not applicable (ineligible at hour 6) or no model ran; it is never 0.0
            organ_assessments: Dict of organ assessments from organ detectors
            patterns: List of detected clinical syndrome patterns
            vitals: Raw patient vital signs and lab values
        """
        escalation_reasons: List[str] = []
        active_red_flags: List[str] = []

        # Absent is absent. .get(key, 0.0) here turned "already on a
        # ventilator, so the deterioration question does not apply" into
        # "no risk", and it did the same for the dropped severe target.
        p_m = probabilities.get('p_mortality')
        p_d = probabilities.get('p_deterioration')

        # -------------------------------------------------------------
        # 1. Base Machine Learning Triage Tier
        # -------------------------------------------------------------
        # Rungs come from out-of-fold operating points (config.py /
        # tier_thresholds.json): mortality at its shipped 80%-sensitivity
        # threshold, then 90% and 95% specificity; deterioration at 80%
        # and 90% specificity and never CRITICAL, because 61 events and a
        # PPV around 0.13 cannot carry that word. An ineligible or unrun
        # model simply does not vote.
        ml_cfg = ML_PROBABILITY_THRESHOLDS
        def _at(p, target, rung):
            thr = ml_cfg.get(target, {}).get(rung)
            return p is not None and thr is not None and p >= thr
        if _at(p_m, 'mortality', 'critical'):
            ml_tier = "CRITICAL"
        elif _at(p_m, 'mortality', 'high') or _at(p_d, 'deterioration', 'high'):
            ml_tier = "HIGH"
        elif _at(p_m, 'mortality', 'moderate') or _at(p_d, 'deterioration', 'moderate'):
            ml_tier = "MODERATE"
        else:
            ml_tier = "STABLE"

        # -------------------------------------------------------------
        # 2. Organ burden, over the six SOFA systems only
        # -------------------------------------------------------------
        # This restores the design ARCHITECTURE.md documents (>=2 grade-3
        # organs -> CRITICAL, >=3 grade-2 organs -> HIGH, red flags force
        # CRITICAL) and fills the gaps it left. The code had drifted to
        # "any grade 3, or any two of eleven detectors at grade >= 2", which
        # on six-hour worst values fired for 1,527 of 1,706 patients.
        #
        # Why these rungs, stated before the distribution was measured:
        # - Failure means grade 3, and multi-organ failure means more than
        #   one of them. A single failing system is urgent, and it is also
        #   what a large share of an ICU is there for, so it lands at HIGH
        #   unless a red flag says the patient is in immediate danger.
        # - Grade 2 is dysfunction. Three dysfunctional systems is a
        #   different patient from one, which is the documented HIGH rung;
        #   one or two is MODERATE.
        # - A single mild derangement (grade 1) does not move the tier. It
        #   stays visible as evidence. Triage that escalates on any
        #   abnormal number is the alarm fatigue this project complains
        #   about in its own documentation.
        # - Sepsis, metabolic, endocrine, hematologic and nutritional
        #   findings are not organ failure, so they cannot build a CRITICAL
        #   pair. A severe one still raises MODERATE, and the genuinely
        #   dangerous values (pH, lactate, glucose, potassium, platelets)
        #   are already red flags below.
        # - Syndrome patterns no longer force CRITICAL. They are computed
        #   from these same grades, so letting them override double-counts
        #   one finding, and several are screens rather than diagnoses on
        #   this data (ARDS without FiO2, PEEP or imaging, for example).
        #   An IMMEDIATE pattern raises the floor to HIGH instead.
        # DECISION NEEDED (Abdallah / clinical supervisor): the single
        # grade-3 rung and the IMMEDIATE-pattern floor are judgement calls,
        # and worst-in-six-hours aggregates cannot tell a brief artifact
        # from a sustained insult. Persistence needs the time series, which
        # the cohort does not carry.
        sofa = {n: organ_assessments[n] for n in SOFA_SYSTEMS if n in organ_assessments}
        insufficient = [n for n, a in organ_assessments.items() if a.grade is None]
        max_organ_grade = max((a.grade for a in sofa.values() if a.grade is not None), default=0)
        failing = [n for n, a in sofa.items() if a.at_least(3)]
        dysfunctional = [n for n, a in sofa.items() if a.at_least(2)]
        mild = [n for n, a in sofa.items() if a.grade == 1]
        other_severe = [n for n, a in organ_assessments.items()
                        if n not in SOFA_SYSTEMS and a.at_least(2)]
        compromised_organs_count = len(dysfunctional) + len(mild)
        critical_organs_count = len(failing)
        immediate_patterns = [p for p in patterns if p.detected and p.urgency_tier == "IMMEDIATE"]

        # One failed system with dysfunction in two more is multi-organ
        # failure in evolution, not a stable single-organ problem. The
        # simulated septic-shock trajectory found this gap: MAP in the 50s
        # on norepinephrine, lactate 7.5, creatinine 2.8 and SaO2 88% came
        # out HIGH because only one system had crossed grade 3.
        if len(failing) >= 2 or (len(failing) == 1 and len(dysfunctional) >= 3):
            organ_tier = "CRITICAL"
        elif len(failing) == 1 or len(dysfunctional) >= 3 or immediate_patterns:
            organ_tier = "HIGH"
        elif dysfunctional or len(mild) >= 2 or other_severe:
            organ_tier = "MODERATE"
        else:
            organ_tier = "STABLE"

        # -------------------------------------------------------------
        # 3. Absolute red flags (cleaned inputs; see data_quality.py)
        # -------------------------------------------------------------
        red_flags_triggered = self._check_red_flags(vitals)
        if red_flags_triggered:
            active_red_flags.extend(red_flags_triggered)
            escalation_reasons.extend(red_flags_triggered)
        for pat in immediate_patterns:
            escalation_reasons.append(
                f"Syndrome flag for review: {pat.pattern_name} ({pat.confidence} confidence). "
                "Patterns are derived from the organ grades, so they raise the floor to HIGH "
                "rather than forcing CRITICAL on their own.")

        # -------------------------------------------------------------
        # 4. Non-downgrading arbitration
        # -------------------------------------------------------------
        candidate_tier = ml_tier
        if self.order[organ_tier] > self.order[candidate_tier]:
            escalation_reasons.append(
                f"Organ burden: {len(failing)} SOFA system(s) failing "
                f"({', '.join(failing) or 'none'}), {len(dysfunctional)} at grade >= 2, "
                f"escalated tier from {candidate_tier} to {organ_tier}.")
            candidate_tier = organ_tier
        if active_red_flags and candidate_tier != "CRITICAL":
            escalation_reasons.append("Safety override: tier forced to CRITICAL by an absolute red flag.")
            candidate_tier = "CRITICAL"
        if insufficient:
            escalation_reasons.append(
                f"Not assessed for lack of data: {', '.join(insufficient)}. "
                "These systems neither support nor argue against the tier.")

        escalation_occurred = (candidate_tier != ml_tier)

        # -------------------------------------------------------------
        # 6. Composite Severity Index (0.0 to 10.0 scale)
        # -------------------------------------------------------------
        # 40% ML Max Prob + 40% Max Organ Grade (normalized to 1) + 20% Organ Burden
        # Only models that actually scored this record; with none, the
        # index is rules alone rather than a fabricated zero risk.
        max_prob = max([p for p in (p_m, p_d) if p is not None], default=0.0)
        total_organs = max(1, sum(1 for a in sofa.values() if a.grade is not None))
        organ_ratio = min(1.0, compromised_organs_count / float(total_organs))
        grade_ratio = max_organ_grade / 3.0
        composite_score = round(
            (max_prob * 4.0) + (grade_ratio * 4.0) + (organ_ratio * 2.0),
            2
        )
        # If red flag is present, ensure composite score is at least 8.5
        if active_red_flags and composite_score < 8.5:
            composite_score = 8.5

        # Review priority only. The old map ordered intubation, invasive
        # lines and a resuscitation bundle for every CRITICAL tier, including
        # tiers driven by a glucose or BMI value. A tier cannot know what a
        # patient needs; it can only say how soon someone should look.
        action_map = {
            "CRITICAL": "Flag for immediate clinician review. The tier reflects rule flags and calibrated hour-6 model probabilities on historical data; it does not specify any treatment.",
            "HIGH":     "Flag for urgent clinician review, including the systems that could not be assessed.",
            "MODERATE": "Flag for clinician review. Check whether the extreme values persisted and obtain missing measurements.",
            "STABLE":   "No rule flag raised this tier on the data available. That is not a clinical assessment of stability, particularly where systems were not assessed."
        }

        return SeverityAssessment(
            final_tier=candidate_tier,
            ml_base_tier=ml_tier,
            organ_driven_tier=organ_tier,
            escalation_occurred=escalation_occurred,
            escalation_reasons=escalation_reasons,
            active_red_flags=active_red_flags,
            overall_score=composite_score,
            recommended_clinical_action=action_map[candidate_tier],
            insufficient_systems=insufficient
        )

    def _check_red_flags(self, vitals: Dict[str, Any]) -> List[str]:
        """Extreme recorded values that raise the tier to CRITICAL.

        A red flag means a value crossed a threshold at least once in six
        hours. It does not confirm the reading was real or sustained, and it
        misses threats these aggregates never record.
        """
        flags: List[str] = []
        cfg = ABSOLUTE_RED_FLAGS

        def get_v(*keys):
            for k in keys:
                if k in vitals:
                    val = vitals[k]
                    if val is not None and not (isinstance(val, float) and math.isnan(val)):
                        try:
                            return float(val)
                        except (ValueError, TypeError):
                            continue
            return None

        # GCS <= 8. DECISION NEEDED: 78 of the 112 such patients in this
        # cohort were already ventilated, where "airway loss" is the wrong
        # reason and sedation may explain the score. The flag stays, because
        # GCS <= 8 is critical illness either way, but it now says which
        # situation it found instead of ordering an airway that exists.
        gcs = get_v('gcs_min', 'gcs_mean', 'gcs')
        if gcs is not None and gcs <= cfg.get('gcs_min', 8.0):
            vent = get_v('ventilation_6h')
            context = ("already ventilated; airway secured, score may reflect sedation"
                       if vent == 1 else "not recorded as ventilated; airway at risk")
            flags.append(f"ABSOLUTE RED FLAG: Coma (GCS {gcs:.0f} <= {cfg['gcs_min']:.0f}; {context})")

        # MAP < 50
        map_val = get_v('meanbp_min', 'meanbp_mean', 'meanbp')
        if map_val is not None and map_val < cfg.get('meanbp_min', 50.0):
            flags.append(f"ABSOLUTE RED FLAG: Profound cerebral/renal hypoperfusion (MAP {map_val:.1f} mmHg < {cfg['meanbp_min']} mmHg)")

        # SBP < 70
        sbp = get_v('sbp_min', 'sbp_mean', 'sbp')
        if sbp is not None and sbp < cfg.get('sbp_min', 70.0):
            flags.append(f"ABSOLUTE RED FLAG: Cardiovascular collapse (SBP {sbp:.1f} mmHg < {cfg['sbp_min']} mmHg)")

        # SaO2 < 50 or PaO2 < 50
        sao2 = get_v('sao2_min', 'sao2_mean', 'sao2')
        if sao2 is not None and sao2 < cfg.get('sao2_min', 50.0):
            flags.append(f"ABSOLUTE RED FLAG: Catastrophic hypoxemia (SaO2 {sao2:.1f}% < {cfg['sao2_min']}%)")

        pao2 = get_v('pao2_min', 'pao2_mean', 'pao2')
        if pao2 is not None and pao2 < cfg.get('pao2_min', 50.0):
            flags.append(f"ABSOLUTE RED FLAG: Critical anoxia (PaO2 {pao2:.1f} mmHg < {cfg['pao2_min']} mmHg)")

        # Lactate > 8
        lactate = get_v('lactate_max', 'lactate_mean', 'lactate')
        if lactate is not None and lactate > cfg.get('lactate_max', 8.0):
            flags.append(f"ABSOLUTE RED FLAG: Severe lactic acidosis / metabolic shutdown (Lactate {lactate:.1f} mmol/L > {cfg['lactate_max']} mmol/L)")

        # pH < 7.10
        ph = get_v('ph_min', 'ph_mean', 'ph')
        if ph is not None and ph < cfg.get('ph_min', 7.10):
            flags.append(f"ABSOLUTE RED FLAG: Severe acidemia (pH {ph:.2f} < {cfg['ph_min']})")

        # Glucose <= 40
        glu = get_v('glucose_min', 'glucose_mean', 'glucose')
        if glu is not None and 'glucose_min' in cfg and glu <= cfg['glucose_min']:
            flags.append(f"ABSOLUTE RED FLAG: Severe neuroglycopenia (Glucose {glu:.0f} mg/dL <= {cfg['glucose_min']} mg/dL)")

        # Platelets <= 20
        plt = get_v('platelets_min', 'platelets_mean', 'platelets')
        if plt is not None and 'platelets_min' in cfg and plt <= cfg['platelets_min']:
            flags.append(f"ABSOLUTE RED FLAG: Spontaneous intracranial hemorrhage risk (Platelets {plt:.0f} <= {cfg['platelets_min']} x10^9/L)")

        # Potassium >= 6.5 or <= 2.5
        k_val = get_v('potassium_max', 'potassium_mean', 'potassium')
        if k_val is not None and 'potassium_max' in cfg and k_val >= cfg['potassium_max']:
            flags.append(f"ABSOLUTE RED FLAG: Critical hyperkalemia cardiac arrest risk (Potassium {k_val:.1f} >= {cfg['potassium_max']} mmol/L)")

        k_min = get_v('potassium_min')
        if k_min is not None and 'potassium_min' in cfg and k_min <= cfg['potassium_min']:
            flags.append(f"ABSOLUTE RED FLAG: Severe hypokalemic arrhythmia risk (Potassium {k_min:.1f} <= {cfg['potassium_min']} mmol/L)")

        return flags
