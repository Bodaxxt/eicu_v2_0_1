"""Coordinates the prototype: model scores, rule flags, and honest reports.

Two calibrated XGBoost models (model_artifacts_v2/, training/train.py) stand
at hour 6: in-hospital mortality, and -- only for patients on no organ
support by then -- a new vasopressor or ventilation in the next 24 hours.
"Severe" was not retrained, because its label was circular. A data-quality
layer cleans rule inputs, eleven rules grade recorded values or report
insufficient data, sixteen combination rules look for findings sharing a
six-hour window, and arbitration combines the two layers into a tier that
travels with the systems it could not assess. Reports flag findings for
clinician review; nothing here diagnoses a syndrome, recommends treatment,
infers causes, or claims the hand-set uncertainty margins are intervals.
APACHE IV predicted mortality still beats the mortality model on the same
rows, and the reports do not hide that.
"""

from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional, Union
import os
import importlib.util
from pathlib import Path
import logging
import time
import numpy as np
import pandas as pd

from severity_agent.detectors import (
    OrganAssessment,
    RespiratoryDetector,
    HemodynamicDetector,
    RenalDetector,
    NeurologicalDetector,
    SirsLactateScreen,
    HepaticDetector,
    CoagulationDetector,
    MetabolicDetector,
    EndocrineDetector,
    HematologicDetector,
    NutritionalDetector
)
from severity_agent.patterns import (
    PatternMatch,
    SirsPerfusionFlagPattern,
    HypoxemiaFlagPattern,
    RenalDysfunctionFlagPattern,
    MultiSystemDysfunctionPattern,
    ReducedConsciousnessRespiratoryPattern,
    NarrowPulsePressureHypotensionPattern,
    AnemiaHypotensionPattern,
    ThrombocytopeniaCoagulopathyPattern,
    ReducedConsciousnessPattern,
    HypotensionWithVasopressorPattern,
    HypoxemiaWithoutHypercapniaPattern,
    HypercapniaAcidemiaPattern,
    CombinedHepaticRenalPattern,
    SurgicalAdmissionInstabilityPattern,
    SevereAcidemiaPattern,
    HyperglycemiaAcidemiaPattern
)
from severity_agent.validator import PredictionValidator, ValidationReport
from severity_agent.config import MODEL_TARGETS
from severity_agent.data_quality import clean_for_rules, RULES_VERSION


class ModelPredictionError(RuntimeError):
    """A model could not produce a probability.

    Raised instead of returning 0.0. A failed model and a patient at no
    risk used to be the same number, and 0.0 is the most reassuring value
    the system can print.
    """
from severity_agent.severity import SeverityEvaluator, SeverityAssessment
from severity_agent.reasoning import ClinicalReasoningEngine, ClinicalReasoningReport
from severity_agent.narrative import ClinicalNarrativeGenerator
from severity_agent.uncertainty import UncertaintyQuantifier, UncertaintyReport
from severity_agent.trends import TrendAnalyzer, PatientTrendReport
from severity_agent.similarity import PatientSimilarityEngine, SimilarityReport
from severity_agent.recommendations import RecommendationEngine, ReviewPlan
from severity_agent.audit import AuditLogger, AuditRecord
from severity_agent.llm_copilot import (
    ClinicalReviewer,
    BedsideClinicalChat,
    SBARGenerator,
    WhatIfSimulator,
    LLMClient
)

logger = logging.getLogger(__name__)


@dataclass
class FullClinicalAssessment:
    """Everything the prototype produced for one historical record."""
    patient_id: Any
    probabilities: Dict[str, float]
    organ_assessments: Dict[str, OrganAssessment]
    patterns: List[PatternMatch]
    validation: ValidationReport
    severity: SeverityAssessment
    reasoning: ClinicalReasoningReport
    english_report: str
    arabic_report: str
    # v5.0 Extended Attributes
    uncertainty: Optional[UncertaintyReport] = None
    recommendations: Optional[ReviewPlan] = None
    trends: Optional[PatientTrendReport] = None
    similar_cases: Optional[SimilarityReport] = None
    audit_record: Optional[AuditRecord] = None
    copilot_review: Optional[str] = None
    sbar_handoff: Optional[str] = None
    # Every change the data-quality layer made to the rule inputs, plus the
    # rules version that produced this tier.
    data_quality_flags: List[str] = field(default_factory=list)
    # target -> None if scored, else why the question does not apply
    model_eligibility: Dict[str, Optional[str]] = field(default_factory=dict)
    rules_version: str = RULES_VERSION

    def to_dict(self) -> Dict[str, Any]:
        """Convert entire assessment hierarchy into JSON-serializable dictionary."""
        base_dict = {
            "patient_id": self.patient_id,
            "probabilities": self.probabilities,
            "model_eligibility": self.model_eligibility,
            "severity_tier": self.severity.final_tier,
            "overall_score": self.severity.overall_score,
            "escalation_occurred": self.severity.escalation_occurred,
            "escalation_reasons": self.severity.escalation_reasons,
            "active_red_flags": self.severity.active_red_flags,
            "organs": {
                name: {
                    "grade": assess.grade,
                    "status": assess.status,
                    "description": assess.description,
                    "evidence": assess.clinical_evidence,
                    "action": getattr(assess, 'suggested_action', "")
                }
                for name, assess in self.organ_assessments.items()
            },
            "patterns": [
                {
                    "name": p.pattern_name,
                    "detected": p.detected,
                    "confidence": p.confidence,
                    "urgency": p.urgency_tier,
                    "recommendation": p.clinical_recommendation
                }
                for p in self.patterns if p.detected
            ],
            "trajectory": self.reasoning.trajectory,
            "co_occurring_flags": self.reasoning.co_occurring_flags,
            "most_prominent_finding": self.reasoning.most_prominent_finding,
            "review_priorities": [
                {
                    "finding": d.finding_name,
                    "evidence": d.supporting_evidence,
                    "missing_data": d.missing_data,
                    "urgency": d.urgency
                }
                for d in self.reasoning.review_priorities
            ],
            "validation": {
                "status": self.validation.clinical_sanity_status,
                "confidence": self.validation.confidence,
                "missingness_pct": self.validation.missingness_rate_pct,
                "warnings": self.validation.warnings,
                "ood_detected": getattr(self.validation, 'ood_detected', False),
                "ood_score": getattr(self.validation, 'ood_score', 0.0)
            },
            "recommended_action": self.severity.recommended_clinical_action,
            "insufficient_systems": self.severity.insufficient_systems,
            "data_quality_flags": self.data_quality_flags,
            "rules_version": self.rules_version
        }

        # v5.0 Conditional Extras
        if self.uncertainty:
            base_dict["uncertainty"] = self.uncertainty.to_dict()
        if self.recommendations:
            base_dict["recommendations"] = {
                "headline": self.recommendations.headline,
                "priority_flags": self.recommendations.priority_flags,
                "data_limitations": self.recommendations.data_limitations
            }
        if self.trends:
            base_dict["trends"] = {
                "direction": self.trends.overall_direction,
                "variability_score": self.trends.variability_score,
                "flags": self.trends.clinical_flags
            }
        if self.audit_record:
            base_dict["audit_hash"] = self.audit_record.record_hash

        return base_dict


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARTIFACTS = ROOT / "model_artifacts_v2"
T_PREDICT_MINUTES = 360


def _num(features, key):
    try:
        v = float(features.get(key))
    except (TypeError, ValueError):
        return None
    return None if v != v else v


def model_eligibility(features: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """None where a model may score this record, else why it may not.

    Both v2 models stand at t=360 minutes. A discharge or death at or
    before t is known at t, and so is organ support that has already
    started, so using those offsets as a mask leaks nothing about the
    future -- it only refuses to answer a question that no longer exists.
    In the cohort that is 2 records for mortality and 346 for
    deterioration (338 on a vasopressor/ventilator in the first 6 hours,
    7 more whose event offset says support started by t although the
    flags say no, and 1 discharged at exactly t).
    """
    out: Dict[str, Optional[str]] = {"mortality": None, "deterioration": None}
    for key in ("unitdischargeoffset", "hospitaldischargeoffset"):
        v = _num(features, key)
        if v is not None and v <= T_PREDICT_MINUTES:
            reason = ("not applicable: discharged or died at or before hour 6, "
                      "so there is nobody at the prediction time to score")
            return {"mortality": reason, "deterioration": reason}
    support = [n for n, k in (("vasopressor", "vasopressor_6h"),
                              ("ventilation", "ventilation_6h"))
               if _num(features, k) == 1]
    det = _num(features, "det_event_offset")
    if support:
        out["deterioration"] = ("not applicable: already on organ support "
                                f"({' and '.join(support)}) in the first 6 hours, "
                                "so a 'new start' in the next 24 h is not the question")
    elif det is not None and det <= T_PREDICT_MINUTES:
        out["deterioration"] = ("not applicable: organ support had already started "
                                "by hour 6 (event offset at or before 360 min, "
                                "although the 6-hour flags do not show it)")
    return out


def _load_predict_module():
    """training/predict.py is the inference contract; load it, don't copy it."""
    spec = importlib.util.spec_from_file_location(
        "icu_guard_training_predict", ROOT / "training" / "predict.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _CalibratedModel:
    """predict_proba over a bare array, for the perturbation check.

    The agent itself always passes named features through training/predict.py.
    This adapter exists so uncertainty.py, which jitters a numeric vector,
    gets the same calibrated probability (pipeline + Platt) instead of the
    raw XGBoost score the old bundle exposed.
    """
    def __init__(self, module, bundle):
        self._mod, self._bundle = module, bundle

    def predict_proba(self, X):
        if not isinstance(X, pd.DataFrame):
            X = pd.DataFrame(np.asarray(X, dtype=float),
                             columns=self._bundle["features"])
        p = np.asarray(self._mod.predict(self._bundle, X), dtype=float)
        return np.column_stack([1.0 - p, p])


class SeverityAgent:
    """Model scores plus rule flags, reported with their limits."""

    def __init__(
        self,
        bundle_path: Optional[str] = None,
        llm_client: Optional[LLMClient] = None,
        artifacts_dir: Optional[str] = None
    ):
        """Load the v2 artifacts through training/predict.py.

        ``bundle_path`` is kept only so old call sites fail loudly into the
        right place: a path to the retired v4.2 pickle resolves to the
        model_artifacts_v2/ beside it rather than loading stale models.
        Pass ``artifacts_dir`` in new code.
        """
        if artifacts_dir is None and bundle_path:
            bp = Path(bundle_path)
            artifacts_dir = str(bp if bp.is_dir() else bp.parent.parent / "model_artifacts_v2")
        artifacts = Path(artifacts_dir) if artifacts_dir else DEFAULT_ARTIFACTS
        if not (artifacts / "manifest.json").exists():
            raise FileNotFoundError(
                f"v2 model artifacts not found in {artifacts}. "
                "Run python training/train.py from the repository root.")
        self.artifacts_dir = artifacts
        self._predict = _load_predict_module()
        self.version = "5.0.0"
        self.bundle_version = "model_artifacts_v2"
        self.models: Dict[str, Any] = {}
        self.thresholds: Dict[str, float] = {}
        self.feature_importances: Dict[str, Any] = {}
        for key, spec in MODEL_TARGETS.items():
            bundle = self._predict.load_target(spec["artifact"], artifacts=artifacts)
            self.models[key] = {
                "artifact": spec["artifact"], "bundle": bundle,
                "feature_names": bundle["features"],
                "model": _CalibratedModel(self._predict, bundle),
            }
            self.thresholds[key] = bundle["threshold"]
            gains = bundle["spec"].get("top_features_gain_share", {})
            self.feature_importances[key] = [
                {"feature": f, "gain_share": v} for f, v in gains.items()]

        # 11 Physiological Organ Detectors
        self.organ_detectors = [
            RespiratoryDetector(),
            HemodynamicDetector(),
            RenalDetector(),
            NeurologicalDetector(),
            SirsLactateScreen(),
            HepaticDetector(),
            CoagulationDetector(),
            MetabolicDetector(),
            EndocrineDetector(),
            HematologicDetector(),
            NutritionalDetector()
        ]

        # 16 Clinical Syndrome Pattern Evaluators
        self.pattern_evaluators = [
            SirsPerfusionFlagPattern(),
            HypoxemiaFlagPattern(),
            RenalDysfunctionFlagPattern(),
            MultiSystemDysfunctionPattern(),
            ReducedConsciousnessRespiratoryPattern(),
            NarrowPulsePressureHypotensionPattern(),
            AnemiaHypotensionPattern(),
            ThrombocytopeniaCoagulopathyPattern(),
            ReducedConsciousnessPattern(),
            HypotensionWithVasopressorPattern(),
            HypoxemiaWithoutHypercapniaPattern(),
            HypercapniaAcidemiaPattern(),
            CombinedHepaticRenalPattern(),
            SurgicalAdmissionInstabilityPattern(),
            SevereAcidemiaPattern(),
            HyperglycemiaAcidemiaPattern()
        ]

        # Auxiliary Specialized Cognitive Engines
        self.validator = PredictionValidator()
        self.severity_evaluator = SeverityEvaluator()
        self.reasoning_engine = ClinicalReasoningEngine()
        self.narrative_generator = ClinicalNarrativeGenerator()
        self.uncertainty_quantifier = UncertaintyQuantifier()
        self.trend_analyzer = TrendAnalyzer()
        self.similarity_engine = PatientSimilarityEngine()
        self.recommendation_engine = RecommendationEngine()
        self.audit_logger = AuditLogger()

        # LLM Copilot Advisory Engines
        self.copilot_client = llm_client or LLMClient()
        self.reviewer = ClinicalReviewer(self.copilot_client)
        self.chat = BedsideClinicalChat(self.copilot_client)
        self.sbar_generator = SBARGenerator(self.copilot_client)
        self.what_if = WhatIfSimulator(self.copilot_client)

    def predict_probabilities(self, patient_features: Dict[str, Any]) -> Dict[str, float]:
        """Calibrated hour-6 probabilities for the models that may score this record.

        Ineligible targets are absent from the dict -- not 0.0, which reads
        as reassurance, and not None, which breaks comparisons downstream.
        A model that is missing or fails still raises, because that is an
        error rather than a patient the question does not apply to.
        Feature preparation, the pipeline and Platt calibration all live in
        training/predict.py, so inference cannot drift from training.
        """
        eligibility = model_eligibility(patient_features)
        probs: Dict[str, float] = {}
        for target in MODEL_TARGETS:
            if target not in self.models:
                raise ModelPredictionError(
                    f"No '{target}' model loaded (has: {sorted(self.models)}). "
                    "Refusing to report a risk of 0.0 for a model that is not there.")
            if eligibility.get(target):
                continue
            try:
                p_val = float(self._predict.predict(
                    self.models[target]["bundle"], dict(patient_features))[0])
            except Exception as e:
                raise ModelPredictionError(
                    f"'{target}' model failed to predict: {e!r}. "
                    "This is an error, not a low-risk patient.") from e
            if not np.isfinite(p_val) or not 0.0 <= p_val <= 1.0:
                raise ModelPredictionError(
                    f"'{target}' model returned {p_val!r}, which is not a probability.")
            probs[f'p_{target}'] = round(p_val, 4)
        return probs

    def full_assessment(
        self,
        patient_features: Dict[str, Any],
        patient_id: Any = "Bedside-Patient",
        enable_uncertainty: bool = True,
        enable_recommendations: bool = True,
        enable_trends: bool = True,
        enable_similarity: bool = False,
        enable_audit: bool = True,
        enable_copilot: bool = False
    ) -> FullClinicalAssessment:
        """
        Perform complete ICU Guard v5.0 clinical reasoning assessment on a single patient.
        """
        # 1. Model inference. training/predict.py applies the same
        #    deterministic preparation training used, then the pipeline and
        #    Platt calibration; eligibility is decided before any scoring.
        probabilities = self.predict_probabilities(patient_features)
        eligibility = model_eligibility(patient_features)

        # 1b. Rules see cleaned inputs only: canonical names, explicit
        #     units, implausible values as missing, unrecorded urine as
        #     missing rather than anuria.
        rule_features, data_quality_flags = clean_for_rules(patient_features)

        # 2. 11 Organ System Evaluations
        organ_assessments: Dict[str, OrganAssessment] = {}
        for detector in self.organ_detectors:
            organ_assessments[detector.name] = detector.assess(rule_features)

        # 3. 16 Syndrome Pattern Evaluations
        patterns: List[PatternMatch] = []
        for evaluator in self.pattern_evaluators:
            patterns.append(evaluator.evaluate(organ_assessments, rule_features))

        # 4. 6-Layer Clinical Sanity Validation
        validation = self.validator.validate(
            probabilities=probabilities,
            organ_assessments=organ_assessments,
            vitals=rule_features,
            bundle_feature_importances=self.feature_importances
        )

        # 5. Non-Downgrading Severity Arbitration & Safety Overrides
        severity = self.severity_evaluator.evaluate(
            probabilities=probabilities,
            organ_assessments=organ_assessments,
            patterns=patterns,
            vitals=rule_features
        )

        # 6. Causality, Trajectory, and Differential Reasoning
        reasoning = self.reasoning_engine.analyze(
            probabilities=probabilities,
            organ_assessments=organ_assessments,
            patterns=patterns,
            vitals=rule_features
        )

        # 7. Uncertainty Quantification
        uncertainty: Optional[UncertaintyReport] = None
        if enable_uncertainty:
            uncertainty = self.uncertainty_quantifier.quantify(
                probabilities=probabilities,
                vitals=patient_features,
                models=self.models,
                missingness_pct=validation.missingness_rate_pct
            )

        # 8. Actionable Clinical Recommendations
        recommendations: Optional[ReviewPlan] = None
        if enable_recommendations:
            recommendations = self.recommendation_engine.generate_plan(
                severity_tier=severity.final_tier,
                organ_assessments=organ_assessments,
                patterns=patterns,
                vitals=rule_features
            )

        # 9. Dynamic Trends Analysis
        trends: Optional[PatientTrendReport] = None
        if enable_trends:
            trends = self.trend_analyzer.analyze(rule_features)

        # 10. Patient Similarity Matching (Optional)
        similar_cases: Optional[SimilarityReport] = None
        if enable_similarity:
            similar_cases = self.similarity_engine.find_similar_cases(
                patient_vitals=patient_features,
                k=5,
                query_patient_id=patient_id
            )

        # 11. Regulatory Audit Logging
        audit_record: Optional[AuditRecord] = None
        if enable_audit:
            audit_record = self.audit_logger.log_assessment(
                patient_id=patient_id,
                inputs=patient_features,
                probabilities=probabilities,
                severity_tier=severity.final_tier,
                escalation_occurred=severity.escalation_occurred,
                escalation_reasons=severity.escalation_reasons,
                active_red_flags=severity.active_red_flags,
                validation_status=validation.clinical_sanity_status,
                model_version=self.version
            )

        # 12. Bilingual Clinical Narrative Reports
        en_report = self.narrative_generator.generate_english_report(
            patient_id=patient_id,
            probabilities=probabilities,
            organ_assessments=organ_assessments,
            patterns=patterns,
            severity=severity,
            reasoning=reasoning,
            validation=validation,
            uncertainty=uncertainty,
            recommendations=recommendations, eligibility=eligibility
        )

        ar_report = self.narrative_generator.generate_arabic_report(
            patient_id=patient_id,
            probabilities=probabilities,
            organ_assessments=organ_assessments,
            patterns=patterns,
            severity=severity,
            reasoning=reasoning,
            validation=validation,
            uncertainty=uncertainty,
            recommendations=recommendations, eligibility=eligibility
        )

        # 13. Optional Copilot Review & SBAR
        copilot_rev = None
        sbar_doc = None
        if enable_copilot:
            partial_dict = {
                "severity_tier": severity.final_tier,
                "overall_score": severity.overall_score,
                "active_red_flags": severity.active_red_flags,
                "most_prominent_finding": reasoning.most_prominent_finding,
                "trajectory": reasoning.trajectory,
                "patterns": [{"name": p.pattern_name} for p in patterns if p.detected],
                "review_priorities": [{"finding": d.finding_name, "missing_data": d.missing_data} for d in reasoning.review_priorities],
                "recommended_action": severity.recommended_clinical_action
            }
            copilot_rev = self.reviewer.review(partial_dict, patient_features)
            sbar_doc = self.sbar_generator.generate(partial_dict, patient_features)

        return FullClinicalAssessment(
            patient_id=patient_id,
            probabilities=probabilities,
            organ_assessments=organ_assessments,
            patterns=patterns,
            validation=validation,
            severity=severity,
            reasoning=reasoning,
            english_report=en_report,
            arabic_report=ar_report,
            uncertainty=uncertainty,
            recommendations=recommendations,
            trends=trends,
            similar_cases=similar_cases,
            audit_record=audit_record,
            copilot_review=copilot_rev,
            sbar_handoff=sbar_doc,
            data_quality_flags=data_quality_flags,
            model_eligibility=eligibility
        )

    def batch_assess(
        self,
        patients: Union[pd.DataFrame, List[Dict[str, Any]]],
        id_column: str = "patientunitstayid"
    ) -> List[Dict[str, Any]]:
        """
        High-throughput batch assessment optimized for clinical registries and ICU ward monitoring.
        Evaluates 1000+ patients in less than 30 seconds.
        """
        if isinstance(patients, pd.DataFrame):
            patient_list = patients.to_dict(orient='records')
        else:
            patient_list = patients

        results = []
        for p_dict in patient_list:
            pid = p_dict.get(id_column, "Unknown")
            assessment = self.full_assessment(
                patient_features=p_dict,
                patient_id=pid,
                enable_uncertainty=True,
                enable_recommendations=True,
                enable_trends=False,
                enable_similarity=False,
                enable_audit=False,  # Skip file I/O during heavy batch processing
                enable_copilot=False
            )
            results.append({
                "patient_id": pid,
                "severity_tier": assessment.severity.final_tier,
                "overall_score": assessment.severity.overall_score,
                # NaN, not 0.0: ineligible is not low risk, and the loader
                # already renders NaN as not applicable.
                "p_mortality": assessment.probabilities.get('p_mortality', np.nan),
                "p_deterioration": assessment.probabilities.get('p_deterioration', np.nan),
                "mortality_status": assessment.model_eligibility.get('mortality') or "",
                "deterioration_status": assessment.model_eligibility.get('deterioration') or "",
                "active_red_flags_count": len(assessment.severity.active_red_flags),
                "active_patterns": [p.pattern_name for p in assessment.patterns if p.detected],
                "insufficient_systems": assessment.severity.insufficient_systems,
                "rules_version": assessment.rules_version,
                "recommended_action": assessment.severity.recommended_clinical_action
            })

        return results
