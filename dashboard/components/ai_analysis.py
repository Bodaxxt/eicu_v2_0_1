"""
ICU Guard v5.0 — Synthetic-monitor analysis panel
Renders deterministic acuity triage tier, trajectory progression,
rule grades and fired flags for the generated values.
"""

from typing import Dict, Any, List
from nicegui import ui
from dashboard.streaming.live_analyzer import LiveAnalysisResult, TrendItem
from dashboard.utils.constants import TIER_COLORS


class AIAnalysisPanel:
    """Renders rule output for the synthetic values."""

    def __init__(self):
        self._build_panel()

    def _build_panel(self) -> None:
        """Constructs the glassmorphic AI analysis interface."""
        with ui.card().classes(
            "w-full glass-card p-5 flex flex-col gap-4 border border-teal-500/30 bg-gradient-to-b from-white to-teal-50"
        ):
            # Header
            with ui.row().classes("w-full justify-between items-center border-b border-teal-100/60 pb-3"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon("psychology", size="24px", color="teal-7")
                    ui.label("RULE FLAGS ON SYNTHETIC DATA (NO MODEL RUNS HERE)").classes("text-xs font-bold text-slate-900 tracking-wider")
                self.tier_badge = ui.badge("—", color="transparent").style(
                    "border: 1px solid #178A50; color: #178A50; background-color: rgba(23,138,80,0.12); font-weight: bold; font-size: 0.8rem; padding: 4px 10px;"
                )

            # Acuity & Trajectory Row
            with ui.row().classes("w-full grid grid-cols-2 gap-3"):
                with ui.card().classes("bg-white/80 p-3 rounded-lg border border-teal-100"):
                    ui.label("DIRECTION OF THE SYNTHETIC SERIES").classes("text-[10px] text-slate-500 font-bold tracking-wider")
                    self.trajectory_label = ui.label("—").classes("text-sm font-extrabold text-emerald-700 mt-1")

                with ui.card().classes("bg-white/80 p-3 rounded-lg border border-teal-100"):
                    ui.label("HAND-WEIGHTED TIER INDEX").classes("text-[10px] text-slate-500 font-bold tracking-wider")
                    self.severity_score_label = ui.label("—").classes("text-sm font-extrabold text-slate-900 mt-1")

            # Fired flags
            with ui.column().classes("w-full gap-1.5"):
                ui.label("FLAG COMBINATIONS THAT FIRED:").classes("text-[10px] text-slate-500 font-bold tracking-wider")
                self.patterns_container = ui.row().classes("w-full gap-2 flex-wrap min-h-[32px] items-center")
                with self.patterns_container:
                    ui.label("No combination rule has fired yet.").classes("text-xs text-slate-500 italic")

            # Top Physiological Trends (Velocities)
            with ui.column().classes("w-full gap-1.5"):
                ui.label("CHANGE ACROSS SYNTHETIC FRAMES:").classes("text-[10px] text-slate-500 font-bold tracking-wider")
                self.trends_container = ui.row().classes("w-full grid grid-cols-3 gap-2")
                with self.trends_container:
                    for _ in range(3):
                        with ui.card().classes("bg-white/60 p-2 rounded border border-teal-100"):
                            ui.label("—").classes("text-[10px] text-slate-500")
                            ui.label("Stable").classes("text-xs font-bold text-slate-700")

            # Recommended Action Protocol
            with ui.card().classes("w-full bg-white/90 p-3 rounded-lg border border-teal-100/80 mt-1"):
                ui.label("REVIEW FLAG (NO TREATMENT IS RECOMMENDED):").classes("text-[10px] font-bold text-amber-700 tracking-wider")
                self.action_label = ui.label(
                    "Waiting for the first synthetic frame."
                ).classes("text-xs text-slate-700 mt-1 leading-relaxed")

    def update(self, result: LiveAnalysisResult) -> None:
        """Updates all reasoning cards with the latest generated step."""
        # 1. Tier Badge
        tier = result.current_tier
        color = result.tier_color
        self.tier_badge.text = f"{tier}"
        self.tier_badge.style(
            f"border: 1px solid {color}; color: {color}; background-color: {color}22; font-weight: bold; font-size: 0.8rem; padding: 4px 10px;"
        )

        # 2. Trajectory
        traj = result.trajectory
        traj_color = "#E63946" if "WORSENING" in traj else "#178A50" if "IMPROVING" in traj else "#94a3b8"
        traj_display = traj.replace("_", " ")
        self.trajectory_label.text = traj_display
        self.trajectory_label.style(f"color: {traj_color};")

        # 3. Severity Score
        self.severity_score_label.text = f"{result.overall_score:.1f} / 10.0"

        # 4. Patterns Container
        self.patterns_container.clear()
        with self.patterns_container:
            if result.detected_patterns:
                for p in result.detected_patterns:
                    conf_color = TIER_COLORS.get("CRITICAL" if p.confidence == "HIGH" else "HIGH", "#E67E22")
                    ui.badge(f"{p.pattern_name} (rule strength {p.confidence.lower()})").style(
                        f"border: 1px solid {conf_color}; color: {conf_color}; background-color: {conf_color}22; font-weight: bold; font-size: 0.72rem; padding: 3px 8px;"
                    )
            else:
                ui.label("No combination rule fired on this synthetic frame.").classes("text-xs text-emerald-700")

        # 5. Trends Container
        self.trends_container.clear()
        with self.trends_container:
            for item in result.top_trends:
                with ui.card().classes("bg-white/80 p-2 rounded border border-teal-100 justify-between"):
                    ui.label(item.metric).classes("text-[10px] text-slate-500 truncate")
                    with ui.row().classes("items-center gap-1 mt-0.5"):
                        ui.label(item.arrow).classes("text-xs")
                        ui.label(item.delta_text).classes(
                            "text-xs font-bold " + ("text-rose-600" if item.is_worsening else "text-slate-900")
                        )

        # 6. Action Directive
        self.action_label.text = result.recommended_action
