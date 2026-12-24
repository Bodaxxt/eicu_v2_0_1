"""
ICU Guard v5.0 — Triage Header Component
Displays clinical acuity tier (STABLE, MODERATE, HIGH, CRITICAL), safety override
audit alerts, patient demographics, and navigation action triggers.
"""

from typing import Dict, Any, Callable, Optional
from nicegui import ui
from dashboard.utils.constants import TIER_COLORS, TIER_CRITICAL, TIER_HIGH, TIER_MODERATE, TIER_STABLE
from dashboard.utils.tier_language import tier_explanation


# Tier numbers are gone on purpose: this page numbered CRITICAL as 3 while
# the cohort list called it Tier 1, so one patient carried two numbers.


def render_triage_header(
    patient: Any,
    assessment: Any = None,
    on_sbar: Optional[Callable[[], None]] = None,
    on_chat: Optional[Callable[[], None]] = None,
    on_pdf: Optional[Callable[[], None]] = None,
) -> None:
    """Renders the comprehensive clinical triage header banner."""
    # Defensive handling for swapped arguments or direct severity object
    if not isinstance(patient, dict) and hasattr(patient, "severity"):
        assessment, patient = patient, assessment
    elif isinstance(assessment, dict) and not isinstance(patient, dict):
        assessment, patient = patient, assessment

    patient_dict = patient if isinstance(patient, dict) else {}
    sev = getattr(assessment, "severity", assessment)
    final_tier = getattr(sev, "final_tier", "STABLE")
    tier_color = TIER_COLORS.get(final_tier, "#178A50")
    overall_score = getattr(sev, "overall_score", 0.0)

    cb_sbar = on_sbar or (lambda: None)
    cb_chat = on_chat or (lambda: None)
    cb_pdf = on_pdf or (lambda: None)

    with ui.card().classes(
        "w-full glass-card-elevated p-6 flex flex-col gap-4 border"
    ).style(f"border-color: #cfdde0; border-left: 6px solid {tier_color}; background: #ffffff;"):
        # Top Bar: Patient ID + Actions
        with ui.row().classes("w-full justify-between items-center flex-wrap gap-4"):
            with ui.row().classes("items-center gap-4"):
                pid = patient_dict.get('id', 'N/A')
                ui.button(icon="arrow_back", on_click=lambda: ui.navigate.to(f"/live_monitor?patient_id={pid}")).props(
                    "flat round color=teal-7"
                ).tooltip("Back to the synthetic monitor")

                with ui.column().classes("gap-0"):
                    with ui.row().classes("items-center gap-2"):
                        ui.label(f"Record #{pid}").classes("text-[28px] leading-none font-black tracking-tight text-slate-900")
                        ui.badge(final_tier, color="transparent").style(
                            f"border: 1px solid {tier_color}; color: {tier_color}; background-color: {tier_color}22; font-weight: 800; font-size: 0.85rem; padding: 4px 12px; letter-spacing: 0.05em;"
                        )
                    ui.label(
                        f"Age {patient_dict.get('age', 'N/A')} · Sex code {patient_dict.get('gender', 'N/A')} · APACHE IV {patient_dict.get('apache', 'N/A')} · Hand-weighted index {overall_score:.1f}/10"
                    ).classes("text-[13px] text-slate-500 mt-1")
                    ui.label(tier_explanation(final_tier)).classes(
                        "text-xs font-bold mt-1"
                    ).style(f"color:{tier_color}")

            # Quick Action Buttons
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.button("SBAR-shaped summary", on_click=cb_sbar).props("outline color=secondary").classes(
                    "font-bold text-xs"
                )
                ui.button("Explain this output", on_click=cb_chat).props("outline color=secondary").classes(
                    "font-bold text-xs"
                )
                ui.button("Export PDF", on_click=cb_pdf).props("unelevated color=primary text-color=white").classes(
                    "font-bold text-xs px-4"
                )

        insufficient = getattr(sev, "insufficient_systems", []) or []
        if insufficient:
            ui.label(f"Insufficient data for {len(insufficient)} system(s): {', '.join(insufficient)}. "
                     "The tier rests on the rest.").classes("text-xs text-slate-700")
        # Why the tier moved
        if sev.escalation_occurred:
            with ui.row().classes("w-full items-center gap-3 p-3 rounded-lg bg-rose-50/40 border border-rose-600/50"):
                ui.icon("emergency", size="24px", color="rose-600")
                with ui.column().classes("gap-0 flex-1"):
                    ui.label("RULES RAISED THE TIER ABOVE THE MODEL ALONE").classes(
                        "text-xs font-bold text-rose-700 tracking-wider"
                    )
                    reasons = " | ".join(sev.escalation_reasons) if sev.escalation_reasons else "Rule flags exceeded the model tier."
                    ui.label(f"Model tier {sev.ml_base_tier} → {final_tier}. {reasons}").classes(
                        "text-xs text-rose-700"
                    )
        elif sev.active_red_flags:
            with ui.row().classes("w-full items-center gap-3 p-3 rounded-lg bg-amber-50/40 border border-amber-600/50"):
                ui.icon("warning", size="24px", color="amber-700")
                ui.label(f"Active Physiological Red Flags: {', '.join(sev.active_red_flags)}").classes(
                    "text-xs text-amber-800 font-medium"
                )
        else:
            with ui.row().classes("w-full items-center gap-2 p-2 rounded bg-emerald-50/30 border border-emerald-600/30"):
                ui.icon("check_circle", size="18px", color="emerald-700")
                ui.label("No rule raised the tier above the model. That is agreement between two imperfect layers, not validation.").classes(
                    "text-xs text-emerald-700"
                )
