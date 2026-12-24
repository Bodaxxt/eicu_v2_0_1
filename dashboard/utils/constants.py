"""
ICU Guard v5.0 — Dashboard Constants & Design Palette.
Stage 1: Clinical Triage Tier Definitions and Styling Codes.
"""

from typing import Dict, Any

# Primary Clinical Severity Tiers
TIER_CRITICAL = "CRITICAL"
TIER_HIGH = "HIGH"
TIER_MODERATE = "MODERATE"
TIER_STABLE = "STABLE"

ALL_TIERS = [TIER_CRITICAL, TIER_HIGH, TIER_MODERATE, TIER_STABLE]

# Presentation palette, adjusted for contrast on white
TIER_COLORS: Dict[str, str] = {
    TIER_CRITICAL: "#E63946",   # Presentation red
    TIER_HIGH: "#E67E22",       # Urgent orange
    TIER_MODERATE: "#C98A00",   # Guarded amber
    TIER_STABLE: "#178A50",     # Low-risk green
}

# White presentation theme (matches ICU-Guard-Final.pptx)
THEME_BG = "#f4f8f8"            # White-dominant page wash
THEME_CARD_BG = "#ffffff"       # Card surface
THEME_SURFACE = "#e6f4f5"       # Pale teal surface
THEME_TEXT_PRIMARY = "#0b2530"  # Presentation ink
THEME_TEXT_MUTED = "#5a6b73"    # Presentation grey
THEME_BORDER = "#d5e3e6"
THEME_ACCENT_BLUE = "#008c95"   # Presentation teal (legacy name)
THEME_ACCENT_CYAN = "#008c95"   # Presentation teal (legacy name)
THEME_ACCENT_RED = "#e63946"

# Table Column Definitions for NiceGUI QTable
PATIENT_TABLE_COLUMNS = [
    {
        "name": "id",
        "label": "PATIENT ID",
        "field": "id",
        "required": True,
        "align": "left",
        "sortable": True,
    },
    {
        "name": "age",
        "label": "AGE",
        "field": "age",
        "align": "center",
        "sortable": True,
    },
    {
        "name": "gender",
        "label": "SEX CODE",
        "field": "gender",
        "align": "center",
        "sortable": True,
    },
    {
        "name": "apache",
        "label": "APACHE IV",
        "field": "apache",
        "align": "center",
        "sortable": True,
    },
    {
        "name": "tier",
        "label": "SEVERITY TIER",
        "field": "tier",
        "align": "center",
        "sortable": True,
    },
    {
        "name": "p_deterioration",
        "label": "NEW SUPPORT 24H*",
        "field": "p_deterioration_sort",  # numeric; the cell shows the formatted text
        "align": "center",
        "sortable": True,
    },
    {
        "name": "actions",
        "label": "OPEN",
        "field": "actions",
        "align": "center",
        "sortable": False,
    },
]
