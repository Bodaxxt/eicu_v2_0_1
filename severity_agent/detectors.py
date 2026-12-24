"""Rule-based flags over six-hour aggregates.

Eleven rules grade recorded values 0-3, or report insufficient data when
their inputs are absent. Some thresholds are borrowed from published tables
(SOFA platelet and bilirubin bands, SIRS criteria, GCS), but none of these
rules implements a guideline diagnosis: the cohort has no infection source,
FiO2, PEEP, imaging, baseline creatinine or medication list. Names and
outputs therefore describe the recorded finding, and every raised flag asks
for clinician review instead of recommending treatment.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
import math
import logging

from severity_agent.config import (
    RESPIRATORY_CONFIG,
    HEMODYNAMIC_CONFIG,
    RENAL_CONFIG,
    NEUROLOGICAL_CONFIG,
    SIRS_LACTATE_CONFIG,
    HEPATIC_CONFIG,
    COAGULATION_CONFIG,
    METABOLIC_CONFIG,
    ENDOCRINE_CONFIG,
    HEMATOLOGIC_CONFIG,
    NUTRITIONAL_CONFIG
)
from severity_agent.clinical_language import system_action

logger = logging.getLogger(__name__)


@dataclass
class OrganAssessment:
    """Standardized physiological assessment for a single organ system."""
    organ_name: str
    # 0: Normal, 1: Mild, 2: Moderate, 3: Severe/Failure.
    # None means NOT ASSESSED. Phase 2 made that a state of its own: the
    # detectors used to return grade 0 with a reassuring description when
    # their inputs were absent, so "no lactate, no creatinine, no GCS"
    # read on screen exactly like a healthy organ.
    grade: Optional[int]
    description: str
    clinical_evidence: List[str] = field(default_factory=list)
    guideline_reference: str = ""
    missing_indicators: List[str] = field(default_factory=list)
    suggested_action: str = ""
    status: str = "assessed"  # "assessed" | "insufficient_data"

    def at_least(self, n: int) -> bool:
        """Evidence of injury at grade >= n. Unknown is not evidence."""
        return self.grade is not None and self.grade >= n

    @property
    def is_compromised(self) -> bool:
        """Indicates whether the organ system shows any non-trivial injury."""
        return self.at_least(1)

    @property
    def is_critical(self) -> bool:
        """Indicates acute severe organ failure."""
        return self.at_least(2)


class BaseOrganDetector(ABC):
    """Abstract base class for all organ system detectors."""

    def __init__(self, name: str, guideline: str):
        self.name = name
        self.guideline = guideline

    @abstractmethod
    def assess(self, vitals: Dict[str, Any]) -> OrganAssessment:
        """
        Evaluate patient vital signs and laboratory measurements.
        
        Args:
            vitals: Dictionary containing raw patient physiological features.
            
        Returns:
            OrganAssessment containing the injury grade and clinical rationale.
        """
        pass

    def _insufficient(self, missing: List[str], needed: str) -> OrganAssessment:
        return OrganAssessment(
            organ_name=self.name, grade=None, status="insufficient_data",
            description="Insufficient data — not assessed",
            clinical_evidence=[f"Cannot assess {self.name.lower()} status: {needed} not recorded "
                               f"in the observation window. Absence of data is not a normal result."],
            guideline_reference=self.guideline, missing_indicators=missing,
            suggested_action="Obtain the missing measurement before relying on this system.")

    @staticmethod
    def _get_val(vitals: Dict[str, Any], *keys: str) -> Optional[float]:
        """Safely extract the first available numeric value from multiple possible keys."""
        for k in keys:
            if k in vitals:
                val = vitals[k]
                if val is not None and not (isinstance(val, float) and math.isnan(val)):
                    try:
                        return float(val)
                    except (ValueError, TypeError):
                        continue
        return None


class RespiratoryDetector(BaseOrganDetector):
    """
    Evaluates pulmonary oxygenation, ventilation reserve, and oxygenation criteria.
    """

    def __init__(self):
        super().__init__(name="Respiratory", guideline="SaO2/PaO2/respiratory-rate thresholds; no FiO2, PEEP or imaging")

    def assess(self, vitals: Dict[str, Any]) -> OrganAssessment:
        evidence: List[str] = []
        missing: List[str] = []
        grade = 0

        # Retrieve relevant features
        sao2 = self._get_val(vitals, 'sao2_min', 'sao2_mean', 'sao2', 'o2sat')
        pao2 = self._get_val(vitals, 'pao2_min', 'pao2_mean', 'pao2')
        # Cohort names first (respiration_*); resprate_* stays as a fallback
        # for hand-written dicts. o2_reserve is deliberately not read: in the
        # CSV it is sao2_mean - sao2_min, so a small value means stable
        # oxygenation, and the old "< 20 = depleted reserve" rule graded
        # 1,544 of 1,629 patients as moderate respiratory failure.
        rr = self._get_val(vitals, 'respiration_max', 'resprate_max', 'respiration_mean', 'resprate_mean')
        rr_min = self._get_val(vitals, 'respiration_min', 'resprate_min')

        if sao2 is None:
            missing.append("sao2")
        if pao2 is None:
            missing.append("pao2")
        if rr is None and rr_min is None:
            missing.append("respiration_rate")
        if sao2 is None and pao2 is None and rr is None and rr_min is None:
            return self._insufficient(missing, "SaO2, PaO2 and respiratory rate")

        cfg = RESPIRATORY_CONFIG

        # Grade 3: Severe hypoxemic failure / impending respiratory arrest / apnea
        if (sao2 is not None and sao2 < cfg['sao2_grade3']) or \
           (pao2 is not None and pao2 < cfg['pao2_grade3']) or \
           (rr is not None and (rr >= cfg['rr_high_grade3'] or rr < cfg['rr_low_grade3'])) or \
           (rr_min is not None and rr_min < cfg['rr_low_grade3']):
            grade = 3
            if sao2 is not None and sao2 < cfg['sao2_grade3']:
                evidence.append(f"Severe hypoxemia (SaO2 {sao2:.1f}% < {cfg['sao2_grade3']}%)")
            if pao2 is not None and pao2 < cfg['pao2_grade3']:
                evidence.append(f"Severe gas exchange compromise (PaO2 {pao2:.1f} mmHg < {cfg['pao2_grade3']} mmHg)")
            if rr is not None and rr >= cfg['rr_high_grade3']:
                evidence.append(f"Severe tachypnea / work of breathing (RR {rr:.1f} >= {cfg['rr_high_grade3']})")
            if (rr is not None and rr < cfg['rr_low_grade3']) or (rr_min is not None and rr_min < cfg['rr_low_grade3']):
                val = rr_min if rr_min is not None and rr_min < cfg['rr_low_grade3'] else rr
                evidence.append(f"Respiratory exhaustion / bradypnea (RR {val:.1f} < {cfg['rr_low_grade3']})")

        # Grade 2: significant recorded hypoxemia (not ARDS; no FiO2/PEEP/imaging)
        elif (sao2 is not None and sao2 < cfg['sao2_grade2']) or \
             (pao2 is not None and pao2 < cfg['pao2_grade2']) or \
             (rr is not None and rr >= cfg['rr_high_grade2']):
            grade = 2
            if sao2 is not None and sao2 < cfg['sao2_grade2']:
                evidence.append(f"Moderate hypoxemia (SaO2 {sao2:.1f}% < {cfg['sao2_grade2']}%)")
            if pao2 is not None and pao2 < cfg['pao2_grade2']:
                evidence.append(f"Moderate hypoxemia by PaO2 (PaO2 {pao2:.1f} mmHg < {cfg['pao2_grade2']} mmHg)")
            if rr is not None and rr >= cfg['rr_high_grade2']:
                evidence.append(f"Marked tachypnea (RR {rr:.1f} >= {cfg['rr_high_grade2']})")

        # Grade 1: Mild hypoxemia or mild tachypnea
        elif (sao2 is not None and sao2 < cfg['sao2_grade1']) or \
             (pao2 is not None and pao2 < cfg['pao2_grade1']) or \
             (rr is not None and rr >= cfg['rr_high_grade1']):
            grade = 1
            if sao2 is not None and sao2 < cfg['sao2_grade1']:
                evidence.append(f"Mild hypoxemia (SaO2 {sao2:.1f}% < {cfg['sao2_grade1']}%)")
            if pao2 is not None and pao2 < cfg['pao2_grade1']:
                evidence.append(f"Mild gas exchange impairment (PaO2 {pao2:.1f} mmHg < {cfg['pao2_grade1']} mmHg)")
            if rr is not None and rr >= cfg['rr_high_grade1']:
                evidence.append(f"Mild tachypnea (RR {rr:.1f} >= {cfg['rr_high_grade1']})")
        else:
            evidence.append("Adequate oxygenation and respiratory mechanics within normal range.")

        descriptions = {
            0: "No respiratory flag on recorded values",
            1: "Mild Respiratory Compromise / Hypoxemia",
            2: "Moderate hypoxemia and/or tachypnea",
            3: "Severe hypoxemia and/or abnormal respiratory rate"
        }

        return OrganAssessment(
            organ_name=self.name,
            grade=grade,
            description=descriptions[grade],
            clinical_evidence=evidence,
            guideline_reference=self.guideline,
            missing_indicators=missing,
            suggested_action=system_action(self.name, grade)
        )


class HemodynamicDetector(BaseOrganDetector):
    """
    Evaluates systemic perfusion pressure, vasomotor stability, and shock states.
    """

    def __init__(self):
        super().__init__(name="Hemodynamic", guideline="Blood-pressure, heart-rate and shock-index thresholds")

    def assess(self, vitals: Dict[str, Any]) -> OrganAssessment:
        evidence: List[str] = []
        missing: List[str] = []
        grade = 0

        map_val = self._get_val(vitals, 'meanbp_min', 'meanbp_mean', 'meanbp', 'systemicmean')
        sbp = self._get_val(vitals, 'sbp_min', 'sbp_mean', 'systolicbp', 'sbp')
        sbp_max = self._get_val(vitals, 'sbp_max', 'systolicbp_max')
        hr = self._get_val(vitals, 'heartrate_max', 'heartrate_mean', 'heartrate')
        si = self._get_val(vitals, 'shock_index', 'shock_index_max')
        vasopressor = self._get_val(vitals, 'vasopressor_6h')

        # Fallback calculation of Shock Index if missing
        if si is None and hr is not None and sbp is not None and sbp > 0:
            si = hr / sbp

        if map_val is None:
            missing.append("meanbp")
        if sbp is None and sbp_max is None:
            missing.append("sbp")
        if hr is None:
            missing.append("heartrate")
        if map_val is None and sbp is None and sbp_max is None and hr is None:
            return self._insufficient(missing, "blood pressure and heart rate")

        cfg = HEMODYNAMIC_CONFIG

        # Grade 3: Severe uncompensated shock / cardiovascular collapse
        if (map_val is not None and map_val < cfg['map_grade3']) or \
           (sbp is not None and sbp < cfg['sbp_grade3']) or \
           (si is not None and si > cfg['shock_index_grade3']) or \
           (vasopressor == 1 and map_val is not None and map_val < cfg['map_grade2']) or \
           (hr is not None and hr < cfg['hr_low_grade3']):
            grade = 3
            if map_val is not None and map_val < cfg['map_grade3']:
                evidence.append(f"Profound hypotension (MAP {map_val:.1f} mmHg < {cfg['map_grade3']} mmHg)")
            if sbp is not None and sbp < cfg['sbp_grade3']:
                evidence.append(f"Refractory hypotension (SBP {sbp:.1f} mmHg < {cfg['sbp_grade3']} mmHg)")
            if si is not None and si > cfg['shock_index_grade3']:
                evidence.append(f"Critical shock index (SI {si:.2f} > {cfg['shock_index_grade3']})")
            if vasopressor == 1 and map_val is not None and map_val < cfg['map_grade2']:
                evidence.append(f"Hypotension despite vasopressor support (MAP {map_val:.1f} mmHg on vasopressors; SOFA cardiovascular bands)")
            if hr is not None and hr < cfg['hr_low_grade3']:
                evidence.append(f"Severe bradycardia / impending asystole (HR {hr:.1f} < {cfg['hr_low_grade3']} bpm)")

        # Grade 2: Uncompensated shock / hypotension failing perfusion goals / Hypertensive crisis
        elif (map_val is not None and map_val < cfg['map_grade2']) or \
             (sbp is not None and sbp < cfg['sbp_grade2']) or \
             (si is not None and si > cfg['shock_index_grade2']) or \
             (hr is not None and hr >= cfg['hr_high_grade2']) or \
             (vasopressor == 1) or \
             (sbp_max is not None and sbp_max >= cfg['sbp_severe_hypertension_grade2']):
            grade = 2
            if sbp_max is not None and sbp_max >= cfg['sbp_severe_hypertension_grade2']:
                evidence.append(f"Extreme hypertension (SBP {sbp_max:.1f} >= {cfg['sbp_severe_hypertension_grade2']} mmHg)")
            if vasopressor == 1:
                evidence.append("Receiving vasopressor support in the observation window (SOFA cardiovascular >= 2)")
            if map_val is not None and map_val < cfg['map_grade2']:
                evidence.append(f"MAP below 65 mmHg (MAP {map_val:.1f} mmHg < {cfg['map_grade2']} mmHg)")
            if sbp is not None and sbp < cfg['sbp_grade2']:
                evidence.append(f"Hypotension (SBP {sbp:.1f} mmHg < {cfg['sbp_grade2']} mmHg)")
            if si is not None and si > cfg['shock_index_grade2']:
                evidence.append(f"Elevated shock index (SI {si:.2f} > {cfg['shock_index_grade2']})")
            if hr is not None and hr >= cfg['hr_high_grade2']:
                evidence.append(f"Marked tachycardia (HR {hr:.1f} >= {cfg['hr_high_grade2']} bpm)")

        # Grade 1: Borderline perfusion / compensated shock
        elif (map_val is not None and map_val < cfg['map_grade1']) or \
             (sbp is not None and sbp < cfg['sbp_grade1']) or \
             (si is not None and si > cfg['shock_index_grade1']) or \
             (sbp_max is not None and sbp_max >= cfg['sbp_severe_hypertension_grade1']) or \
             (hr is not None and hr >= cfg['hr_high_grade1']):
            grade = 1
            if map_val is not None and map_val < cfg['map_grade1']:
                evidence.append(f"Borderline perfusion pressure (MAP {map_val:.1f} mmHg < {cfg['map_grade1']} mmHg)")
            if sbp is not None and sbp < cfg['sbp_grade1']:
                evidence.append(f"Borderline SBP ({sbp:.1f} mmHg < {cfg['sbp_grade1']} mmHg)")
            if si is not None and si > cfg['shock_index_grade1']:
                evidence.append(f"Borderline shock index (SI {si:.2f} > {cfg['shock_index_grade1']})")
            if hr is not None and hr >= cfg['hr_high_grade1']:
                evidence.append(f"Mild tachycardia (HR {hr:.1f} >= {cfg['hr_high_grade1']} bpm)")
            if sbp_max is not None and sbp_max >= cfg['sbp_severe_hypertension_grade1']:
                # DECISION NEEDED (Abdallah / clinical supervisor): severe
                # hypertension without end-organ evidence is hypertensive
                # urgency, not cardiovascular failure (ACC/AHA 2017; SOFA
                # does not score hypertension at all), so it flags at grade 1
                # instead of the old grade 2. Confirm whether it should move
                # the triage tier on its own.
                evidence.append(f"Severe hypertension without recorded end-organ damage (SBP {sbp_max:.1f} >= {cfg['sbp_severe_hypertension_grade1']} mmHg; flag for review, not organ failure)")
        else:
            evidence.append("Hemodynamics stable; perfusion pressure within target clinical range.")

        descriptions = {
            0: "No hemodynamic flag on recorded values",
            1: "Borderline blood pressure and/or heart rate",
            2: "Hypotension, vasopressor support, or marked tachycardia",
            3: "Severe hypotension and/or extreme heart rate"
        }

        return OrganAssessment(
            organ_name=self.name,
            grade=grade,
            description=descriptions[grade],
            clinical_evidence=evidence,
            guideline_reference=self.guideline,
            missing_indicators=missing,
            suggested_action=system_action(self.name, grade)
        )


class RenalDetector(BaseOrganDetector):
    """
    Evaluates acute kidney injury and nitrogenous waste accumulation.
    """

    def __init__(self):
        super().__init__(name="Renal", guideline="SOFA-style creatinine bands and six-hour urine; no baseline")

    def assess(self, vitals: Dict[str, Any]) -> OrganAssessment:
        evidence: List[str] = []
        missing: List[str] = []
        grade = 0

        cr = self._get_val(vitals, 'creatinine_max', 'creatinine_mean', 'creatinine')
        bun = self._get_val(vitals, 'bun_max', 'bun_mean', 'bun')
        urine_rate = self._get_val(vitals, 'urine_rate_ml_kg_h')
        urine_total = self._get_val(vitals, 'total_urine_6h')

        if cr is None:
            missing.append("creatinine")
        if bun is None:
            missing.append("bun")
        if urine_rate is None:
            missing.append("urine_output")
        if cr is None and bun is None and urine_rate is None:
            return self._insufficient(missing, "creatinine, BUN and recorded urine output")
        # Urine grading is capped on purpose. KDIGO needs <0.5 mL/kg/h for
        # 6-12 h for stage 1, >=12 h for stage 2, and <0.3 for >=24 h or
        # anuria >=12 h for stage 3. This cohort observes six hours, so a
        # urine rate alone cannot carry stage 3 however low it looks, and
        # BUN alone is not renal failure either (GI bleeding, steroids,
        # catabolism). Creatinine keeps the SOFA renal bands.
        # DECISION NEEDED: a *recorded* 0 mL over six hours grades 2 here.

        cfg = RENAL_CONFIG

        # Grade 3: high recorded creatinine band (not a KDIGO stage; no baseline)
        if (cr is not None and cr >= cfg['cr_grade3']):
            grade = 3
            if cr is not None and cr >= cfg['cr_grade3']:
                evidence.append(f"Creatinine in the highest SOFA-style band (Creatinine {cr:.2f} mg/dL >= {cfg['cr_grade3']} mg/dL)")
            if bun is not None and bun >= cfg['bun_grade3']:
                evidence.append(f"Severe azotemia (BUN {bun:.1f} mg/dL >= {cfg['bun_grade3']} mg/dL)")

        # Grade 2: raised recorded creatinine band
        elif (cr is not None and cr >= cfg['cr_grade2']) or \
             (bun is not None and bun >= cfg['bun_grade2']) or \
             (urine_rate is not None and urine_rate == 0):
            grade = 2
            if cr is not None and cr >= cfg['cr_grade2']:
                evidence.append(f"Creatinine in a high SOFA-style band (Creatinine {cr:.2f} mg/dL >= {cfg['cr_grade2']} mg/dL)")
            if bun is not None and bun >= cfg['bun_grade2']:
                evidence.append(f"Azotemia (BUN {bun:.1f} mg/dL >= {cfg['bun_grade2']} mg/dL)")
            if urine_rate is not None and urine_rate == 0:
                evidence.append("No urine output recorded over six hours (recorded 0 mL, not a missing chart; anuria staging would need >=12 h)")

        # Grade 1: mild creatinine elevation or low recorded urine
        elif (cr is not None and cr >= cfg['cr_grade1']) or \
             (bun is not None and bun >= cfg['bun_grade1']) or \
             (urine_rate is not None and urine_rate <= cfg['urine_rate_grade1']):
            grade = 1
            if cr is not None and cr >= cfg['cr_grade1']:
                evidence.append(f"Raised creatinine (Creatinine {cr:.2f} mg/dL >= {cfg['cr_grade1']} mg/dL)")
            if bun is not None and bun >= cfg['bun_grade1']:
                evidence.append(f"Mild azotemia (BUN {bun:.1f} mg/dL >= {cfg['bun_grade1']} mg/dL)")
            if urine_rate is not None and urine_rate <= cfg['urine_rate_grade1']:
                evidence.append(f"Oliguria over the six-hour window (Urine rate {urine_rate:.2f} ml/kg/h <= {cfg['urine_rate_grade1']}; the only urine criterion six hours can support)")
        else:
            evidence.append("Renal clearance markers within acceptable baseline.")

        descriptions = {
            0: "No renal flag on recorded values",
            1: "Mild renal dysfunction flag",
            2: "Moderate renal dysfunction flag",
            3: "Severe renal dysfunction flag"
        }

        return OrganAssessment(
            organ_name=self.name,
            grade=grade,
            description=descriptions[grade],
            clinical_evidence=evidence,
            guideline_reference=self.guideline,
            missing_indicators=missing,
            suggested_action=system_action(self.name, grade)
        )


class NeurologicalDetector(BaseOrganDetector):
    """
    Evaluates level of consciousness and airway protective reflex competency.
    """

    def __init__(self):
        super().__init__(name="Neurological", guideline="Glasgow Coma Scale value only")

    def assess(self, vitals: Dict[str, Any]) -> OrganAssessment:
        evidence: List[str] = []
        missing: List[str] = []
        grade = 0

        gcs = self._get_val(vitals, 'gcs_min', 'gcs_mean', 'gcs', 'gcstotal')

        if gcs is None:
            missing.append("gcs")
            return self._insufficient(missing, "GCS")

        cfg = NEUROLOGICAL_CONFIG

        # Grade 3: GCS <= 8 (Severe coma / loss of airway reflexes)
        if gcs <= cfg['gcs_grade3']:
            grade = 3
            evidence.append(f"Low recorded GCS (GCS {gcs:.0f} <= {cfg['gcs_grade3']:.0f}); Airway and sedation status are not recorded here.")

        # Grade 2: GCS 9 - 12 (Moderate impairment / obtundation)
        elif gcs <= cfg['gcs_grade2']:
            grade = 2
            evidence.append(f"Reduced recorded GCS (GCS {gcs:.0f} <= {cfg['gcs_grade2']:.0f})")

        # Grade 1: GCS 13 - 14 (Mild confusion / encephalopathy)
        elif gcs <= cfg['gcs_grade1']:
            grade = 1
            evidence.append(f"Slightly reduced recorded GCS (sedation not recorded) (GCS {gcs:.0f} <= {cfg['gcs_grade1']:.0f})")
        else:
            evidence.append(f"Fully conscious / intact airway reflexes (GCS {gcs:.0f})")

        descriptions = {
            0: "GCS 15 recorded",
            1: "GCS 13-14 recorded",
            2: "GCS 9-12 recorded",
            3: "GCS <= 8 recorded (airway status unknown)"
        }

        return OrganAssessment(
            organ_name=self.name,
            grade=grade,
            description=descriptions[grade],
            clinical_evidence=evidence,
            guideline_reference=self.guideline,
            missing_indicators=missing,
            suggested_action=system_action(self.name, grade)
        )


class SirsLactateScreen(BaseOrganDetector):
    """
    Evaluates Systemic Inflammatory Response Syndrome (SIRS) and septic metabolic stress.
    """

    def __init__(self):
        super().__init__(name="SIRS/Lactate Screen", guideline="SIRS criteria plus lactate; no infection data")

    def assess(self, vitals: Dict[str, Any]) -> OrganAssessment:
        evidence: List[str] = []
        missing: List[str] = []
        grade = 0

        # Both ends matter: taking temperature_max first hid hypothermia,
        # and wbc_max alone hid leukopenia.
        temp_max = self._get_val(vitals, 'temperature_max', 'temperature_mean', 'temperature')
        temp_min = self._get_val(vitals, 'temperature_min', 'temperature_mean', 'temperature')
        hr = self._get_val(vitals, 'heartrate_max', 'heartrate_mean', 'heartrate')
        rr = self._get_val(vitals, 'respiration_max', 'resprate_max', 'respiration_mean', 'resprate_mean')
        wbc_max = self._get_val(vitals, 'wbc_max', 'wbc_mean', 'wbc')
        wbc_min = self._get_val(vitals, 'wbc_min', 'wbc_mean', 'wbc')
        lactate = self._get_val(vitals, 'lactate_max', 'lactate_mean', 'lactate')

        cfg = SIRS_LACTATE_CONFIG

        # Count SIRS criteria fulfilled
        sirs_count = 0
        sirs_details = []

        if temp_max is not None or temp_min is not None:
            if temp_max is not None and temp_max > cfg['temp_high']:
                sirs_count += 1
                sirs_details.append(f"Fever ({temp_max:.1f} °C > {cfg['temp_high']} °C)")
            elif temp_min is not None and temp_min < cfg['temp_low']:
                sirs_count += 1
                sirs_details.append(f"Hypothermia ({temp_min:.1f} °C < {cfg['temp_low']} °C)")
        else:
            missing.append("temperature")

        if hr is not None:
            if hr > cfg['hr_sirs']:
                sirs_count += 1
                sirs_details.append(f"Tachycardia ({hr:.1f} bpm > {cfg['hr_sirs']} bpm)")
        else:
            missing.append("heartrate")

        if rr is not None:
            if rr > cfg['rr_sirs']:
                sirs_count += 1
                sirs_details.append(f"Tachypnea ({rr:.1f} /min > {cfg['rr_sirs']} /min)")
        else:
            missing.append("respiration_rate")

        if wbc_max is not None or wbc_min is not None:
            if wbc_max is not None and wbc_max > cfg['wbc_high']:
                sirs_count += 1
                sirs_details.append(f"Leukocytosis ({wbc_max:.1f} > {cfg['wbc_high']} x10^9/L)")
            elif wbc_min is not None and wbc_min < cfg['wbc_low']:
                sirs_count += 1
                sirs_details.append(f"Leukopenia ({wbc_min:.1f} < {cfg['wbc_low']} x10^9/L)")
        else:
            missing.append("wbc")

        if lactate is None:
            missing.append("lactate")
        observable = sum(x is not None for x in
                         (temp_max if temp_max is not None else temp_min, hr, rr,
                          wbc_max if wbc_max is not None else wbc_min))
        if observable < 2 and lactate is None:
            return self._insufficient(missing, "at least two SIRS components or a lactate")

        # Grading logic based on SIRS burden and tissue hypoperfusion (lactate)
        # Grade 3: hypotension with hyperlactatemia threshold / Severe cellular dysoxia
        if (lactate is not None and lactate >= cfg['lactate_grade3']) or \
           (sirs_count >= 2 and lactate is not None and lactate >= cfg['lactate_grade2']):
            grade = 3
            evidence.append(f"High lactate (Lactate {lactate:.1f} mmol/L)")
            evidence.extend(sirs_details)

        # Grade 2: Sepsis with suspected organ hypoperfusion
        elif (sirs_count >= 2 and lactate is not None and lactate >= cfg['lactate_grade1']) or \
             (lactate is not None and lactate >= cfg['lactate_grade2']) or \
             (sirs_count >= 3):
            grade = 2
            if lactate is not None and lactate >= cfg['lactate_grade1']:
                evidence.append(f"Raised lactate (Lactate {lactate:.1f} mmol/L >= {cfg['lactate_grade1']})")
            evidence.extend(sirs_details)

        # Grade 1: SIRS Positive (2+ criteria) without severe hyperlactatemia
        elif sirs_count >= 2 or (lactate is not None and lactate >= cfg['lactate_grade1']):
            grade = 1
            if sirs_count >= 2:
                evidence.append(f"SIRS criteria positive ({sirs_count}/4 criteria met)")
            if lactate is not None and lactate >= cfg['lactate_grade1']:
                evidence.append(f"Mild hyperlactatemia (Lactate {lactate:.1f} mmol/L)")
            evidence.extend(sirs_details)
        else:
            evidence.append("No active systemic inflammatory response syndrome (SIRS criteria < 2).")

        descriptions = {
            0: "SIRS/lactate screen negative on available data",
            1: "SIRS criteria met and/or mildly raised lactate",
            2: "High SIRS burden and/or raised lactate (infection unknown)",
            3: "High lactate with or without SIRS criteria (cause unknown)"
        }

        actions = {
            0: system_action(self.name, 0),
            1: system_action(self.name, 1),
            2: system_action(self.name, 2),
            3: system_action(self.name, 3),
        }

        return OrganAssessment(
            organ_name=self.name,
            grade=grade,
            description=descriptions[grade],
            clinical_evidence=evidence,
            guideline_reference=self.guideline,
            missing_indicators=missing,
            suggested_action=actions[grade]
        )


class HepaticDetector(BaseOrganDetector):
    """
    Evaluates acute liver injury, cholestasis, and impaired hepatic protein synthesis.
    """

    def __init__(self):
        super().__init__(name="Hepatic", guideline="SOFA bilirubin bands; bilirubin absent in this cohort")

    def assess(self, vitals: Dict[str, Any]) -> OrganAssessment:
        evidence: List[str] = []
        missing: List[str] = []
        grade = 0

        bili = self._get_val(vitals, 'bilirubin_max', 'bilirubin_mean', 'bilirubin', 'total_bilirubin')
        inr = self._get_val(vitals, 'inr_max', 'inr_mean', 'inr')

        if bili is None:
            missing.append("bilirubin")
        if inr is None:
            missing.append("inr")
        if bili is None:
            # SOFA grades the liver on bilirubin alone, and INR rises with
            # warfarin and vitamin K deficiency as readily as with liver
            # failure. The cohort has no bilirubin column at all, so the
            # honest answer here is "not assessed", every time, rather than
            # grading a liver from an anticoagulation test.
            return self._insufficient(missing, "bilirubin (INR alone does not grade the liver)")

        cfg = HEPATIC_CONFIG

        # Grade 3: Severe hepatic failure / SOFA Liver Grade 3-4 / Fulminant coagulopathy
        if (bili is not None and bili >= cfg['bili_grade3']):
            grade = 3
            if bili is not None and bili >= cfg['bili_grade3']:
                evidence.append(f"Severe hyperbilirubinemia (Bilirubin {bili:.1f} mg/dL >= {cfg['bili_grade3']} mg/dL; SOFA Liver 3-4)")
            if inr is not None and inr >= cfg['inr_grade3']:
                evidence.append(f"High INR recorded with bilirubin (INR {inr:.2f} >= {cfg['inr_grade3']})")

        # Grade 2: Moderate hepatic dysfunction / SOFA Liver Grade 2
        elif (bili is not None and bili >= cfg['bili_grade2']):
            grade = 2
            if bili is not None and bili >= cfg['bili_grade2']:
                evidence.append(f"Moderate hyperbilirubinemia (Bilirubin {bili:.1f} mg/dL >= {cfg['bili_grade2']} mg/dL; SOFA Liver 2)")
            if inr is not None and inr >= cfg['inr_grade2']:
                evidence.append(f"Impaired synthetic coagulopathy (INR {inr:.2f} >= {cfg['inr_grade2']})")

        # Grade 1: Mild liver stress / early jaundice / cholestasis
        elif (bili is not None and bili >= cfg['bili_grade1']):
            grade = 1
            if bili is not None and bili >= cfg['bili_grade1']:
                evidence.append(f"Mild hyperbilirubinemia (Bilirubin {bili:.1f} mg/dL >= {cfg['bili_grade1']} mg/dL)")
            if inr is not None and inr >= cfg['inr_grade1']:
                evidence.append(f"Mild INR elevation of hepatic origin (INR {inr:.2f} >= {cfg['inr_grade1']})")
        else:
            evidence.append("Hepatic synthetic clearance and bilirubin levels within acceptable physiological limits.")

        descriptions = {
            0: "Normal Hepatic Function",
            1: "Mild Hepatic Stress / Cholestasis",
            2: "Moderate Hepatic Dysfunction (SOFA Liver Grade 2)",
            3: "High bilirubin band (SOFA liver 3-4 range)"
        }

        actions = {
            0: system_action(self.name, 0),
            1: system_action(self.name, 1),
            2: system_action(self.name, 2),
            3: system_action(self.name, 3),
        }

        return OrganAssessment(
            organ_name=self.name,
            grade=grade,
            description=descriptions[grade],
            clinical_evidence=evidence,
            guideline_reference=self.guideline,
            missing_indicators=missing,
            suggested_action=actions[grade]
        )


class CoagulationDetector(BaseOrganDetector):
    """
    Evaluates platelet consumption, consumptive coagulopathy, and bleeding diathesis.
    """

    def __init__(self):
        super().__init__(name="Coagulation", guideline="SOFA platelet bands plus INR/PTT; no D-dimer or fibrinogen")

    def assess(self, vitals: Dict[str, Any]) -> OrganAssessment:
        evidence: List[str] = []
        missing: List[str] = []
        grade = 0

        plt = self._get_val(vitals, 'platelets_min', 'platelets_mean', 'platelets')
        inr = self._get_val(vitals, 'inr_max', 'inr_mean', 'inr')
        ptt = self._get_val(vitals, 'ptt_max', 'ptt_mean', 'ptt')

        if plt is None:
            missing.append("platelets")
        if inr is None:
            missing.append("inr")
        if ptt is None:
            missing.append("ptt")
        if plt is None and inr is None and ptt is None:
            return self._insufficient(missing, "platelets, INR and PTT")

        cfg = COAGULATION_CONFIG

        # Grade 3: Severe thrombocytopenia / critical coagulopathy / spontaneous bleeding risk
        # SOFA coagulation is the platelet count. A long PTT usually means
        # a heparin infusion and a high INR usually means warfarin, and
        # this data carries no medication list, so neither carries grade 3
        # on its own.
        if (plt is not None and plt < cfg['plt_grade3']):
            grade = 3
            if plt is not None and plt < cfg['plt_grade3']:
                evidence.append(f"Severe thrombocytopenia (Platelets {plt:.0f} < {cfg['plt_grade3']} x10^9/L; SOFA Coag 3)")
            if inr is not None and inr >= cfg['inr_grade3']:
                evidence.append(f"Profound coagulopathy (INR {inr:.2f} >= {cfg['inr_grade3']})")
            if ptt is not None and ptt >= cfg['ptt_grade3']:
                evidence.append(f"Critical intrinsic pathway delay (PTT {ptt:.1f} s >= {cfg['ptt_grade3']} s)")

        # Grade 2: Moderate thrombocytopenia / coagulopathy / SOFA Grade 2
        elif (plt is not None and plt < cfg['plt_grade2']) or \
             (inr is not None and inr >= cfg['inr_grade2']) or \
             (ptt is not None and ptt >= cfg['ptt_grade2']):
            grade = 2
            if plt is not None and plt < cfg['plt_grade2']:
                evidence.append(f"Moderate thrombocytopenia (Platelets {plt:.0f} < {cfg['plt_grade2']} x10^9/L; SOFA Coag 2)")
            if inr is not None and inr >= cfg['inr_grade2']:
                evidence.append(f"Elevated coagulopathy risk (INR {inr:.2f} >= {cfg['inr_grade2']})")
            if ptt is not None and ptt >= cfg['ptt_grade2']:
                evidence.append(f"Prolonged PTT ({ptt:.1f} s >= {cfg['ptt_grade2']} s)")

        # Grade 1: Mild thrombocytopenia or mild prolongation
        elif (plt is not None and plt < cfg['plt_grade1']) or \
             (inr is not None and inr >= cfg['inr_grade1']) or \
             (ptt is not None and ptt >= cfg['ptt_grade1']):
            grade = 1
            if plt is not None and plt < cfg['plt_grade1']:
                evidence.append(f"Mild thrombocytopenia (Platelets {plt:.0f} < {cfg['plt_grade1']} x10^9/L)")
            if inr is not None and inr >= cfg['inr_grade1']:
                evidence.append(f"Borderline INR prolongation (INR {inr:.2f} >= {cfg['inr_grade1']})")
            if ptt is not None and ptt >= cfg['ptt_grade1']:
                evidence.append(f"Borderline PTT prolongation (PTT {ptt:.1f} s >= {cfg['ptt_grade1']} s)")
        else:
            evidence.append("Coagulation profile and platelet count within normal hemostatic parameters.")

        descriptions = {
            0: "Normal Hemostasis",
            1: "Mild Coagulation Stress / Mild Thrombocytopenia",
            2: "Moderate Coagulopathy / Consumptive Risk (SOFA Coag Grade 2)",
            3: "Severe Coagulopathy / Critical Bleeding Hazard (SOFA Coag Grade 3-4)"
        }

        actions = {
            0: system_action(self.name, 0),
            1: system_action(self.name, 1),
            2: system_action(self.name, 2),
            3: system_action(self.name, 3),
        }

        return OrganAssessment(
            organ_name=self.name,
            grade=grade,
            description=descriptions[grade],
            clinical_evidence=evidence,
            guideline_reference=self.guideline,
            missing_indicators=missing,
            suggested_action=actions[grade]
        )


class MetabolicDetector(BaseOrganDetector):
    """
    Evaluates systemic acid-base equilibrium, acidemia, and metabolic dysoxia.
    """

    def __init__(self):
        super().__init__(name="Metabolic", guideline="pH and lactate thresholds only")

    def assess(self, vitals: Dict[str, Any]) -> OrganAssessment:
        evidence: List[str] = []
        missing: List[str] = []
        grade = 0

        ph = self._get_val(vitals, 'ph_min', 'ph_mean', 'ph', 'ph_max')
        ph_max_val = self._get_val(vitals, 'ph_max')
        lactate = self._get_val(vitals, 'lactate_max', 'lactate_mean', 'lactate')

        if ph is None and ph_max_val is None:
            missing.append("ph")
        if lactate is None:
            missing.append("lactate")
        if ph is None and ph_max_val is None and lactate is None:
            return self._insufficient(missing, "blood gas pH and lactate")

        cfg = METABOLIC_CONFIG

        # Grade 3: Severe acidemia (pH < 7.15) or Critical Lactate (>= 6.0)
        if (ph is not None and ph < cfg['ph_low_grade3']) or (lactate is not None and lactate >= cfg['lactate_grade3']):
            grade = 3
            if ph is not None and ph < cfg['ph_low_grade3']:
                evidence.append(f"Severe recorded acidemia (pH {ph:.2f} < {cfg['ph_low_grade3']})")
            if lactate is not None and lactate >= cfg['lactate_grade3']:
                evidence.append(f"High lactate (Lactate {lactate:.1f} mmol/L >= {cfg['lactate_grade3']} mmol/L)")

        # Grade 2: Moderate acidemia (pH < 7.25) or Lactate >= 4.0 or Severe alkalemia
        elif (ph is not None and (ph < cfg['ph_low_grade2'] or ph > cfg['ph_high_grade2'])) or \
             (ph_max_val is not None and ph_max_val > cfg['ph_high_grade2']) or \
             (lactate is not None and lactate >= cfg['lactate_grade2']):
            grade = 2
            if ph is not None and ph < cfg['ph_low_grade2']:
                evidence.append(f"Moderate acidemia (pH {ph:.2f} < {cfg['ph_low_grade2']})")
            if (ph is not None and ph > cfg['ph_high_grade2']) or (ph_max_val is not None and ph_max_val > cfg['ph_high_grade2']):
                val = ph_max_val if ph_max_val is not None and ph_max_val > cfg['ph_high_grade2'] else ph
                evidence.append(f"Severe alkalemia (pH {val:.2f} > {cfg['ph_high_grade2']})")
            if lactate is not None and lactate >= cfg['lactate_grade2']:
                evidence.append(f"Raised lactate (Lactate {lactate:.1f} mmol/L >= {cfg['lactate_grade2']})")

        # Grade 1: Mild acid-base disruption
        elif (ph is not None and (ph < cfg['ph_low_grade1'] or ph > cfg['ph_high_grade1'])) or \
             (lactate is not None and lactate >= cfg['lactate_grade1']):
            grade = 1
            if ph is not None and ph < cfg['ph_low_grade1']:
                evidence.append(f"Mild acidemia (pH {ph:.2f} < {cfg['ph_low_grade1']})")
            if ph is not None and ph > cfg['ph_high_grade1']:
                evidence.append(f"Mild alkalemia (pH {ph:.2f} > {cfg['ph_high_grade1']})")
            if lactate is not None and lactate >= cfg['lactate_grade1']:
                evidence.append(f"Borderline lactate elevation (Lactate {lactate:.1f} mmol/L)")
        else:
            evidence.append("Arterial acid-base balance and serum lactate within acceptable physiological range.")

        descriptions = {
            0: "No acid-base flag on recorded values",
            1: "Mild Acid-Base Imbalance / Borderline Hyperlactatemia",
            2: "Moderate acidemia and/or raised lactate",
            3: "Severe acidemia and/or high lactate"
        }

        actions = {
            0: system_action(self.name, 0),
            1: system_action(self.name, 1),
            2: system_action(self.name, 2),
            3: system_action(self.name, 3),
        }

        return OrganAssessment(
            organ_name=self.name,
            grade=grade,
            description=descriptions[grade],
            clinical_evidence=evidence,
            guideline_reference=self.guideline,
            missing_indicators=missing,
            suggested_action=actions[grade]
        )


class EndocrineDetector(BaseOrganDetector):
    """
    Evaluates glycemic stability, acute neuroglycopenia risk, and hyperosmolar stress.
    """

    def __init__(self):
        super().__init__(name="Endocrine", guideline="Glucose thresholds only; no ketones or osmolality")

    def assess(self, vitals: Dict[str, Any]) -> OrganAssessment:
        evidence: List[str] = []
        missing: List[str] = []
        grade = 0

        glu_min = self._get_val(vitals, 'glucose_min')
        glu_max = self._get_val(vitals, 'glucose_max')
        glu_mean = self._get_val(vitals, 'glucose_mean', 'glucose')

        # Fallback if only one value exists
        effective_min = glu_min if glu_min is not None else glu_mean
        effective_max = glu_max if glu_max is not None else glu_mean

        if effective_min is None and effective_max is None:
            missing.append("glucose")
            return self._insufficient(missing, "glucose")

        cfg = ENDOCRINE_CONFIG

        # Grade 3: Severe hypoglycemia (<= 40) or Extreme Hyperglycemia (>= 400)
        if (effective_min is not None and effective_min <= cfg['glucose_hypo_grade3']) or \
           (effective_max is not None and effective_max >= cfg['glucose_hyper_grade3']):
            grade = 3
            if effective_min is not None and effective_min <= cfg['glucose_hypo_grade3']:
                evidence.append(f"Severe neuroglycopenia risk (Glucose {effective_min:.0f} mg/dL <= {cfg['glucose_hypo_grade3']:.0f} mg/dL)")
            if effective_max is not None and effective_max >= cfg['glucose_hyper_grade3']:
                evidence.append(f"Very high glucose (Glucose {effective_max:.0f} mg/dL >= {cfg['glucose_hyper_grade3']:.0f} mg/dL)")

        # Grade 2: Significant hypoglycemia (<= 54) or DKA/HHS range (>= 250)
        elif (effective_min is not None and effective_min <= cfg['glucose_hypo_grade2']) or \
             (effective_max is not None and effective_max >= cfg['glucose_hyper_grade2']):
            grade = 2
            if effective_min is not None and effective_min <= cfg['glucose_hypo_grade2']:
                evidence.append(f"Clinically significant hypoglycemia (Glucose {effective_min:.0f} mg/dL <= {cfg['glucose_hypo_grade2']:.0f} mg/dL)")
            if effective_max is not None and effective_max >= cfg['glucose_hyper_grade2']:
                evidence.append(f"Marked hyperglycemia (Glucose {effective_max:.0f} mg/dL >= {cfg['glucose_hyper_grade2']:.0f} mg/dL)")

        # Grade 1: Mild dysglycemia (<= 70 or >= 180)
        elif (effective_min is not None and effective_min <= cfg['glucose_hypo_grade1']) or \
             (effective_max is not None and effective_max >= cfg['glucose_hyper_grade1']):
            grade = 1
            if effective_min is not None and effective_min <= cfg['glucose_hypo_grade1']:
                evidence.append(f"Mild hypoglycemia alert (Glucose {effective_min:.0f} mg/dL <= {cfg['glucose_hypo_grade1']:.0f} mg/dL)")
            if effective_max is not None and effective_max >= cfg['glucose_hyper_grade1']:
                evidence.append(f"Stress hyperglycemia (Glucose {effective_max:.0f} mg/dL >= {cfg['glucose_hyper_grade1']:.0f} mg/dL)")
        else:
            evidence.append("Glycemic levels within critical care target envelope (70 - 180 mg/dL).")

        descriptions = {
            0: "No glucose flag on recorded values",
            1: "Mild Dysglycemia / Stress Hyperglycemia",
            2: "Significant hypoglycemia or marked hyperglycemia",
            3: "Very low or very high glucose"
        }

        actions = {
            0: system_action(self.name, 0),
            1: system_action(self.name, 1),
            2: system_action(self.name, 2),
            3: system_action(self.name, 3),
        }

        return OrganAssessment(
            organ_name=self.name,
            grade=grade,
            description=descriptions[grade],
            clinical_evidence=evidence,
            guideline_reference=self.guideline,
            missing_indicators=missing,
            suggested_action=actions[grade]
        )


class HematologicDetector(BaseOrganDetector):
    """
    Evaluates acute anemia, oxygen carrying capacity, and transfusion requirements.
    """

    def __init__(self):
        super().__init__(name="Hematologic", guideline="Hemoglobin thresholds only")

    def assess(self, vitals: Dict[str, Any]) -> OrganAssessment:
        evidence: List[str] = []
        missing: List[str] = []
        grade = 0

        hgb = self._get_val(vitals, 'hemoglobin_min', 'hemoglobin_mean', 'hemoglobin')

        if hgb is None:
            missing.append("hemoglobin")
            return self._insufficient(missing, "hemoglobin")

        cfg = HEMATOLOGIC_CONFIG

        # Grade 3: Severe anemia (Hgb < 7.0 g/dL)
        if hgb is not None and hgb < cfg['hgb_grade3']:
            grade = 3
            evidence.append(f"Severe anemia (Hemoglobin {hgb:.1f} g/dL < {cfg['hgb_grade3']} g/dL)")

        # Grade 2: Moderate anemia (Hgb < 8.0 g/dL)
        elif hgb is not None and hgb < cfg['hgb_grade2']:
            grade = 2
            evidence.append(f"Moderate anemia (Hemoglobin {hgb:.1f} g/dL < {cfg['hgb_grade2']} g/dL; symptomatic threshold)")

        # Grade 1: Mild anemia (Hgb < 10.0 g/dL)
        elif hgb is not None and hgb < cfg['hgb_grade1']:
            grade = 1
            evidence.append(f"Mild anemia (Hemoglobin {hgb:.1f} g/dL < {cfg['hgb_grade1']} g/dL)")
        else:
            evidence.append("Hemoglobin and red cell oxygen carriage capacity preserved.")

        descriptions = {
            0: "Normal Hemoglobin / Oxygen Carrying Capacity",
            1: "Mild Anemia",
            2: "Moderate anemia",
            3: "Severe anemia (context unknown)"
        }

        actions = {
            0: system_action(self.name, 0),
            1: system_action(self.name, 1),
            2: system_action(self.name, 2),
            3: system_action(self.name, 3),
        }

        return OrganAssessment(
            organ_name=self.name,
            grade=grade,
            description=descriptions[grade],
            clinical_evidence=evidence,
            guideline_reference=self.guideline,
            missing_indicators=missing,
            suggested_action=actions[grade]
        )


class NutritionalDetector(BaseOrganDetector):
    """
    Evaluates nutritional vulnerability, severe cachexia, and metabolic reserve.
    """

    def __init__(self):
        super().__init__(name="Nutritional", guideline="BMI thresholds only")

    def assess(self, vitals: Dict[str, Any]) -> OrganAssessment:
        evidence: List[str] = []
        missing: List[str] = []
        grade = 0

        bmi = self._get_val(vitals, 'bmi')
        weight = self._get_val(vitals, 'admissionweight')
        height = self._get_val(vitals, 'admissionheight')
        albumin = self._get_val(vitals, 'albumin_min', 'albumin_mean', 'albumin')

        # Fallback calculate BMI if missing but weight and height exist
        if bmi is None and weight is not None and height is not None and height > 0:
            # height in cm to m
            h_m = height / 100.0 if height > 3.0 else height
            if h_m > 0:
                bmi = weight / (h_m ** 2)

        if bmi is None:
            missing.append("bmi")
        if albumin is None:
            missing.append("albumin")
        if bmi is None and albumin is None:
            return self._insufficient(missing, "BMI and albumin")

        cfg = NUTRITIONAL_CONFIG

        # Grade 3: Severe cachexia (BMI < 16) or critical hypoalbuminemia (< 2.2)
        if (bmi is not None and bmi < cfg['bmi_underweight_grade2']) or \
           (albumin is not None and albumin < cfg['albumin_grade2']):
            grade = 3
            if bmi is not None and bmi < cfg['bmi_underweight_grade2']:
                evidence.append(f"Severe wasting / cachexia (BMI {bmi:.1f} < {cfg['bmi_underweight_grade2']})")
            if albumin is not None and albumin < cfg['albumin_grade2']:
                evidence.append(f"Severe hypoalbuminemia / oncotic depletion (Albumin {albumin:.1f} g/dL < {cfg['albumin_grade2']} g/dL)")

        # Grade 2: Underweight (BMI < 18.5) or Class III Morbid Obesity (BMI >= 40) or Moderate hypoalbuminemia (< 3.0)
        elif (bmi is not None and (bmi < cfg['bmi_underweight_grade1'] or bmi >= cfg['bmi_obese_grade2'])) or \
             (albumin is not None and albumin < cfg['albumin_grade1']):
            grade = 2
            if bmi is not None and bmi < cfg['bmi_underweight_grade1']:
                evidence.append(f"Underweight status / malnutrition risk (BMI {bmi:.1f} < {cfg['bmi_underweight_grade1']})")
            if bmi is not None and bmi >= cfg['bmi_obese_grade2']:
                evidence.append(f"Class III morbid obesity (BMI {bmi:.1f} >= {cfg['bmi_obese_grade2']}; altered drug clearance)")
            if albumin is not None and albumin < cfg['albumin_grade1']:
                evidence.append(f"Hypoalbuminemia (Albumin {albumin:.1f} g/dL < {cfg['albumin_grade1']} g/dL)")

        # Grade 1: Class II Obesity (BMI >= 35) or borderline underweight
        elif bmi is not None and (bmi >= cfg['bmi_obese_grade1'] or bmi < 20.0):
            grade = 1
            if bmi >= cfg['bmi_obese_grade1']:
                evidence.append(f"Class II obesity (BMI {bmi:.1f} >= {cfg['bmi_obese_grade1']})")
            else:
                evidence.append(f"Borderline low BMI ({bmi:.1f} < 20.0)")
        else:
            evidence.append("Nutritional baseline and metabolic somatic reserve acceptable.")

        descriptions = {
            0: "Adequate Nutritional Reserve",
            1: "Mild Nutritional Vulnerability / Class II Obesity",
            2: "Malnutrition Risk / Class III Morbid Obesity / Hypoalbuminemia",
            3: "Very low BMI and/or low albumin"
        }

        actions = {
            0: system_action(self.name, 0),
            1: system_action(self.name, 1),
            2: system_action(self.name, 2),
            3: system_action(self.name, 3),
        }

        return OrganAssessment(
            organ_name=self.name,
            grade=grade,
            description=descriptions[grade],
            clinical_evidence=evidence,
            guideline_reference=self.guideline,
            missing_indicators=missing,
            suggested_action=actions[grade]
        )

