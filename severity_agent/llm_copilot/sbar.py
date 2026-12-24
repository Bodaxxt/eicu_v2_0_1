"""An SBAR-shaped summary of one historical record, for teaching.

The structure is borrowed because it is readable, not because this is a
handoff. The record is a six-hour aggregate from a demo cohort, the
recommendation section contains review flags only, and no monitoring
frequency, escalation trigger or treatment appears anywhere in it.
"""

from typing import Dict, Any, Optional
import json

from severity_agent.llm_copilot.client import LLMClient
from severity_agent.llm_copilot.safety import PHIScrubber, stamp_advisory


class SBARGenerator:
    """SBAR-shaped teaching summary of a historical record."""

    def __init__(self, client: Optional[LLMClient] = None):
        self.client = client or LLMClient()

    def generate(
        self,
        assessment_summary: Dict[str, Any],
        patient_vitals: Dict[str, Any],
        shift_notes: str = ""
    ) -> str:
        """Build the summary from rule flags and recorded extremes."""
        clean_vitals = PHIScrubber.sanitize_features(patient_vitals)

        tier = assessment_summary.get('severity_tier', 'MODERATE')
        score = assessment_summary.get('overall_score', 5.0)
        trajectory = assessment_summary.get('trajectory', 'STABLE')
        primary = assessment_summary.get('most_prominent_finding', 'Systemic Stress')
        red_flags = assessment_summary.get('active_red_flags', [])
        patterns = [p.get('name') for p in assessment_summary.get('patterns', [])]
        recommended_action = assessment_summary.get('recommended_action', 'No review flag was supplied with this summary.')

        # Extract vital sign snapshots
        hr = clean_vitals.get('heartrate_mean', 'N/A')
        bp = clean_vitals.get('meanbp_min', 'N/A')
        rr = clean_vitals.get('respiration_max', 'N/A')
        sao2 = clean_vitals.get('sao2_min', 'N/A')
        cr = clean_vitals.get('creatinine_max', 'N/A')
        lactate = clean_vitals.get('lactate_max', 'N/A')

        # Comorbidities
        comorbs = []
        if clean_vitals.get('has_diabetes') == 1: comorbs.append("Diabetes Mellitus")
        if clean_vitals.get('has_hypertension') == 1: comorbs.append("Hypertension")
        if clean_vitals.get('has_chf') == 1: comorbs.append("Congestive Heart Failure")
        if clean_vitals.get('has_copd') == 1: comorbs.append("COPD")
        if clean_vitals.get('has_ckd') == 1: comorbs.append("Chronic Kidney Disease")
        comorb_str = ", ".join(comorbs) if comorbs else "No major chronic comorbidities documented"

        # Deterministic SBAR template
        sbar_text = f"""
================================================================================
  SBAR-SHAPED SUMMARY OF A HISTORICAL RECORD (NOT A HANDOFF)
================================================================================
[S] SITUATION:
- Patient Triage Level: {tier} (Composite Severity Score: {score:.1f}/10.0)
- Trajectory: not assessable from six-hour aggregates
- Most prominent flag: {primary}
- Extreme recorded values: {'; '.join(red_flags) if red_flags else 'None active'}

[B] BACKGROUND:
- Baseline Comorbidities: {comorb_str}
- Support recorded: {'vasopressor recorded in window (drug and dose unknown)' if clean_vitals.get('vasopressor_6h') == 1 else 'no vasopressor recorded'}; {'ventilation recorded in window (settings unknown)' if clean_vitals.get('ventilation_6h') == 1 else 'no ventilation recorded'}
- Additional Shift Notes: {shift_notes if shift_notes else 'none'}

[A] ASSESSMENT:
- Window aggregates (extremes may not be simultaneous): HR Mean={hr} bpm | MAP Min={bp} mmHg | RR Max={rr} /min | SaO2 Min={sao2}%
- Laboratory extremes: Serum Creatinine Max={cr} mg/dL | Serum Lactate Max={lactate} mmol/L
- Flags that fired together: {', '.join(patterns) if patterns else 'none on the data available'}
- Systems not assessed: {', '.join(assessment_summary.get('insufficient_systems', []) or []) or 'none'}

[R] REVIEW FLAGS (no treatment is recommended):
- {recommended_action}
- Two calibrated hour-6 models; deterioration is exploratory and absent where organ support had already started. APACHE still wins on mortality.
- Missing from this data entirely: infection, FiO2, PEEP, imaging, baseline
  creatinine, ketones, D-dimer, fibrinogen and drugs.
================================================================================
"""
        return stamp_advisory(sbar_text.strip())
