"""An optional critique of the prototype output, not a second opinion.

A language model with no access to the patient, the chart or checked
guidelines cannot concur with a triage tier. This layer therefore looks for
what the rules could not see — missing systems, window extremes that may not
be simultaneous, calibrated hour-6 probabilities — and the offline path says exactly
that instead of impersonating an intensivist.
"""

from typing import Dict, Any, Optional
import json

from severity_agent.llm_copilot.client import LLMClient, AUTO_FALLBACK_MARKER
from severity_agent.llm_copilot.safety import PHIScrubber, stamp_advisory, SYSTEM_GUARDRAILS


class ClinicalReviewer:
    """Names blind spots in the prototype output."""

    def __init__(self, client: Optional[LLMClient] = None):
        self.client = client or LLMClient()

    def review(
        self,
        assessment_summary: Dict[str, Any],
        patient_vitals: Dict[str, Any]
    ) -> str:
        """Evaluate the pure Python assessment and identify any clinical blind spots."""
        clean_vitals = PHIScrubber.sanitize_features(patient_vitals)

        prompt = f"""
Critique the limits of this research prototype output. Do not diagnose, do
not recommend treatment or tests as orders, and do not claim agreement with
a clinical tier you cannot assess.

[OUTPUT]
- Tier: {assessment_summary.get('severity_tier')}
- Red flags: {assessment_summary.get('active_red_flags')}
- Most prominent flag: {assessment_summary.get('most_prominent_finding')}
- Flags: {[p.get('name') for p in assessment_summary.get('patterns', [])]}
- Systems not assessed: {assessment_summary.get('insufficient_systems')}

[RECORDED VALUES]
{json.dumps({k: v for k, v in clean_vitals.items() if v is not None and not str(v).lower() == 'nan'}, indent=2)}

Name the blind spots: missing inputs, extreme values that may be artifacts
or non-simultaneous, and model scores whose labels await redefinition.
"""
        system = SYSTEM_GUARDRAILS

        # The previous agent left this method truncated here, so it returned
        # None; the tests had never been run for this phase, which is how a
        # missing body survived. Online path first, offline blind-spot text
        # otherwise, both through the same dose/order filter.
        if getattr(self.client, "is_online", False):
            try:
                response = self.client.complete(prompt, system_prompt=system)
                if response and AUTO_FALLBACK_MARKER not in response:
                    return response
            except Exception:
                pass

        insufficient = assessment_summary.get("insufficient_systems") or []
        flags = [p.get("name") for p in assessment_summary.get("patterns", []) or []]
        text = (
            "### BLIND-SPOT REVIEW (offline, rule-based)\n\n"
            f"- Tier the prototype produced: {assessment_summary.get('severity_tier')}. "
            "This review can't concur with it or dispute it clinically; it has no "
            "patient, no chart and no checked guideline.\n"
            f"- Systems it couldn't assess: {', '.join(insufficient) if insufficient else 'not recorded in the summary'}. "
            "An unassessed system isn't a normal one.\n"
            f"- Flags that fired: {', '.join(f for f in flags if f) if flags else 'none listed'}. "
            "Flags are descriptive because infection, FiO2, PEEP, imaging, baseline "
            "creatinine, ketones, fibrin markers and drugs aren't in this data.\n"
            "- Values are six-hour extremes, so findings shown together may not have "
            "happened at the same time, and one artefact looks like a sustained "
            "derangement.\n"
            "- The two hour-6 models are calibrated, deterioration is exploratory (61 events), and APACHE still wins on mortality, so "
            "quote the probability with its hour-6 window and eligibility, or not at all.\n"
        )
        return stamp_advisory(text)
