"""Plain-language tier meanings that avoid false reassurance or diagnosis."""

TIER_EXPLANATIONS = {
    "CRITICAL": "Verify the extreme recorded value and review now — not a diagnosis.",
    "HIGH": "Elevated review priority on available data — not a diagnosis.",
    "MODERATE": "Some review flags on available data — not a clinical classification.",
    "STABLE": "No flag on available data — not clinical stability.",
    "NOT ASSESSED": "Insufficient data to assign a tier — not reassurance.",
}


def tier_explanation(tier: str) -> str:
    return TIER_EXPLANATIONS.get(str(tier).upper(), TIER_EXPLANATIONS["NOT ASSESSED"])
