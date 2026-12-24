"""A descriptive summary of which flags fired together. Nothing more.

The previous version called itself a causal inference engine. It picked a
template from the first condition that matched, drew arrows between findings
that merely shared a six-hour window, projected twelve-hour risk by
multiplying a probability by 1.35, claimed that restoring blood pressure
would cut deterioration by 35 percent because the code multiplied by 0.65,
and printed differential-diagnosis percentages made by normalising hand-set
points — sometimes with supporting evidence that was not in the record.

None of that survived contact with the data, so it is gone rather than
renamed. What remains is what the aggregates can honestly support: which
systems flagged, which combinations fired, which systems could not be
assessed, and an explicit statement that direction of travel cannot be read
from window extremes. Trajectory and treatment effects need time series and
a study design this project does not have.
"""

from dataclasses import dataclass, field
from typing import Dict, Any, List
import logging

from severity_agent.clinical_language import missing_context
from severity_agent.detectors import OrganAssessment
from severity_agent.patterns import PatternMatch

logger = logging.getLogger(__name__)

_PRIORITY = {"IMMEDIATE": 0, "URGENT": 1, "MONITOR": 2, "ROUTINE": 3}


@dataclass
class ReviewPriority:
    """A finding worth reviewing first. Deliberately carries no probability:
    hand-set points normalised to 100 are not a likelihood."""
    finding_name: str
    supporting_evidence: List[str]
    missing_data: str
    urgency: str = "MONITOR"


@dataclass
class ClinicalReasoningReport:
    """Co-occurring flags and the limits of what they mean."""
    co_occurring_flags: List[str]
    summary_narrative: str
    trajectory: str                 # always NOT_ASSESSABLE from aggregates
    trajectory_evidence: List[str]
    review_priorities: List[ReviewPriority]
    most_prominent_finding: str
    limitations: List[str] = field(default_factory=list)


class ClinicalReasoningEngine:
    """Summarises rule output without inventing causes or probabilities."""

    def analyze(
        self,
        probabilities: Dict[str, float],
        organ_assessments: Dict[str, OrganAssessment],
        patterns: List[PatternMatch],
        vitals: Dict[str, Any]
    ) -> ClinicalReasoningReport:
        flagged = {n: a for n, a in organ_assessments.items() if a.at_least(1)}
        severe = {n: a for n, a in organ_assessments.items() if a.at_least(2)}
        unassessed = [n for n, a in organ_assessments.items() if a.grade is None]
        detected = sorted(
            (p for p in patterns if p.detected),
            key=lambda p: _PRIORITY.get(p.urgency_tier, 3),
        )

        co_occurring = [p.pattern_name for p in detected] or [
            f"{n} grade {a.grade}" for n, a in severe.items()
        ]
        most_prominent = (
            detected[0].pattern_name if detected
            else (f"{next(iter(severe))} flag" if severe
                  else "No rule flag on the data available")
        )

        if detected or severe:
            parts = [
                f"{len(severe)} system(s) graded 2 or above "
                f"({', '.join(severe) or 'none'}) and {len(detected)} combination "
                "rule(s) fired in the same six-hour window."
            ]
        else:
            parts = ["No system reached grade 2 and no combination rule fired."]
        parts.append(
            "These findings share a window; the data does not show that one caused "
            "another, or even that the extreme values occurred at the same time."
        )
        if unassessed:
            parts.append(
                f"{len(unassessed)} system(s) could not be assessed "
                f"({', '.join(unassessed)}), so the picture is incomplete."
            )

        priorities = [
            ReviewPriority(
                finding_name=p.pattern_name,
                supporting_evidence=list(p.diagnostic_criteria_met),
                missing_data=missing_context(p.pattern_name),
                urgency=p.urgency_tier,
            )
            for p in detected[:3]
        ]
        if not priorities:
            priorities = [
                ReviewPriority(n, list(a.clinical_evidence), missing_context(n),
                               "URGENT" if a.at_least(3) else "MONITOR")
                for n, a in list(severe.items())[:3]
            ]

        return ClinicalReasoningReport(
            co_occurring_flags=co_occurring,
            summary_narrative=" ".join(parts),
            trajectory="NOT_ASSESSABLE",
            trajectory_evidence=[
                "Inputs are minima, maxima and means over six hours. They show how "
                "far values ranged, not whether the patient was improving or "
                "worsening, so no trajectory or twelve-hour projection is reported."
            ],
            review_priorities=priorities,
            most_prominent_finding=most_prominent,
            limitations=[
                "No causal claim: co-occurrence in one window is not a mechanism.",
                "No differential probabilities: the data cannot support calibrated "
                "likelihoods for competing diagnoses.",
                "No treatment-effect estimate: that needs a study design, not a "
                "multiplier in code.",
                f"{len(flagged)} of {len(organ_assessments)} systems flagged at "
                f"grade 1 or above; {len(unassessed)} were not assessed.",
            ],
        )
