"""Deliberately disabled: this prototype cannot predict a treatment response.

The previous version asked a language model to narrate how a particular
patient would respond to fluids, vasopressors or intubation, and fell back to
templates that did the same. That is the least defensible output a student
prototype can produce. The data is a six-hour aggregate with no drug doses, no
timing, no cardiac assessment and no counterfactual design, so any predicted
response would be fluent invention.

The class keeps its API so callers do not break, but it now explains what
would be needed instead of simulating anything. Re-enabling it would require
time-series data, a stated causal design and clinical supervision.
"""

from typing import Dict, Any, Optional

from severity_agent.llm_copilot.client import LLMClient
from severity_agent.llm_copilot.safety import stamp_advisory


class WhatIfSimulator:
    """Explains why individual treatment response is not simulated."""

    def __init__(self, client: Optional[LLMClient] = None):
        self.client = client or LLMClient()

    def simulate(self, intervention_scenario: str,
                 assessment_summary: Dict[str, Any],
                 patient_vitals: Dict[str, Any]) -> str:
        insufficient = assessment_summary.get('insufficient_systems', []) or []
        text = (
            "### TREATMENT RESPONSE NOT SIMULATED\n\n"
            "ICU Guard cannot estimate how this patient would respond to an "
            "intervention, so it does not try. The record is a six-hour aggregate "
            "from a historical demo cohort: drug names and doses, timing, fluid "
            "volumes, FiO2, PEEP, cardiac function, infection source and goals of "
            "care are all absent, and extreme values may not even have occurred "
            "together. A fluent narrative built on that would look like physiology "
            "while carrying no evidence.\n\n"
            f"What the prototype can show instead: tier "
            f"{assessment_summary.get('severity_tier', 'unknown')}, most prominent flag "
            f"{assessment_summary.get('most_prominent_finding', 'none')}"
            + (f", and {', '.join(insufficient)} not assessed." if insufficient else ".")
            + "\n\nEstimating treatment effects would need time-series data, a stated "
            "causal design with confounding handled, and clinical supervision. None "
            "of that exists in this project yet."
        )
        return stamp_advisory(text)
