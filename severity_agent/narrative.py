"""Plain-language reports in English and Arabic.

The reports state what the models scored, what the rules flagged, what could
not be assessed, and what none of it means. They contain no treatment orders,
no doses, no syndrome diagnoses, no causal chain and no coverage guarantee,
because the underlying data supports none of those things. The two v2 models
are calibrated and stand at hour 6; where a question does not apply -- most
often a patient already on organ support -- the report says so instead of
printing a number, and it says APACHE still wins on mortality.
"""

from typing import Dict, Any, List, Optional
import logging

from severity_agent.clinical_language import DISCLAIMER, INTENDED_USE
from severity_agent.detectors import OrganAssessment
from severity_agent.patterns import PatternMatch
from severity_agent.validator import ValidationReport
from severity_agent.severity import SeverityAssessment
from severity_agent.reasoning import ClinicalReasoningReport

logger = logging.getLogger(__name__)

# Labels and limits come from config.MODEL_TARGETS, so a report cannot
# describe a target the models no longer have.
from severity_agent.config import MODEL_TARGETS

TARGET_NOTES = {f"p_{k}": (v["label"], v["note"]) for k, v in MODEL_TARGETS.items()}

def _pct(probabilities: Dict[str, float], key: str) -> str:
    value = probabilities.get(key)
    return "not available" if value is None else f"{value * 100:.1f}%"


class ClinicalNarrativeGenerator:
    """Produces structured summaries in English and Arabic."""

    def generate_english_report(self, patient_id, probabilities, organ_assessments,
                                patterns, severity, reasoning, validation,
                                uncertainty=None, recommendations=None, eligibility=None) -> str:
        lines = ["=" * 78,
                 "  ICU GUARD — RESEARCH PROTOTYPE REPORT",
                 f"  Patient ID: {patient_id} | Tier: {severity.final_tier}",
                 "  " + DISCLAIMER,
                 "=" * 78,
                 "\n1. MODEL PROBABILITIES (calibrated, at hour 6; model_artifacts_v2):"]
        eligibility = eligibility or {}
        for key, (label, note) in TARGET_NOTES.items():
            why = eligibility.get(key[2:])
            shown = why if (why and probabilities.get(key) is None) else _pct(probabilities, key)
            lines.append(f"   * {label}: {shown}")
            lines.append(f"       Note: {note}.")
        lines.append("   * No severity probability exists: that target was circular "
                     "and was not retrained. APACHE IV, where shown, is a "
                     "first-24-hour score, not an hour-6 prediction.")
        lines.append(f"   * Composite tier score: {severity.overall_score:.1f} / 10.0 "
                     "(hand-weighted index, not a probability)")
        if uncertainty is not None and getattr(uncertainty, "targets", None):
            lines.append("   * Approximate margins (hand-set offsets, no coverage guarantee):")
            for name, info in uncertainty.targets.items():
                lines.append(f"       - {name}: [{info.approx_margin_lower*100:.1f}% - "
                             f"{info.approx_margin_upper*100:.1f}%]")
            lines.append(f"   * {uncertainty.clinical_advisory}")

        if severity.escalation_occurred:
            lines.append("\n2. WHY THE TIER IS HIGHER THAN THE MODEL ALONE:")
            lines.append(f"   * Model tier {severity.ml_base_tier} -> {severity.final_tier}")
            lines += [f"   * {r}" for r in severity.escalation_reasons]

        assessed = sum(1 for a in organ_assessments.values() if a.grade is not None)
        lines.append(f"\n3. RULE FLAGS BY SYSTEM ({assessed} of {len(organ_assessments)} assessed):")
        for name, a in organ_assessments.items():
            grade = "insufficient data" if a.grade is None else f"grade {a.grade} of 3"
            lines.append(f"   * {name}: {grade} — {a.description}")
            lines += [f"       - {ev}" for ev in a.clinical_evidence[:2]]

        active = [p for p in patterns if p.detected]
        lines.append("\n4. FINDINGS THAT OCCURRED TOGETHER (flags, not diagnoses):")
        if active:
            for p in active:
                lines.append(f"   * [{p.urgency_tier}] {p.pattern_name} "
                             f"(rule strength {p.confidence.lower()})")
                lines += [f"       - {c}" for c in p.diagnostic_criteria_met]
                lines.append(f"       {p.clinical_recommendation}")
        else:
            lines.append("   * No combination rule fired on the data available.")

        lines.append("\n5. SUMMARY AND ITS LIMITS:")
        lines.append(f"   * {reasoning.summary_narrative}")
        lines.append(f"   * Trajectory: not assessable. {reasoning.trajectory_evidence[0]}")
        lines += [f"   * {item}" for item in reasoning.limitations]

        lines.append("\n6. FLAGS FOR CLINICIAN REVIEW:")
        lines.append(f"   {severity.recommended_clinical_action}")
        if recommendations is not None:
            for item in recommendations.items:
                lines.append(f"   * [{item.urgency}] {item.action_text}")
            lines += [f"   * Limitation: {x}" for x in recommendations.data_limitations]

        lines.append("\n7. DATA QUALITY AND INTENDED USE:")
        lines.append(f"   * Validation: {validation.clinical_sanity_status}; "
                     f"missingness {validation.missingness_rate_pct:.1f}%")
        lines += [f"   * Warning: {w}" for w in (validation.warnings or [])]
        lines.append(f"   * {INTENDED_USE}")
        lines.append("=" * 78)
        return "\n".join(lines)

    def generate_arabic_report(self, patient_id, probabilities, organ_assessments,
                               patterns, severity, reasoning, validation,
                               uncertainty=None, recommendations=None, eligibility=None) -> str:
        tiers = {"CRITICAL": "حرج", "HIGH": "عالي", "MODERATE": "متوسط", "STABLE": "منخفض"}
        lines = ["=" * 78,
                 "  ICU GUARD — تقرير نموذج بحثي تجريبي",
                 f"  رقم الحالة: {patient_id} | المستوى: {tiers.get(severity.final_tier, severity.final_tier)}",
                 "  نموذج بحثي على بيانات تاريخية تجريبية — ليس للاستخدام السريري، "
                 "والمخرجات أعلام للمراجعة لا تشخيصات، والنظام لا يوصي بعلاج.",
                 "=" * 78,
                 "\n١. احتمالات النماذج (معايرة، عند الساعة السادسة):",
                 f"   * الوفاة داخل المستشفى: {_pct(probabilities, 'p_mortality') if probabilities.get('p_mortality') is not None else ((eligibility or {}).get('mortality') or 'غير منطبق')} "
                 "(ليست وفاة ٢٨ يومًا، وAPACHE IV ما زال أفضل منها على الصفوف نفسها لأنه رأى ٢٤ ساعة)",
                 f"   * بدء جديد لدعم الأعضاء في الـ٢٤ ساعة التالية (استكشافي): {_pct(probabilities, 'p_deterioration') if probabilities.get('p_deterioration') is not None else ((eligibility or {}).get('deterioration') or 'غير منطبق')} "
                 "(٦١ حدثًا فقط، ولا يُعرض لمن كان على دعم أعضاء بالفعل)",
                 "   * لا يوجد احتمال شدة: الهدف كان دائريًا ولم يُعاد تدريبه."]
        assessed = sum(1 for a in organ_assessments.values() if a.grade is not None)
        lines.append(f"\n٢. أعلام القواعد ({assessed} من {len(organ_assessments)} نظامًا تم تقييمها):")
        for name, a in organ_assessments.items():
            grade = "بيانات غير كافية" if a.grade is None else f"درجة {a.grade} من ٣"
            lines.append(f"   * {name}: {grade} — {a.description}")
        active = [p for p in patterns if p.detected]
        lines.append("\n٣. نتائج ظهرت معًا في النافذة نفسها (أعلام، لا تشخيصات):")
        lines += [f"   * {p.pattern_name}: {p.clinical_recommendation}" for p in active] or \
                 ["   * لم تُفعَّل أي قاعدة مركّبة على البيانات المتاحة."]
        lines.append("\n٤. الملخص وحدوده:")
        lines.append(f"   * {reasoning.summary_narrative}")
        lines.append("   * الاتجاه الزمني غير قابل للتقييم من مجمّعات ست ساعات، "
                     "ولا توجد دعوى سببية أو تقدير لأثر علاج.")
        lines.append("\n٥. أعلام لمراجعة طبيب:")
        lines.append(f"   {severity.recommended_clinical_action}")
        if recommendations is not None:
            lines += [f"   * [{i.urgency}] {i.action_text}" for i in recommendations.items]
        lines.append(f"\n٦. الاستخدام المقصود: {INTENDED_USE}")
        lines.append("=" * 78)
        return "\n".join(lines)
