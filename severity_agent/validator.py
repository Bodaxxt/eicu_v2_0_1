"""Consistency checks over model scores and rule flags.

These checks catch missingness, implausible values, and disagreement between
the models and the rules. They do not validate clinical correctness, and the
feature check inspects global importances stored in the model bundle: this
project computes no per-patient SHAP values and the dashboard shows none.
"""

from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
import logging
import math

from severity_agent.detectors import OrganAssessment

logger = logging.getLogger(__name__)


@dataclass
class ValidationReport:
    """Clinical integrity audit report for model inference."""
    is_valid: bool
    confidence: str                 # "HIGH", "MODERATE", "LOW"
    warnings: List[str] = field(default_factory=list)
    missingness_rate_pct: float = 0.0
    contradictions_detected: List[str] = field(default_factory=list)
    clinical_sanity_status: str = "PASSED"
    # v5.0 Enhanced Audit Attributes
    ood_detected: bool = False
    ood_score: float = 0.0          # Normalized anomaly index (0.0 to 1.0)
    temporal_stability_status: str = "STABLE"
    organ_missingness_breakdown: Dict[str, float] = field(default_factory=dict)
    subsystem_consistency_status: str = "CONSISTENT"

    def summary(self) -> str:
        status_sym = "[VALID]" if self.is_valid else "[FLAGGED]"
        ood_sym = "[OOD ALERT]" if self.ood_detected else "[IN-DISTRIBUTION]"
        return f"{status_sym} {ood_sym} Confidence: {self.confidence} | Warnings: {len(self.warnings)} | Missingness: {self.missingness_rate_pct:.1f}% | OOD Score: {self.ood_score:.2f}"


class PredictionValidator:
    """Flags inconsistency and missingness. Not a clinical validation."""

    # Physiological plausibility boundaries (extreme biological limits)
    BIOLOGICAL_LIMITS = {
        'sbp': (30.0, 280.0),
        'meanbp': (25.0, 200.0),
        'heartrate': (20.0, 240.0),
        'respiration': (4.0, 75.0),
        'temperature': (28.0, 43.5),
        'sao2': (30.0, 100.0),
        'ph': (6.75, 7.80),
        'potassium': (1.5, 9.5),
        'glucose': (15.0, 1500.0),
        'creatinine': (0.1, 25.0),
        'lactate': (0.2, 30.0),
        'platelets': (2.0, 2000.0),
    }

    def __init__(self, max_allowed_missing_pct: float = 65.0):
        self.max_allowed_missing_pct = max_allowed_missing_pct

    def validate(
        self,
        probabilities: Dict[str, float],
        organ_assessments: Dict[str, OrganAssessment],
        vitals: Dict[str, Any],
        bundle_feature_importances: Optional[Dict[str, List[Dict[str, Any]]]] = None
    ) -> ValidationReport:
        """
        Run the consistency checks.
        """
        warnings: List[str] = []
        contradictions: List[str] = []

        # Missing means ineligible or unrun, never zero risk. The old
        # .get(..., 0.0) plus the dropped severe target would have fired
        # a fake 'high mortality despite low severity' warning on every
        # sick patient.
        p_m = probabilities.get('p_mortality')
        p_d = probabilities.get('p_deterioration')

        # -------------------------------------------------------------
        # 1. Missing Data Burden & Subsystem Impact Check
        # -------------------------------------------------------------
        total_keys = len(vitals)
        if total_keys > 0:
            null_count = sum(
                1 for v in vitals.values() 
                if v is None or (isinstance(v, float) and math.isnan(v))
            )
            missing_rate = (null_count / total_keys) * 100.0
        else:
            missing_rate = 100.0
            warnings.append("No patient features supplied to validator.")

        # Breakdown missing indicators across organ detectors
        subsystem_missing = {}
        for name, assess in organ_assessments.items():
            if assess.missing_indicators:
                subsystem_missing[name] = len(assess.missing_indicators)

        if missing_rate > self.max_allowed_missing_pct:
            warnings.append(
                f"Elevated missing feature burden ({missing_rate:.1f}% > {self.max_allowed_missing_pct}%). Model predictions have wider epistemic uncertainty."
            )

        # -------------------------------------------------------------
        # 2. Out-of-Distribution (OOD) Anomaly Check
        # -------------------------------------------------------------
        ood_detected, ood_score, ood_details = self._check_ood(vitals)
        if ood_detected:
            warnings.append(f"OOD Alert: Extreme unphysiological measurement(s) detected: {'; '.join(ood_details)}")

        # -------------------------------------------------------------
        # 3. Temporal Plausibility & Volatility Check
        # -------------------------------------------------------------
        temp_status, temp_warnings = self._check_temporal_plausibility(vitals)
        warnings.extend(temp_warnings)

        # -------------------------------------------------------------
        # 4. Cross-System Physiological Consistency Check
        # -------------------------------------------------------------
        max_organ_grade = max((a.grade for a in organ_assessments.values() if a.grade is not None), default=0)
        critical_organs = [name for name, a in organ_assessments.items() if a.grade == 3]

        # Calibrated scale: base mortality is 8.5%, so the old "<0.10"
        # flagged 489 patients, most of them ordinary ICU records with one
        # extreme six-hour value. Below 2% -- a quarter of the base rate --
        # beside a grade-3 system is the disagreement worth a look.
        if (max_organ_grade == 3 and p_m is not None and p_m < 0.02
                and (p_d is None or p_d < 0.02)):
            contradictions.append(
                f"False Negative Alarm Risk: Severe organ failure present, but the calibrated mortality probability is low ({p_m:.2f})."
            )
            warnings.append("Disagreement: rule flags are severe while model scores are low.")

        # Grade 0 everywhere only means "normal" if the systems were assessed.
        assessed = [a for a in organ_assessments.values() if a.grade is not None]
        if assessed and max_organ_grade == 0 and p_m is not None and p_m > 0.30:
            warnings.append(
                f"Potential False Positive: All physiological organ systems normal (Grade 0), but p_mortality is very high ({p_m:.2f}). Verify baseline comorbidities and age."
            )

        # Hemodynamic collapse without compensation check
        map_val = vitals.get('meanbp_min') or vitals.get('meanbp_mean')
        hr_val = vitals.get('heartrate_max') or vitals.get('heartrate_mean')
        try:
            if map_val is not None and float(map_val) < 50.0 and hr_val is not None and float(hr_val) < 50.0:
                warnings.append(f"Severe simultaneous hypotension (MAP {map_val}) and bradycardia (HR {hr_val}): Window extremes may not be simultaneous; confirm the readings.")
        except (ValueError, TypeError):
            pass

        # -------------------------------------------------------------
        # 5. Cross-Target Contradiction Check
        # -------------------------------------------------------------
        # Mortality and deterioration ask different questions of partly
        # different patients, and deterioration is absent exactly where
        # the patient is already sickest, so divergence between them is
        # not a contradiction worth warning about. The old severe check
        # is gone with its target.
        if p_m is not None and p_d is not None and p_m > 0.30 and p_d < 0.01:
            warnings.append(
                f"High calibrated mortality ({p_m:.2f}) with a very low 24-hour "
                f"deterioration probability ({p_d:.2f}); check the record rather "
                "than averaging the two.")

        # -------------------------------------------------------------
        # 6. Bundle feature-importance check (global, not per-patient)
        # -------------------------------------------------------------
        if bundle_feature_importances:
            for tgt, feats in bundle_feature_importances.items():
                if not feats:
                    continue
                known_clinical_tokens = [
                    'bp', 'hr', 'heart', 'resp', 'o2', 'sao2', 'pao2', 'temp', 'gcs', 
                    'creat', 'bun', 'lactate', 'age', 'platelet', 'bili', 'glucose', 'ph', 'hgb'
                ]
                has_clinical_driver = any(
                    any(tok in f.get('feature', '').lower() for tok in known_clinical_tokens)
                    for f in feats[:5]
                )
                if not has_clinical_driver:
                    warnings.append(f"Feature-importance warning ({tgt}): top global bundle features include no standard vital sign or laboratory variable.")

        # -------------------------------------------------------------
        # Confidence & Validity Determination
        # -------------------------------------------------------------
        is_valid = len(contradictions) == 0

        if not is_valid or missing_rate > 70.0 or (ood_detected and ood_score > 0.8):
            confidence = "LOW"
            sanity_status = "CRITICAL_REVIEW_REQUIRED"
        elif len(warnings) > 1 or missing_rate > 50.0 or ood_detected:
            confidence = "MODERATE"
            sanity_status = "ACCEPTABLE_WITH_CAUTION"
        else:
            confidence = "HIGH"
            sanity_status = "PASSED"

        subsystem_status = "CONTRADICTORY" if len(contradictions) > 0 else "CONSISTENT"

        return ValidationReport(
            is_valid=is_valid,
            confidence=confidence,
            warnings=warnings,
            missingness_rate_pct=round(missing_rate, 2),
            contradictions_detected=contradictions,
            clinical_sanity_status=sanity_status,
            ood_detected=ood_detected,
            ood_score=round(ood_score, 2),
            temporal_stability_status=temp_status,
            organ_missingness_breakdown=subsystem_missing,
            subsystem_consistency_status=subsystem_status
        )

    def _check_ood(self, vitals: Dict[str, Any]) -> tuple[bool, float, List[str]]:
        """Check for unphysiological outliers and calculate OOD score."""
        anomalies: List[str] = []
        outlier_count = 0
        total_checked = 0

        for feat_prefix, (low, high) in self.BIOLOGICAL_LIMITS.items():
            for k in [f"{feat_prefix}_min", f"{feat_prefix}_max", f"{feat_prefix}_mean", feat_prefix]:
                if k in vitals:
                    val = vitals[k]
                    if val is not None and not (isinstance(val, float) and math.isnan(val)):
                        try:
                            f_val = float(val)
                            total_checked += 1
                            if f_val < low or f_val > high:
                                outlier_count += 1
                                anomalies.append(f"{k}={f_val:.1f} (outside biological bounds [{low}, {high}])")
                        except (ValueError, TypeError):
                            pass

        ood_score = min(1.0, (outlier_count / max(1, total_checked)) * 5.0)
        is_ood = outlier_count > 0
        return is_ood, ood_score, anomalies

    def _check_temporal_plausibility(self, vitals: Dict[str, Any]) -> tuple[str, List[str]]:
        """Evaluate temporal stability from variance and rate of change."""
        warnings: List[str] = []
        hr_std = vitals.get('heartrate_std')
        bp_std = vitals.get('meanbp_std')
        resp_std = vitals.get('respiration_std')

        def to_f(v):
            try: return float(v) if v is not None and not math.isnan(float(v)) else None
            except: return None

        hr_std = to_f(hr_std)
        bp_std = to_f(bp_std)
        resp_std = to_f(resp_std)

        is_volatile = False
        if hr_std is not None and hr_std > 25.0:
            is_volatile = True
            warnings.append(f"Wide heart-rate spread: HR Standard Deviation={hr_std:.1f} bpm > 25.0")
        if bp_std is not None and bp_std > 20.0:
            is_volatile = True
            warnings.append(f"Wide MAP spread: MAP Standard Deviation={bp_std:.1f} mmHg > 20.0")

        status = "VOLATILE" if is_volatile else "STABLE"
        return status, warnings

