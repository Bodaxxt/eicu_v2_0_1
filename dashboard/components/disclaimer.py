"""Intended use and simulation labelling, on every page.

A screenshot of any single page used to be indistinguishable from a live
clinical monitor. These banners are therefore rendered by the pages
themselves rather than left to documentation: simulated pages carry a fixed
SIMULATION badge in the header area, and every page ends with the intended
use. Wording comes from severity_agent.clinical_language so the dashboard,
the reports and the README cannot drift apart.
"""

from nicegui import ui

from severity_agent.clinical_language import DISCLAIMER, INTENDED_USE, SIMULATION_BADGE


def simulation_banner(detail: str = "") -> None:
    """Fixed, high-contrast badge for pages whose data is synthetic."""
    with ui.row().classes(
        "w-full items-center gap-3 px-4 py-3 border border-amber-500 border-l-8 "
        "bg-amber-50"
    ).style("position: sticky; top: 76px; z-index: 30;"):
        ui.label("SIM").classes("text-[10px] font-black tracking-[0.16em] text-amber-800 border border-amber-600 px-1.5 py-1")
        ui.label(SIMULATION_BADGE).classes(
            "text-sm font-black tracking-widest text-amber-800")
        ui.label(detail or "Values on this page are generated in code. No device, "
                 "feed or patient is connected.").classes("text-xs text-amber-800/90")


def disclaimer_footer(extra: str = "") -> None:
    with ui.column().classes("w-full gap-1 px-4 py-3 mt-4 border "
                             "border-teal-100 bg-white/70"):
        ui.label(DISCLAIMER).classes("text-xs font-bold text-slate-900")
        ui.label(INTENDED_USE).classes("text-[11px] text-slate-500 leading-snug")
        if extra:
            ui.label(extra).classes("text-[11px] text-slate-500 leading-snug")


def patient_not_found(patient_id) -> None:
    """Clear message instead of quietly substituting a random patient."""
    with ui.column().classes("w-full max-w-2xl mx-auto mt-16 gap-3 items-start "
                             "p-6 rounded-xl border border-rose-500/60 bg-white"):
        ui.icon("person_search", size="36px", color="rose-7")
        ui.label("Patient not found").classes("text-xl font-black text-slate-900")
        ui.label(
            f"No record with ID {patient_id!r} exists in the eICU-CRD Demo cohort "
            "loaded here. Earlier versions silently showed a random patient "
            "instead, which is how a screen ends up describing someone else."
            if patient_id else
            "No patient was specified. Choose a record from the cohort list "
            "rather than letting the page pick one for you."
        ).classes("text-sm text-slate-700 leading-snug")
        ui.button("Back to cohort list", icon="arrow_back",
                  on_click=lambda: ui.navigate.to("/")).props("unelevated color=primary")
    disclaimer_footer()
