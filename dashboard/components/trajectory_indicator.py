"""
trajectory_indicator.py — Visual Clinical Acuity Trajectory Component
======================================================================
Renders prominent velocity badges, rate of change (%/hr), time-to-critical
countdowns, and model confidence indicators.
"""

from __future__ import annotations

from typing import Optional
from nicegui import ui
from severity_agent.hl7.trajectory import TrajectoryResult


class TrajectoryIndicator:
    """Component rendering trajectory status with velocity metrics."""

    TRAJECTORY_STYLES = {
        "RAPID_DETERIORATION": {
            "label": "RISING FAST (SYNTHETIC)",
            "icon": "bolt",
            "color": "rose-600",
            "bg": "bg-rose-50/70",
            "border": "border-rose-500",
            "text": "text-rose-600",
        },
        "SLOW_DETERIORATION": {
            "label": "RISING (SYNTHETIC)",
            "icon": "trending_up",
            "color": "amber-500",
            "bg": "bg-amber-50/60",
            "border": "border-amber-500",
            "text": "text-amber-700",
        },
        "IMPROVING": {
            "label": "FALLING (SYNTHETIC)",
            "icon": "trending_down",
            "color": "emerald-500",
            "bg": "bg-emerald-50/60",
            "border": "border-emerald-500",
            "text": "text-emerald-700",
        },
        "STABLE": {
            "label": "LITTLE CHANGE",
            "icon": "verified",
            "color": "cyan-500",
            "bg": "bg-teal-50/40",
            "border": "border-teal-500/50",
            "text": "text-teal-700",
        },
    }

    def __init__(self):
        self.container = None
        self.badge = None
        self.rate_label = None
        self.countdown_label = None
        self.summary_label = None
        self.confidence_label = None

    def render(self, initial_trajectory: Optional[TrajectoryResult] = None) -> None:
        """Constructs the UI card for the trajectory indicator."""
        style = self.TRAJECTORY_STYLES.get("STABLE")

        with ui.card().classes("glass-card p-4 rounded-xl border border-teal-100 shadow-lg w-full") as self.container:
            with ui.row().classes("w-full items-center justify-between"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon("speed", size="22px", color="teal-7")
                    ui.label("DIRECTION OF THE SYNTHETIC SCORES").classes("text-xs font-bold text-slate-500 tracking-wider font-mono")

                self.confidence_label = ui.badge("synthetic", color="teal-1").classes("text-xs font-mono text-slate-700 border border-teal-100")

            with ui.row().classes("w-full items-center justify-between mt-2 flex-wrap gap-3"):
                with ui.row().classes(f"items-center gap-2 px-3 py-1.5 rounded-lg border {style['border']} {style['bg']}") as self.badge_box:
                    self.icon = ui.icon(style["icon"], size="20px", color="teal-7")
                    self.type_label = ui.label(style["label"]).classes(f"text-sm font-extrabold font-mono {style['text']}")

                with ui.row().classes("items-center gap-4"):
                    with ui.column().classes("gap-0 items-end"):
                        ui.label("VELOCITY (Δ/hr)").classes("text-[10px] text-slate-500 font-mono")
                        self.rate_label = ui.label("—").classes("text-sm font-bold text-slate-900 font-mono")

                    with ui.column().classes("gap-0 items-end"):
                        ui.label("STEPS TO SCENARIO THRESHOLD").classes("text-[10px] text-slate-500 font-mono")
                        self.countdown_label = ui.label("—").classes("text-sm font-bold text-emerald-700 font-mono")

            self.summary_label = ui.label("Nothing has run yet. Start the synthetic scenario to see its scripted curve.").classes(
                "text-xs text-slate-500 mt-2 font-mono italic"
            )

        if initial_trajectory:
            self.update(initial_trajectory)

    def update(self, traj: TrajectoryResult) -> None:
        """Updates indicator elements with new velocity calculation."""
        if not self.container:
            return

        style = self.TRAJECTORY_STYLES.get(traj.trajectory_type, self.TRAJECTORY_STYLES["STABLE"])

        # Update badge
        self.badge_box.classes(remove="border-rose-500 bg-rose-50/70 border-amber-500 bg-amber-50/60 border-emerald-500 bg-emerald-50/60 border-teal-500/50 bg-teal-50/40")
        self.badge_box.classes(add=f"{style['border']} {style['bg']}")

        self.icon.name = style["icon"]
        self.type_label.text = style["label"]
        self.type_label.classes(remove="text-rose-600 text-amber-700 text-emerald-700 text-teal-700")
        self.type_label.classes(add=style["text"])

        # Rates
        pct_rate = traj.rate_of_change_per_hour * 100.0
        sign = "+" if pct_rate > 0 else ""
        self.rate_label.text = f"{sign}{pct_rate:.1f}%/hr"
        if pct_rate > 8.0:
            self.rate_label.classes(remove="text-slate-900 text-emerald-700 text-amber-700", add="text-rose-600")
        elif pct_rate > 2.0:
            self.rate_label.classes(remove="text-slate-900 text-emerald-700 text-rose-600", add="text-amber-700")
        elif pct_rate < -2.0:
            self.rate_label.classes(remove="text-slate-900 text-rose-600 text-amber-700", add="text-emerald-700")
        else:
            self.rate_label.classes(remove="text-rose-600 text-amber-700 text-emerald-700", add="text-slate-900")

        # Countdown
        if traj.time_to_critical_minutes is not None:
            mins = int(round(traj.time_to_critical_minutes))
            if mins <= 60:
                self.countdown_label.text = f"~{mins} mins ⚠️"
                self.countdown_label.classes(remove="text-emerald-700 text-amber-700", add="text-rose-600")
            else:
                hours = mins // 60
                rem_mins = mins % 60
                self.countdown_label.text = f"~{hours}h {rem_mins}m"
                self.countdown_label.classes(remove="text-emerald-700 text-rose-600", add="text-amber-700")
        else:
            self.countdown_label.text = "not reached in scenario"
            self.countdown_label.classes(remove="text-rose-600 text-amber-700", add="text-emerald-700")

        # Confidence
        self.confidence_label.text = f"line fit {int(traj.confidence * 100)}%"
        self.summary_label.text = traj.summary
