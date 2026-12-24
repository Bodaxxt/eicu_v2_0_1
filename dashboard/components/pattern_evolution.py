"""
pattern_evolution.py — Real-Time Syndrome & Clinical Pattern Evolution Component
================================================================================
Displays active detected clinical patterns/syndromes from the 16 ICU Guard
detectors, showing confidence scores, urgency classifications, and recommendations.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from nicegui import ui


class PatternEvolution:
    """Flags fired by the synthetic scenario."""

    def __init__(self):
        self.container = None
        self.count_badge = None
        self.list_container = None

    def render(self, patterns: Optional[List[Dict[str, Any]]] = None) -> None:
        """Constructs the pattern evolution card container."""
        with ui.card().classes("glass-card p-4 rounded-xl border border-teal-100 shadow-lg w-full flex flex-col h-full"):
            with ui.row().classes("w-full items-center justify-between pb-2 border-b border-teal-100"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon("biotech", size="20px", color="teal-7")
                    ui.label("FLAGS IN THE SYNTHETIC SCENARIO").classes("text-xs font-bold text-slate-700 font-mono tracking-wider")

                self.count_badge = ui.badge("0 Patterns", color="teal-1").classes("text-xs font-mono text-slate-700 border border-teal-100")

            self.list_container = ui.column().classes("w-full gap-2.5 mt-3 overflow-y-auto max-h-64 pr-1")
            self._render_items(patterns or [])

    def update(self, patterns: List[Dict[str, Any]]) -> None:
        """Updates the list of detected clinical patterns."""
        if not self.list_container:
            return
        active = [p for p in patterns if p.get("detected", True)]
        self.count_badge.text = f"{len(active)} fired"
        if len(active) > 0:
            self.count_badge.classes(remove="text-slate-700 border-teal-100", add="text-teal-700 border-teal-500 bg-teal-50/80")
        self.list_container.clear()
        with self.list_container:
            self._render_items(active)

    def _render_items(self, patterns: List[Dict[str, Any]]) -> None:
        if not patterns:
            with ui.column().classes("w-full py-6 items-center justify-center text-slate-500 gap-2"):
                ui.icon("health_and_safety", size="28px", color="teal-6")
                ui.label("No flag has fired in the scenario yet").classes("text-xs font-mono text-slate-500")
            return

        for p in patterns:
            p_name = p.get("name", "Flag")
            conf = str(p.get("confidence", "rule fired"))
            urgency = p.get("urgency", "HIGH")
            rec = p.get("recommendation", "Flag for clinician review.")

            is_crit = "CRIT" in str(urgency).upper()
            border_cls = "border-rose-500 bg-rose-50/40" if is_crit else "border-teal-500/60 bg-teal-50/30"
            badge_color = "red-7" if is_crit else "teal-7"

            with ui.card().classes(f"w-full p-2.5 rounded-lg border {border_cls} shadow-sm"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label(p_name).classes("text-xs font-bold text-slate-900 font-mono")
                    with ui.row().classes("items-center gap-1.5"):
                        ui.badge(conf, color="teal-1").classes("text-[10px] font-mono text-teal-700 border border-teal-100")
                        ui.badge(urgency, color=badge_color).classes("text-[10px] font-mono text-white font-bold")

                ui.label(rec).classes("text-[11px] text-slate-700 font-mono mt-1 italic")
