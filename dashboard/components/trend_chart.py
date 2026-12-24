"""
trend_chart.py — Interactive Longitudinal Clinical Risk Trend Chart (Plotly)
=============================================================================
Renders continuous multi-hour risk probability trends (Mortality, Deterioration,
deterioration only while it applies) with tier transition annotations.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional
from nicegui import ui
import plotly.graph_objects as go
from severity_agent.hl7.history import PredictionRecord
from severity_agent.hl7.tier_detector import TierChangeEvent


class TrendChart:
    """Component rendering Plotly multi-hour continuous risk curves."""

    def __init__(self):
        self.plot_element = None

    def render(self, history: Optional[List[PredictionRecord]] = None, tier_changes: Optional[List[TierChangeEvent]] = None) -> None:
        """Constructs the Plotly trend chart within a glass card container."""
        fig = self._build_figure(history or [], tier_changes or [])
        with ui.card().classes("glass-card p-4 rounded-xl border border-teal-100 shadow-xl w-full"):
            with ui.row().classes("w-full items-center justify-between mb-2"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon("show_chart", size="22px", color="teal-7")
                    ui.label("SYNTHETIC INPUTS · REAL CALIBRATED MODELS (HOUR-6 QUESTION, RE-SCORED)").classes(
                        "text-xs font-bold text-slate-700 font-mono tracking-wider"
                    )

                with ui.row().classes("items-center gap-4 text-xs font-mono"):
                    with ui.row().classes("items-center gap-1.5"):
                        ui.html('<div class="w-3 h-3 rounded-full bg-rose-500"></div>')
                        ui.label("Deterioration").classes("text-slate-700 text-[11px]")
                    with ui.row().classes("items-center gap-1.5"):
                        ui.html('<div class="w-3 h-3 rounded-full bg-amber-400"></div>')
                        ui.label("Mortality").classes("text-slate-700 text-[11px]")

            self.plot_element = ui.plotly(fig).classes("w-full h-80")

    def update(self, history: List[PredictionRecord], tier_changes: Optional[List[TierChangeEvent]] = None) -> None:
        """Updates the Plotly figure with new longitudinal points."""
        if not self.plot_element:
            return
        fig = self._build_figure(history, tier_changes or [])
        self.plot_element.update_figure(fig)

    def _build_figure(self, history: List[PredictionRecord], tier_changes: List[TierChangeEvent]) -> go.Figure:
        """Builds white presentation-theme Plotly figure."""
        fig = go.Figure()

        # Nothing before the first step, and None where deterioration stops
        # applying -- Plotly breaks the line there, which is the truth.
        x_vals = [r.sim_time_str for r in history]
        y_det = [None if r.deterioration_risk is None else r.deterioration_risk * 100.0
                 for r in history]
        y_mort = [r.mortality_risk * 100.0 for r in history]

        # No coloured acuity bands: the old 20/40/70% bands belonged to
        # inflated scores, and the two models have different rungs anyway
        # (tier_thresholds.json). The tier badge carries that decision.

        # Deterioration Curve
        fig.add_trace(go.Scatter(
            x=x_vals,
            y=y_det,
            mode="lines+markers" if len(x_vals) < 30 else "lines",
            name="New organ support in 24 h (exploratory)",
            line=dict(color="#f43f5e", width=3, shape="spline"),
            marker=dict(size=4, color="#f43f5e"),
            hovertemplate="Time: %{x}<br>Deterioration: %{y:.1f}%<extra></extra>",
        ))

        # Mortality Curve
        fig.add_trace(go.Scatter(
            x=x_vals,
            y=y_mort,
            mode="lines+markers" if len(x_vals) < 30 else "lines",
            name="In-hospital mortality",
            line=dict(color="#fbbf24", width=2.5, shape="spline"),
            marker=dict(size=3, color="#fbbf24"),
            hovertemplate="Time: %{x}<br>Mortality: %{y:.1f}%<extra></extra>",
        ))

        # Tier transitions as plain traces: add_vline on a categorical axis
        # raised int+str inside Plotly, and the scheduler swallowed it, so
        # the chart silently never updated at all.
        for evt in tier_changes:
            if evt.sim_time_str in x_vals:
                fig.add_trace(go.Scatter(
                    x=[evt.sim_time_str]*2, y=[0,60], mode="lines",
                    name=f"-> {evt.new_tier} {evt.sim_time_str}",
                    line=dict(color="#ec4899", width=1.5, dash="dash"),
                    hovertemplate=f"{evt.sim_time_str}: {evt.previous_tier} to {evt.new_tier}<extra></extra>"))

        # Dark theme layout
        fig.update_layout(
            margin=dict(l=35, r=25, t=15, b=35),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(230, 244, 245, 0.55)",
            showlegend=False,
            hovermode="x unified",
            xaxis=dict(
                title=dict(text="Simulation Timeline (HH:MM)", font=dict(size=11, color="#5a6b73", family="monospace")),
                gridcolor="rgba(11, 37, 48, 0.10)",
                tickfont=dict(size=10, color="#5a6b73", family="monospace"),
                showgrid=True,
                zeroline=False,
            ),
            yaxis=dict(
                title=dict(text="Calibrated probability (%)", font=dict(size=11, color="#5a6b73", family="monospace")),
                range=[0, 60],  # calibrated probabilities; 0-100 would flatten everything that matters
                gridcolor="rgba(11, 37, 48, 0.10)",
                tickfont=dict(size=10, color="#5a6b73", family="monospace"),
                showgrid=True,
                zeroline=False,
            ),
        )

        return fig
