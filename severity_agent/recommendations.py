"""Flags for clinician review — the only "recommendation" this system makes.

Earlier versions of this module produced treatment protocols with drug names,
doses and timings, chosen by an if/elif chain over weak rule flags. That was
unsafe in two ways. The data does not establish the diagnoses those protocols
assumed, and the chain itself meant a patient matching two patterns received
the first protocol while the caution belonging to the second never appeared.

This module therefore recommends no treatment at all. It lists every flag
that fired, in priority order, with the recorded values behind it and the
information the dataset does not contain. Nothing is suppressed because
another flag came first, and systems that could not be assessed are listed
rather than quietly dropped.
"""

from dataclasses import dataclass, field
from typing import Dict, Any, List
import logging

from severity_agent.clinical_language import flag_for_review, missing_context
from severity_agent.detectors import OrganAssessment
from severity_agent.patterns import PatternMatch

logger = logging.getLogger(__name__)

_PRIORITY = {"IMMEDIATE": 0, "URGENT": 1, "MONITOR": 2, "ROUTINE": 3}


@dataclass
class ReviewFlagItem:
    """One finding a clinician would need to look at, and why."""
    category: str        # "FLAG" or "INSUFFICIENT_DATA"
    action_text: str     # always a request for review, never an order
    urgency: str         # review priority: IMMEDIATE/URGENT/MONITOR/ROUTINE
    missing_data: str    # what this dataset cannot tell you about it
    rationale: str       # the recorded values that raised the flag


@dataclass
class ReviewPlan:
    """Every raised flag plus the limits of the underlying data."""
    headline: str
    items: List[ReviewFlagItem]
    priority_flags: List[str]
    data_limitations: List[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [f"=== FLAGS FOR CLINICIAN REVIEW: {self.headline} ==="]
        for it in self.items:
            lines.append(f"[{it.urgency}] {it.action_text}")
        return "\n".join(lines)


class RecommendationEngine:
    """Assembles review flags. The name is kept for the public API; it does
    not recommend treatment, and it must not start doing so again."""

    def generate_plan(
        self,
        severity_tier: str,
        organ_assessments: Dict[str, OrganAssessment],
        patterns: List[PatternMatch],
        vitals: Dict[str, Any]
    ) -> ReviewPlan:
        items: List[ReviewFlagItem] = []
        detected = sorted(
            (p for p in patterns if p.detected),
            key=lambda p: _PRIORITY.get(p.urgency_tier, 3),
        )
        for p in detected:
            reason = "; ".join(p.diagnostic_criteria_met)
            items.append(ReviewFlagItem(
                category="FLAG",
                action_text=flag_for_review(p.pattern_name, reason),
                urgency=p.urgency_tier,
                missing_data=missing_context(p.pattern_name),
                rationale=reason or "Rule combination fired on the recorded values.",
            ))

        # Systems graded 2-3 that no combination rule happened to mention.
        covered = " ".join(it.action_text for it in items)
        for name, assessment in organ_assessments.items():
            if assessment.at_least(2) and assessment.description not in covered:
                reason = "; ".join(assessment.clinical_evidence)
                items.append(ReviewFlagItem(
                    category="FLAG",
                    action_text=flag_for_review(name, reason),
                    urgency="URGENT" if assessment.at_least(3) else "MONITOR",
                    missing_data=missing_context(name),
                    rationale=reason,
                ))

        insufficient = [n for n, a in organ_assessments.items() if a.grade is None]
        limitations = []
        if insufficient:
            limitations.append(
                f"{len(insufficient)} of {len(organ_assessments)} systems could not be "
                f"assessed ({', '.join(insufficient)}). The tier rests on the rest, "
                "and an unassessed system is not a normal one."
            )
            items.append(ReviewFlagItem(
                category="INSUFFICIENT_DATA",
                action_text=(
                    "Insufficient data for " + ", ".join(insufficient)
                    + ". Obtain the missing measurements before relying on this tier."
                ),
                urgency="MONITOR",
                missing_data="; ".join(f"{n}: {missing_context(n)}" for n in insufficient),
                rationale="Inputs absent from the six-hour window.",
            ))
        limitations.append(
            "Values are six-hour extremes, so findings shown together may not have "
            "occurred at the same time, and a single artifact looks like a sustained "
            "derangement."
        )

        if not detected and not any(i.category == "FLAG" for i in items):
            items.insert(0, ReviewFlagItem(
                category="FLAG",
                action_text=(
                    "No rule flag fired on the data available. That is not a clinical "
                    "assessment of stability, especially where systems were not assessed."
                ),
                urgency="ROUTINE",
                missing_data="; ".join(missing_context(n) for n in insufficient) or "clinical context",
                rationale="No combination rule and no system grade of 2 or above.",
            ))

        n_flags = sum(1 for i in items if i.category == "FLAG" and i.urgency != "ROUTINE")
        headline = (
            f"{n_flags} finding(s) for clinician review, tier {severity_tier}"
            if n_flags else f"No rule flag on available data, tier {severity_tier}"
        )
        return ReviewPlan(
            headline=headline,
            items=items,
            priority_flags=[i.action_text for i in items if i.urgency in ("IMMEDIATE", "URGENT")],
            data_limitations=limitations,
        )
