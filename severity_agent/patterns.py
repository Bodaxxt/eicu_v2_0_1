"""Combinations of rule flags, named for what the data actually shows.

Sixteen rules look for findings that occur together in the same six-hour
window. Earlier versions named them after syndromes — hypotension with hyperlactatemia, ARDS,
DIC, hepatorenal syndrome — that this dataset cannot establish, because it
lacks infection data, FiO2 and PEEP, imaging, baseline creatinine, D-dimer,
fibrinogen, ketones and a medication list. The logic is unchanged; the names
now describe the recorded findings, the confidence field describes how much
of the rule fired rather than diagnostic confidence, and the only action a
flag produces is a request for clinician review that names the missing data.
Extreme values in different systems may also come from different moments in
the window, which these aggregates cannot resolve.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
import logging

from severity_agent.detectors import OrganAssessment
from severity_agent.config import PATTERN_CONFIG, SOFA_SYSTEMS
from severity_agent.clinical_language import flag_for_review, no_flag

logger = logging.getLogger(__name__)


@dataclass
class PatternMatch:
    """One rule combination result. Confidence describes how much of the rule fired, not diagnostic confidence."""
    pattern_name: str
    detected: bool
    confidence: str               # "HIGH", "MODERATE", "LOW", "NONE"
    diagnostic_criteria_met: List[str] = field(default_factory=list)
    clinical_recommendation: str = ""
    urgency_tier: str = "ROUTINE" # "IMMEDIATE", "URGENT", "MONITOR", "ROUTINE"


class BasePattern(ABC):
    """Base class for rules that combine flags from several systems."""

    def __init__(self, name: str):
        self.name = name

    @abstractmethod
    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        """
        Evaluate whether this combination of recorded findings is present.
        
        Args:
            organ_assessments: Dict mapping organ name to OrganAssessment.
            vitals: Raw patient vital signs and lab measurements.
        """
        pass


class SirsPerfusionFlagPattern(BasePattern):
    """SIRS/lactate screen positive together with hemodynamic instability and/or lactate at or above the cutoff. Infection is unknown, so this is not sepsis or hypotension with hyperlactatemia."""

    def __init__(self):
        super().__init__(name="SIRS screen with hypotension and/or hyperlactatemia")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        sirs = organ_assessments.get("SIRS/Lactate Screen")
        hemo = organ_assessments.get("Hemodynamic")

        lactate = vitals.get('lactate_max') or vitals.get('lactate_mean') or vitals.get('lactate')
        try:
            lactate = float(lactate) if lactate is not None else None
        except (ValueError, TypeError):
            lactate = None

        screen_positive = sirs is not None and sirs.at_least(1)
        has_hypotension = hemo is not None and hemo.at_least(1)
        has_high_lactate = lactate is not None and lactate >= PATTERN_CONFIG['sirs_perfusion']['lactate_cutoff']

        if screen_positive:
            criteria.append(f"SIRS/lactate screen positive ({sirs.description}); infection unknown")
        if has_hypotension:
            criteria.append(f"Vasomotor instability / hypotension identified ({hemo.description})")
        if has_high_lactate:
            criteria.append(f"Raised lactate (Lactate {lactate:.1f} mmol/L >= {PATTERN_CONFIG['sirs_perfusion']['lactate_cutoff']} mmol/L)")

        # All three parts of the rule fired
        if screen_positive and has_hypotension and has_high_lactate:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="HIGH",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="IMMEDIATE"
            )
        # Screen plus one of the other two parts
        elif screen_positive and (has_hypotension or has_high_lactate):
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="MODERATE",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="URGENT"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class HypoxemiaFlagPattern(BasePattern):
    """Low recorded SaO2 or PaO2, or a high respiratory grade. Without FiO2, PEEP, timing and imaging this cannot be called ARDS."""

    def __init__(self):
        super().__init__(name="Hypoxemia flag")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        resp = organ_assessments.get("Respiratory")

        pao2 = vitals.get('pao2_min') or vitals.get('pao2_mean') or vitals.get('pao2')
        sao2 = vitals.get('sao2_min') or vitals.get('sao2_mean') or vitals.get('sao2')
        try:
            pao2 = float(pao2) if pao2 is not None else None
            sao2 = float(sao2) if sao2 is not None else None
        except (ValueError, TypeError):
            pass

        has_resp_injury = resp is not None and resp.at_least(2)
        has_severe_hypoxemia = (pao2 is not None and pao2 < 65.0) or (sao2 is not None and sao2 < 88.0)

        if has_resp_injury:
            criteria.append(f"Respiratory flag ({resp.description})")
        if has_severe_hypoxemia:
            val_str = f"PaO2 {pao2:.1f} mmHg" if pao2 is not None else f"SaO2 {sao2:.1f}%"
            criteria.append(f"Low recorded oxygen value ({val_str})")

        if has_resp_injury and has_severe_hypoxemia:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="HIGH",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="IMMEDIATE"
            )
        elif has_resp_injury or (resp is not None and resp.grade == 1 and has_severe_hypoxemia):
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="MODERATE",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="URGENT"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class RenalDysfunctionFlagPattern(BasePattern):
    """Raised creatinine or BUN, or low recorded urine, sometimes alongside a positive SIRS screen or hypotension. Without a baseline creatinine this is not KDIGO staging, and the cause is unknown."""

    def __init__(self):
        super().__init__(name="Renal dysfunction flag")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        renal = organ_assessments.get("Renal")
        sirs = organ_assessments.get("SIRS/Lactate Screen")
        hemo = organ_assessments.get("Hemodynamic")

        has_renal = renal is not None and renal.at_least(1)
        screen_positive = sirs is not None and sirs.at_least(1)
        has_hemo = hemo is not None and hemo.at_least(1)

        if has_renal:
            criteria.append(f"Renal clearance compromise ({renal.description})")
        if screen_positive:
            criteria.append(f"Positive SIRS/lactate screen in the same window ({sirs.description})")
        if has_hemo:
            criteria.append(f"Hypotension in the same window ({hemo.description})")

        # AKI with identified hemodynamic or septic driver, or intrinsic severe AKI (grade >= 2)
        if renal is not None and renal.at_least(2):
            conf = "HIGH" if (screen_positive or has_hemo or renal.at_least(3)) else "MODERATE"
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence=conf,
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="URGENT"
            )
        elif has_renal and (screen_positive or has_hemo):
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="MODERATE",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="MONITOR"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class MultiSystemDysfunctionPattern(BasePattern):
    """Two or more of the six SOFA-style systems at grade 2 or above. Risk factors and metabolic derangements do not count, and systems that could not be assessed are not counted either way."""

    def __init__(self):
        super().__init__(name="Multi-system dysfunction (SOFA-style systems)")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        failing_organs = []

        # SOFA systems only. Counting all eleven detectors meant obesity,
        # hyperglycemia and chronic anemia added up to "critical multi-organ
        # failure"; 158 of the 952 baseline MOF-IMMEDIATE patients had fewer
        # than three SOFA systems at grade >= 2. Systems that could not be
        # assessed are not counted in either direction.
        for name in SOFA_SYSTEMS:
            assessment = organ_assessments.get(name)
            if assessment is not None and assessment.at_least(2):
                failing_organs.append(name)
                criteria.append(f"{name}: Grade {assessment.grade} ({assessment.description})")

        # >= 3 failing organs -> Critical MOF
        if len(failing_organs) >= 3:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="HIGH",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="IMMEDIATE"
            )
        elif len(failing_organs) == 2:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="MODERATE",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="URGENT"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class ReducedConsciousnessRespiratoryPattern(BasePattern):
    """Low recorded GCS alongside a respiratory flag. Airway, ventilation and sedation status are not in this data."""

    def __init__(self):
        super().__init__(name="Reduced consciousness with respiratory compromise")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        neuro = organ_assessments.get("Neurological")
        resp = organ_assessments.get("Respiratory")

        has_neuro = neuro is not None and neuro.at_least(2)
        has_resp = resp is not None and resp.at_least(1)

        if has_neuro:
            criteria.append(f"Reduced recorded consciousness ({neuro.description})")
        if has_resp:
            criteria.append(f"Respiratory flag in the same window ({resp.description})")

        if neuro is not None and neuro.grade == 3:  # GCS <= 8
            criteria.append("Recorded GCS <= 8; airway and sedation status are not in this data")
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="HIGH",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="IMMEDIATE"
            )
        elif has_neuro and has_resp:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="MODERATE",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="URGENT"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class NarrowPulsePressureHypotensionPattern(BasePattern):
    """Hypotension or an elevated shock index with a narrow pulse pressure and/or a respiratory flag. Bleeding, dehydration and cardiac causes cannot be separated here."""

    def __init__(self):
        super().__init__(name="Hypotension with narrow pulse pressure")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        hemo = organ_assessments.get("Hemodynamic")
        resp = organ_assessments.get("Respiratory")

        sbp = vitals.get('sbp_min') or vitals.get('sbp_mean') or vitals.get('sbp')
        dbp = vitals.get('dbp_min') or vitals.get('dbp_mean') or vitals.get('dbp')
        pulse_press = vitals.get('pulse_pressure')
        si = vitals.get('shock_index') or vitals.get('shock_index_max')

        def to_f(val):
            try:
                return float(val) if val is not None else None
            except:
                return None

        sbp = to_f(sbp)
        dbp = to_f(dbp)
        pulse_press = to_f(pulse_press)
        si = to_f(si)

        if pulse_press is None and sbp is not None and dbp is not None:
            pulse_press = sbp - dbp

        cfg = PATTERN_CONFIG['narrow_pulse_pressure']
        has_hypotension = hemo is not None and hemo.at_least(1)
        has_narrow_pp = pulse_press is not None and pulse_press <= cfg['pulse_pressure_cutoff']
        has_elevated_si = si is not None and si >= cfg['shock_index_cutoff']
        has_pulmonary_congestion = resp is not None and resp.at_least(cfg['min_resp_grade'])

        if has_hypotension:
            criteria.append(f"Hemodynamic flag present ({hemo.description})")
        if has_narrow_pp:
            criteria.append(f"Narrow pulse pressure ({pulse_press:.1f} mmHg <= {cfg['pulse_pressure_cutoff']} mmHg; narrow pulse pressure)")
        if has_elevated_si:
            criteria.append(f"Elevated shock index ({si:.2f} >= {cfg['shock_index_cutoff']})")
        if has_pulmonary_congestion:
            criteria.append(f"Respiratory flag in the same window ({resp.description})")

        # Full pattern: Hypotension + Narrow Pulse Pressure + Pulmonary Involvement
        if has_hypotension and has_narrow_pp and has_pulmonary_congestion:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="HIGH",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="IMMEDIATE"
            )
        elif (has_hypotension or has_elevated_si) and (has_narrow_pp or has_pulmonary_congestion):
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="MODERATE",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="URGENT"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class AnemiaHypotensionPattern(BasePattern):
    """Low hemoglobin with hypotension and/or tachycardia. There is no bleeding source, hemoglobin change or trauma record, so acute hemorrhage is not established."""

    def __init__(self):
        super().__init__(name="Anemia with hypotension and/or tachycardia")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        hemo = organ_assessments.get("Hemodynamic")
        hemat = organ_assessments.get("Hematologic")

        hgb = vitals.get('hemoglobin_min') or vitals.get('hemoglobin_mean') or vitals.get('hemoglobin')
        hr = vitals.get('heartrate_max') or vitals.get('heartrate_mean') or vitals.get('heartrate')
        map_val = vitals.get('meanbp_min') or vitals.get('meanbp_mean') or vitals.get('meanbp')
        si = vitals.get('shock_index') or vitals.get('shock_index_max')

        def to_f(v):
            try: return float(v) if v is not None else None
            except: return None

        hgb = to_f(hgb)
        hr = to_f(hr)
        map_val = to_f(map_val)
        si = to_f(si)

        cfg = PATTERN_CONFIG['anemia_hypotension']
        is_anemic = (hgb is not None and hgb < cfg['hgb_cutoff']) or (hemat is not None and hemat.at_least(2))
        is_hypotensive = (map_val is not None and map_val < cfg['map_cutoff']) or (hemo is not None and hemo.at_least(1))
        is_tachycardic = (hr is not None and hr >= cfg['hr_cutoff']) or (si is not None and si >= cfg['shock_index_cutoff'])

        if is_anemic:
            criteria.append(f"Low hemoglobin (Hgb {hgb if hgb is not None else 'N/A'} < {cfg['hgb_cutoff']} g/dL)")
        if is_hypotensive:
            criteria.append(f"Hypotension (MAP {map_val if map_val is not None else 'N/A'} < {cfg['map_cutoff']} mmHg)")
        if is_tachycardic:
            criteria.append(f"Tachycardia and/or high shock index (HR {hr if hr is not None else 'N/A'} >= {cfg['hr_cutoff']} bpm)")

        if is_anemic and is_hypotensive and is_tachycardic:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="HIGH",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="IMMEDIATE"
            )
        elif is_anemic and (is_hypotensive or is_tachycardic):
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="MODERATE",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="URGENT"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class ThrombocytopeniaCoagulopathyPattern(BasePattern):
    """Low platelets with a prolonged INR or PTT and another raised flag. Without D-dimer, fibrinogen, prothrombin time and a medication list, no DIC score is possible."""

    def __init__(self):
        super().__init__(name="Thrombocytopenia with coagulopathy")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        coag = organ_assessments.get("Coagulation")
        sirs = organ_assessments.get("SIRS/Lactate Screen")

        plt = vitals.get('platelets_min') or vitals.get('platelets_mean') or vitals.get('platelets')
        inr = vitals.get('inr_max') or vitals.get('inr_mean') or vitals.get('inr')
        ptt = vitals.get('ptt_max') or vitals.get('ptt_mean') or vitals.get('ptt')

        def to_f(v):
            try: return float(v) if v is not None else None
            except: return None

        plt = to_f(plt)
        inr = to_f(inr)
        ptt = to_f(ptt)

        cfg = PATTERN_CONFIG['thrombocytopenia_coagulopathy']
        has_thrombocytopenia = (plt is not None and plt < cfg['plt_cutoff']) or (coag is not None and coag.at_least(2))
        has_prolonged_coags = (inr is not None and inr >= cfg['inr_cutoff']) or (ptt is not None and ptt >= cfg['ptt_cutoff'])
        has_trigger = (sirs is not None and sirs.at_least(1)) or any(a.at_least(2) for a in organ_assessments.values())

        if has_thrombocytopenia:
            criteria.append(f"Low platelets (Platelets {plt if plt is not None else 'N/A'} < {cfg['plt_cutoff']} x10^9/L)")
        if has_prolonged_coags:
            criteria.append(f"Prolonged clotting times (INR {inr if inr is not None else 'N/A'}, PTT {ptt if ptt is not None else 'N/A'} s)")
        if has_trigger:
            criteria.append("Another system also flagged in the same window (a broad condition, not an established cause)")

        if has_thrombocytopenia and has_prolonged_coags and has_trigger:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="HIGH",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="IMMEDIATE"
            )
        elif has_thrombocytopenia and has_prolonged_coags:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="MODERATE",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="URGENT"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class ReducedConsciousnessPattern(BasePattern):
    """Recorded GCS between 9 and 14. That alone is not delirium: there is no CAM-ICU, RASS, sedation record or evidence of fluctuation."""

    def __init__(self):
        super().__init__(name="Reduced consciousness (GCS 9-14)")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        neuro = organ_assessments.get("Neurological")
        gcs = vitals.get('gcs_min') or vitals.get('gcs_mean') or vitals.get('gcs')

        def to_f(v):
            try: return float(v) if v is not None else None
            except: return None

        gcs = to_f(gcs)
        cfg = PATTERN_CONFIG['reduced_consciousness']

        # GCS 9-14 only. Delirium needs a validated assessment this data does not have.
        is_altered = (gcs is not None and cfg['gcs_min'] <= gcs <= cfg['gcs_max']) or \
                     (neuro is not None and neuro.grade in [1, 2])

        if is_altered:
            criteria.append(f"Reduced recorded consciousness (GCS {gcs if gcs is not None else 'documented'})")

        if is_altered:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="MODERATE",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="MONITOR"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class HypotensionWithVasopressorPattern(BasePattern):
    """Vasopressor support recorded in the window together with a low MAP and/or raised lactate. Doses, fluids and timing are unknown, so refractoriness cannot be judged."""

    def __init__(self):
        super().__init__(name="Hypotension recorded with vasopressor support")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        hemo = organ_assessments.get("Hemodynamic")

        vaso = vitals.get('vasopressor_6h')
        map_val = vitals.get('meanbp_min') or vitals.get('meanbp_mean') or vitals.get('meanbp')
        lactate = vitals.get('lactate_max') or vitals.get('lactate_mean') or vitals.get('lactate')

        def to_f(v):
            try: return float(v) if v is not None else None
            except: return None

        vaso = to_f(vaso)
        map_val = to_f(map_val)
        lactate = to_f(lactate)

        cfg = PATTERN_CONFIG['hypotension_vasopressor']
        on_vasopressors = vaso is not None and vaso >= 1.0
        has_hypotension = (map_val is not None and map_val < cfg['map_cutoff']) or (hemo is not None and hemo.at_least(2))
        has_high_lactate = lactate is not None and lactate >= cfg['lactate_cutoff']

        if on_vasopressors:
            criteria.append("Vasopressor support recorded in the window (drug, dose and timing unknown)")
        if has_hypotension:
            criteria.append(f"Low recorded MAP (MAP {map_val if map_val is not None else 'N/A'} < {cfg['map_cutoff']} mmHg)")
        if has_high_lactate:
            criteria.append(f"Raised lactate (Lactate {lactate:.1f} mmol/L >= {cfg['lactate_cutoff']} mmol/L)")

        if on_vasopressors and (has_hypotension or has_high_lactate):
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="HIGH",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="IMMEDIATE"
            )
        elif has_hypotension and has_high_lactate:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="MODERATE",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="URGENT"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class HypoxemiaWithoutHypercapniaPattern(BasePattern):
    """Low PaO2 or SaO2 without a raised PaCO2. The values are window extremes and may not come from one blood gas."""

    def __init__(self):
        super().__init__(name="Hypoxemia without hypercapnia")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        resp = organ_assessments.get("Respiratory")

        pao2 = vitals.get('pao2_min') or vitals.get('pao2_mean') or vitals.get('pao2')
        sao2 = vitals.get('sao2_min') or vitals.get('sao2_mean') or vitals.get('sao2')
        paco2 = vitals.get('paco2_max') or vitals.get('paco2_mean') or vitals.get('paco2')

        def to_f(v):
            try: return float(v) if v is not None else None
            except: return None

        pao2 = to_f(pao2)
        sao2 = to_f(sao2)
        paco2 = to_f(paco2)

        cfg = PATTERN_CONFIG['hypoxemia_no_hypercapnia']
        is_hypoxemic = (pao2 is not None and pao2 < cfg['pao2_cutoff']) or \
                       (sao2 is not None and sao2 < cfg['sao2_cutoff']) or \
                       (resp is not None and resp.at_least(2))
        is_normo_or_hypocapnic = paco2 is None or paco2 <= cfg['paco2_max']

        if is_hypoxemic:
            criteria.append(f"Low recorded oxygen value (PaO2 {pao2 if pao2 else 'N/A'}, SaO2 {sao2 if sao2 else 'N/A'}%)")
        if is_normo_or_hypocapnic and paco2 is not None:
            criteria.append(f"PaCO2 not raised (PaCO2 {paco2:.1f} mmHg <= {cfg['paco2_max']} mmHg)")

        if is_hypoxemic and is_normo_or_hypocapnic:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="HIGH" if pao2 is not None else "MODERATE",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="IMMEDIATE"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class HypercapniaAcidemiaPattern(BasePattern):
    """Raised PaCO2 with a low pH. The values are window extremes and may not come from one blood gas, and baseline CO2 is unknown."""

    def __init__(self):
        super().__init__(name="Hypercapnia with acidemia")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []

        paco2 = vitals.get('paco2_max') or vitals.get('paco2_mean') or vitals.get('paco2')
        ph = vitals.get('ph_min') or vitals.get('ph_mean') or vitals.get('ph')

        def to_f(v):
            try: return float(v) if v is not None else None
            except: return None

        paco2 = to_f(paco2)
        ph = to_f(ph)

        cfg = PATTERN_CONFIG['hypercapnia_acidemia']
        has_hypercapnia = paco2 is not None and paco2 >= cfg['paco2_cutoff']
        has_acidemia = ph is not None and ph < cfg['ph_cutoff']

        if has_hypercapnia:
            criteria.append(f"Raised PaCO2 (PaCO2 {paco2:.1f} mmHg >= {cfg['paco2_cutoff']} mmHg)")
        if has_acidemia:
            criteria.append(f"Low pH (pH {ph:.2f} < {cfg['ph_cutoff']})")

        if has_hypercapnia and has_acidemia:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="HIGH",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="IMMEDIATE"
            )
        elif has_hypercapnia:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="MODERATE",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="URGENT"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class CombinedHepaticRenalPattern(BasePattern):
    """Hepatic and renal flags together. Hepatorenal syndrome is a diagnosis of exclusion in cirrhosis and none of its exclusions can be checked here."""

    def __init__(self):
        super().__init__(name="Combined hepatic and renal dysfunction")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        hep = organ_assessments.get("Hepatic")
        renal = organ_assessments.get("Renal")
        hemo = organ_assessments.get("Hemodynamic")

        has_liver_injury = hep is not None and hep.at_least(2)
        has_renal_injury = renal is not None and renal.at_least(2)

        if has_liver_injury:
            criteria.append(f"Hepatic flag present ({hep.description})")
        if has_renal_injury:
            criteria.append(f"Renal dysfunction flag present ({renal.description})")

        if has_liver_injury and has_renal_injury:
            confidence = "HIGH" if (hemo is None or not hemo.at_least(3)) else "MODERATE"
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence=confidence,
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="IMMEDIATE"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class SurgicalAdmissionInstabilityPattern(BasePattern):
    """A surgical admission pathway (operating room, PACU or recovery) with physiological instability in the same window."""

    def __init__(self):
        super().__init__(name="Physiological instability after surgical admission")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []

        # Check surgical admission flags in features
        adm_pacu = vitals.get('admissiontype_PACU', 0)
        adm_or = vitals.get('admissiontype_Operating Room', 0)
        adm_rec = vitals.get('admissiontype_Recovery Room', 0)
        unit_sicu = vitals.get('unittype_SICU', 0)
        unit_csicu = vitals.get('unittype_CSICU', 0)

        is_surgical = bool(adm_pacu or adm_or or adm_rec or unit_sicu or unit_csicu)

        hemo = organ_assessments.get("Hemodynamic")
        resp = organ_assessments.get("Respiratory")
        hemat = organ_assessments.get("Hematologic")

        has_instability = any(
            a is not None and a.at_least(1)
            for a in [hemo, resp, hemat]
        )

        if is_surgical:
            criteria.append("Post-surgical admission pathway (OR / PACU / SICU / Recovery)")
        if has_instability:
            criteria.append("Physiological instability in the same window")

        if is_surgical and has_instability:
            max_g = max((a.grade for a in [hemo, resp, hemat] if a is not None and a.grade is not None), default=0)
            conf = "HIGH" if max_g >= 2 else "MODERATE"
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence=conf,
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="URGENT" if max_g >= 2 else "MONITOR"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class SevereAcidemiaPattern(BasePattern):
    """pH below the severe cutoff, with or without a raised lactate. The cause is not in this data."""

    def __init__(self):
        super().__init__(name="Severe acidemia")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        ph = vitals.get('ph_min') or vitals.get('ph_mean') or vitals.get('ph')
        lactate = vitals.get('lactate_max') or vitals.get('lactate_mean') or vitals.get('lactate')
        metab = organ_assessments.get("Metabolic")

        def to_f(v):
            try: return float(v) if v is not None else None
            except: return None

        ph = to_f(ph)
        lactate = to_f(lactate)

        cfg = PATTERN_CONFIG['severe_acidemia']
        is_severe_ph = ph is not None and ph < cfg['ph_cutoff']
        is_metab_grade3 = metab is not None and metab.grade == 3

        if is_severe_ph:
            criteria.append(f"Severe acidemia (pH {ph:.2f} < {cfg['ph_cutoff']}; severe cutoff)")
        if lactate is not None and lactate >= 4.0:
            criteria.append(f"Raised lactate in the same window (Lactate {lactate:.1f} mmol/L)")

        if is_severe_ph or is_metab_grade3:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="HIGH",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="IMMEDIATE"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )


class HyperglycemiaAcidemiaPattern(BasePattern):
    """Marked hyperglycemia with acidemia and/or hypernatremia. Without ketones, bicarbonate, anion gap and osmolality this is not DKA or a hyperosmolar state."""

    def __init__(self):
        super().__init__(name="Hyperglycemia with acidemia and/or hypernatremia")

    def evaluate(
        self,
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any]
    ) -> PatternMatch:
        criteria: List[str] = []
        glu = vitals.get('glucose_max') or vitals.get('glucose_mean') or vitals.get('glucose')
        ph = vitals.get('ph_min') or vitals.get('ph_mean') or vitals.get('ph')
        na = vitals.get('sodium_mean') or vitals.get('sodium_max') or vitals.get('sodium')

        def to_f(v):
            try: return float(v) if v is not None else None
            except: return None

        glu = to_f(glu)
        ph = to_f(ph)
        na = to_f(na)

        cfg = PATTERN_CONFIG['hyperglycemia_acidemia']
        is_marked_hyperglycemia = glu is not None and glu >= cfg['glucose_cutoff']
        has_acidosis = ph is not None and ph < 7.30
        has_hypernatremia = na is not None and na >= 145.0

        if is_marked_hyperglycemia:
            criteria.append(f"Marked hyperglycemia (Glucose {glu:.0f} mg/dL >= {cfg['glucose_cutoff']} mg/dL)")
        if has_acidosis:
            criteria.append(f"Low pH (pH {ph:.2f} < 7.30)")
        if has_hypernatremia:
            criteria.append(f"Raised sodium (Sodium {na:.1f} mmol/L)")

        if is_marked_hyperglycemia and (has_acidosis or has_hypernatremia):
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="HIGH",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="IMMEDIATE"
            )
        elif is_marked_hyperglycemia:
            return PatternMatch(
                pattern_name=self.name,
                detected=True,
                confidence="MODERATE",
                diagnostic_criteria_met=criteria,
                clinical_recommendation=flag_for_review(self.name, "; ".join(criteria)),
                urgency_tier="URGENT"
            )

        return PatternMatch(
            pattern_name=self.name,
            detected=False,
            confidence="NONE",
            diagnostic_criteria_met=[],
            clinical_recommendation=no_flag(self.name),
            urgency_tier="ROUTINE"
        )

