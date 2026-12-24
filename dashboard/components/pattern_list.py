"""
ICU Guard v5.0 — Pattern List Component
Renders the 16 critical syndrome evaluators with match confidence,
clinical criteria, differential diagnosis, and expandable details.
"""

from typing import List, Any
from nicegui import ui
from dashboard.utils.constants import TIER_COLORS, TIER_CRITICAL, TIER_HIGH


def render_pattern_list(patterns: Any) -> None:
    """Renders the 16 complex clinical syndrome matchers in expandable cards."""
    if hasattr(patterns, "patterns"):
        patterns = patterns.patterns
    patterns = patterns or []
    detected_patterns = [p for p in patterns if getattr(p, "detected", False)]
    negative_patterns = [p for p in patterns if not getattr(p, "detected", False)]

    with ui.card().classes("w-full glass-card p-4 flex flex-col gap-3"):
        with ui.row().classes("w-full justify-between items-center border-b border-teal-100/60 pb-2"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("hub", size="20px", color="teal-7")
                ui.label("16 FLAG COMBINATIONS (NOT DIAGNOSES)").classes("text-xs font-bold text-slate-900 tracking-wider")

            ui.badge(
                f"{len(detected_patterns)} fired",
                color="red-1" if detected_patterns else "green-1",
            ).classes("text-xs font-mono font-bold " + ("text-rose-700" if detected_patterns else "text-emerald-700"))

        # 1. Detected Patterns First (Urgent)
        if detected_patterns:
            ui.label("FINDINGS THAT OCCURRED TOGETHER:").classes("text-[10px] font-bold text-rose-600 tracking-wider")
            for p in detected_patterns:
                conf = p.confidence
                color = TIER_COLORS[TIER_CRITICAL] if conf == "HIGH" else TIER_COLORS[TIER_HIGH]

                recommendation = getattr(p, "clinical_recommendation", "") or getattr(p, "clinical_rationale", "")
                criteria = getattr(p, "diagnostic_criteria_met", None)
                if criteria is None:
                    criteria = getattr(p, "criteria_met", [])
                contributing = getattr(p, "contributing_organs", [])

                with ui.expansion(f"{p.pattern_name} — rule strength {conf.lower()}").classes(
                    "w-full bg-white/90 rounded-lg border border-teal-100 text-xs text-slate-900"
                ).style(f"border-left: 4px solid {color};"):
                    with ui.column().classes("p-3 gap-2 bg-white/60 rounded"):
                        if recommendation:
                            ui.label(recommendation).classes("text-xs text-slate-700")
                        
                        if criteria:
                            ui.label("Recorded values behind the flag:").classes("text-[10px] font-bold text-slate-500")
                            for c in criteria:
                                ui.label(f"• {c}").classes("text-[11px] text-slate-700 font-mono")

                        if contributing:
                            ui.label(f"Contributing Organ Systems: {', '.join(contributing)}").classes(
                                "text-[11px] text-teal-700 font-mono"
                            )

        # 2. Negative / Cleared Patterns
        ui.label("DID NOT FIRE ON AVAILABLE DATA (NOT EVIDENCE OF ABSENCE):").classes("text-[10px] font-bold text-slate-500 tracking-wider mt-2")
        with ui.row().classes("w-full grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2"):
            for p in negative_patterns:
                with ui.card().classes(
                    "bg-white/50 p-2.5 rounded-lg border border-teal-100/80 flex flex-row items-center justify-between"
                ):
                    ui.label(p.pattern_name).classes("text-[11px] text-slate-500 truncate max-w-[170px]")
                    ui.icon("remove_circle_outline", size="16px", color="slate-500").tooltip("Rule did not fire; inputs may simply be missing")
