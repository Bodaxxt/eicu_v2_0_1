"""ICU Guard: an educational research prototype on historical demo data.

Not a medical device and not for clinical use. Two calibrated hour-6 models
score only the patients their questions apply to; rule outputs are flags for review rather
than diagnoses, and the system recommends no treatment.

- clinical_language: the one place review-flag wording and disclaimers live.
- config: rule thresholds, with borrowed bands and judgement calls labelled.
- data_quality: units, plausibility, and missing-versus-zero.
- detectors: eleven rules over recorded values, or insufficient data.
- patterns: sixteen combinations of findings in one six-hour window.
- validator: missingness and consistency checks, not clinical validation.
- severity: non-downgrading tier arbitration.
- reasoning: descriptive co-occurrence summary and its limits.
- uncertainty: missingness, sensitivity and hand-set margins.
- trends: window variability; direction is not assessable.
- similarity: nearest demo-cohort rows, descriptively.
- recommendations: flags for clinician review, never treatment.
- audit: local hash-chained provenance log, not regulatory compliance.
- llm_copilot: optional, disabled without a key, and barred from dosing.
"""

from severity_agent.agent import SeverityAgent, FullClinicalAssessment
from severity_agent.detectors import (
    OrganAssessment,
    BaseOrganDetector,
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
    BasePattern,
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
from severity_agent.severity import SeverityEvaluator, SeverityAssessment
from severity_agent.reasoning import ClinicalReasoningEngine, ClinicalReasoningReport, ReviewPriority
from severity_agent.narrative import ClinicalNarrativeGenerator
from severity_agent.uncertainty import UncertaintyQuantifier, UncertaintyReport, TargetUncertainty
from severity_agent.trends import TrendAnalyzer, PatientTrendReport, VariableTrend
from severity_agent.similarity import PatientSimilarityEngine, SimilarityReport, SimilarCase
from severity_agent.recommendations import RecommendationEngine, ReviewPlan, ReviewFlagItem
from severity_agent.audit import AuditLogger, AuditRecord
from severity_agent.llm_copilot import (
    ClinicalReviewer,
    BedsideClinicalChat,
    SBARGenerator,
    WhatIfSimulator,
    LLMClient,
    PHIScrubber,
    stamp_advisory
)

__version__ = "5.0.0"

__all__ = [
    # Core Agent
    "SeverityAgent",
    "FullClinicalAssessment",
    # Detectors
    "OrganAssessment",
    "BaseOrganDetector",
    "RespiratoryDetector",
    "HemodynamicDetector",
    "RenalDetector",
    "NeurologicalDetector",
    "SirsLactateScreen",
    "HepaticDetector",
    "CoagulationDetector",
    "MetabolicDetector",
    "EndocrineDetector",
    "HematologicDetector",
    "NutritionalDetector",
    # Patterns
    "PatternMatch",
    "BasePattern",
    "SirsPerfusionFlagPattern",
    "HypoxemiaFlagPattern",
    "RenalDysfunctionFlagPattern",
    "MultiSystemDysfunctionPattern",
    "ReducedConsciousnessRespiratoryPattern",
    "NarrowPulsePressureHypotensionPattern",
    "AnemiaHypotensionPattern",
    "ThrombocytopeniaCoagulopathyPattern",
    "ReducedConsciousnessPattern",
    "HypotensionWithVasopressorPattern",
    "HypoxemiaWithoutHypercapniaPattern",
    "HypercapniaAcidemiaPattern",
    "CombinedHepaticRenalPattern",
    "SurgicalAdmissionInstabilityPattern",
    "SevereAcidemiaPattern",
    "HyperglycemiaAcidemiaPattern",
    # Reasoning & Severity & Validation
    "PredictionValidator",
    "ValidationReport",
    "SeverityEvaluator",
    "SeverityAssessment",
    "ClinicalReasoningEngine",
    "ClinicalReasoningReport",
    "ReviewPriority",
    "ClinicalNarrativeGenerator",
    # Advanced Tools
    "UncertaintyQuantifier",
    "UncertaintyReport",
    "TargetUncertainty",
    "TrendAnalyzer",
    "PatientTrendReport",
    "VariableTrend",
    "PatientSimilarityEngine",
    "SimilarityReport",
    "SimilarCase",
    "RecommendationEngine",
    "ReviewPlan",
    "ReviewFlagItem",
    "AuditLogger",
    "AuditRecord",
    # LLM Copilot
    "ClinicalReviewer",
    "BedsideClinicalChat",
    "SBARGenerator",
    "WhatIfSimulator",
    "LLMClient",
    "PHIScrubber",
    "stamp_advisory",
]
