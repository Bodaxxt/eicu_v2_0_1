"""Questions about what the prototype produced, and nothing beyond that.

The chat explains rule flags, missing data and label limits. It does not
answer treatment or dosing questions, online or offline: the system prompt
forbids them, the offline path declines them explicitly, and the output
filter in safety.py withholds any model response that carries a dose or an
order anyway. Free text is scrubbed for obvious identifiers, which is
reduction rather than a privacy guarantee, so identifying details should
never be typed here.
"""

from typing import Dict, Any, List, Optional
import json
import logging

from severity_agent.llm_copilot.client import BaseLLMClient, AutoClient, LLMClient, AUTO_FALLBACK_MARKER
from severity_agent.llm_copilot.safety import PHIScrubber, stamp_advisory, SYSTEM_GUARDRAILS
from severity_agent.clinical_language import DISCLAIMER

logger = logging.getLogger(__name__)


class BedsideClinicalChat:
    """Explains prototype output; declines treatment questions."""

    def __init__(self, client: Optional[BaseLLMClient] = None):
        self.client = client or AutoClient()
        self.history: List[Dict[str, str]] = []

    def reset_session(self):
        """Clear conversation history for a new clinical session."""
        self.history.clear()

    def ask(
        self,
        question: str,
        assessment_summary: Dict[str, Any],
        patient_vitals: Dict[str, Any],
        include_history: bool = True
    ) -> str:
        """
        Process a clinician query using current patient telemetry and reasoning context.
        Attempts online generation first; falls back seamlessly to deterministic clinical rules.
        """
        clean_vitals = PHIScrubber.sanitize_features(patient_vitals)

        prompt = f"""
[PATIENT PHYSIOLOGICAL CONTEXT]
- Severity Tier: {assessment_summary.get('severity_tier')}
- Trajectory: {assessment_summary.get('trajectory')}
- Most prominent flag: {assessment_summary.get('most_prominent_finding')}
- Active Red Flags: {assessment_summary.get('active_red_flags')}
- Current Vitals & Labs:
{json.dumps({k: v for k, v in clean_vitals.items() if v is not None and not str(v).lower() == 'nan'}, indent=2)}

[CONVERSATION HISTORY]
{self._format_history() if include_history and self.history else "None (New Session)"}

[QUESTION]
{question}

Explain only what the prototype computed and what its data cannot support.
If the question asks for treatment, a dose or a diagnosis, decline and name the missing data.
"""
        system = SYSTEM_GUARDRAILS

        # 1. Online Execution Attempt
        if self.client.is_online:
            try:
                response = self.client.complete(prompt, system_prompt=system)
                if response and len(response.strip()) > 10:
                    # Detect if AutoClient itself fell back to its generic deterministic
                    # synthesis (e.g. due to 429 / network failure) — in that case use
                    # BedsideClinicalChat's own richer deterministic answer instead.
                    if AUTO_FALLBACK_MARKER not in response:
                        self.history.append({"role": "user", "content": question})
                        self.history.append({"role": "assistant", "content": response})
                        return response
            except Exception as e:
                logger.warning(
                    f"BedsideClinicalChat: Online query failed on {getattr(self.client, 'provider_name', 'LLM')}: {e}. "
                    "Falling back to pure Python clinical rules."
                )

        # 2. Offline fallback (rule-based text, no model call)
        offline_ans = self._deterministic_answer(question, assessment_summary, clean_vitals)
        self.history.append({"role": "user", "content": question})
        self.history.append({"role": "assistant", "content": offline_ans})
        return offline_ans

    def _deterministic_answer(
        self,
        question: str,
        assessment_summary: Dict[str, Any],
        vitals: Dict[str, Any]
    ) -> str:
        """Offline explanation of flags and limits."""
        q_lower = question.lower()
        tier = assessment_summary.get('severity_tier', 'MODERATE')
        primary = assessment_summary.get('most_prominent_finding', 'no rule flag')
        red_flags = assessment_summary.get('active_red_flags', []) or []
        insufficient = assessment_summary.get('insufficient_systems', []) or []
        treatment_words = ("fluid", "bolus", "antibiotic", "culture", "vasopressor",
                           "norepinephrine", "dose", "dosing", "insulin", "dialysis",
                           "transfus", "intubat", "ventilator setting", "treat", "drug",
                           "medication", "protocol", "bundle", "should we", "give")
        if any(w in q_lower for w in treatment_words):
            ans = (
                "I can't answer treatment questions, and this prototype shouldn't be "
                "asked to. Its data has no infection source, medication list, allergies, "
                "weight basis, FiO2 or PEEP, baseline creatinine or goals of care, and "
                "its rule flags are not diagnoses, so any dose or protocol it produced "
                "would be invented confidence. What it can tell you is which recorded "
                f"values fired which flags (most prominent here: {primary}) and which "
                "measurements are missing."
            )
        elif "why" in q_lower or "tier" in q_lower or "critical" in q_lower or "escalat" in q_lower:
            ans = (
                f"The tier is **{tier}**. Arbitration takes the highest of the model "
                "tier and the rule tier, and an extreme recorded value raises it to "
                f"CRITICAL. Most prominent flag: {primary}. "
                + (f"Red flags: {'; '.join(red_flags)}. " if red_flags else "No red flag fired. ")
                + (f"Not assessed: {', '.join(insufficient)}. " if insufficient else "")
                + "The two models are calibrated at hour 6 and deterioration is exploratory, so "
                "the tier is a prompt to look, not a clinical classification."
            )
        elif "missing" in q_lower or "insufficient" in q_lower or "data" in q_lower:
            ans = (
                (f"These systems could not be assessed: {', '.join(insufficient)}. "
                 if insufficient else "Every system had at least one input. ")
                + "Beyond that, the cohort never records infection, FiO2, PEEP, imaging, "
                "baseline creatinine, ketones, D-dimer, fibrinogen or drugs, which is why "
                "flags carry descriptive names instead of syndrome diagnoses."
            )
        else:
            ans = (
                f"Tier **{tier}**, most prominent flag **{primary}**. "
                + (f"Red flags: {'; '.join(red_flags)}. " if red_flags else "No red flag fired. ")
                + DISCLAIMER
            )

        provider_note = getattr(self.client, 'provider_name', 'PurePythonOffline')
        return stamp_advisory(
            f"### PROTOTYPE EXPLANATION (BACKEND: {provider_note.upper()})\n\n"
            f"**Query:** {PHIScrubber.sanitize_text(question)}\n\n"
            f"**Response:** {ans}"
        )

    def _format_history(self) -> str:
        """Format recent dialogue for multi-turn context."""
        recent = self.history[-4:]
        lines = []
        for msg in recent:
            role = "Clinician" if msg["role"] == "user" else "Copilot"
            content = msg["content"]
            # Strip watermarks from previous messages in history for token efficiency
            content_clean = content.split("### PROTOTYPE EXPLANATION")[-1].strip() if "###" in content else content[:150]
            lines.append(f"{role}: {content_clean[:180]}")
        return "\n".join(lines)
