"""One fixed synthetic scenario, replayed. It is not the selected patient.

The scheduler receives no feature provider, so it generates the same
deteriorating scenario for everyone. The hand formula that used to sit under
the models is gone and the scenario now uses real cohort column names, so the
curves are the calibrated v2 models re-scoring invented inputs -- and the
deterioration curve stops when the invented vasopressor starts, because a
"new start" has happened. That is still not continuous prediction: both
models ask one question at hour 6 from six-hour aggregates, and this page
feeds them instantaneous values every five minutes. Binding the scenario to
a real record stays optional and documented; the header names the scenario
rather than a bed.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, Dict, Optional
from nicegui import ui, app

from dashboard.components.trajectory_indicator import TrajectoryIndicator
from dashboard.components.trend_chart import TrendChart
from dashboard.components.tier_changes import TierChangesList
from dashboard.components.pattern_evolution import PatternEvolution
from dashboard.components.feature_trends import FeatureTrends
from dashboard.components.prediction_timeline import PredictionTimelineFeed
from dashboard.utils.constants import TIER_COLORS
from dashboard.utils.data_loader import get_data_loader
from dashboard.components.disclaimer import disclaimer_footer, patient_not_found, simulation_banner
from severity_agent.hl7.scheduler import PredictionScheduler
from severity_agent.hl7.history import PredictionHistory, PredictionRecord
from severity_agent.hl7.tier_detector import TierChangeDetector, TierChangeEvent
from severity_agent.hl7.trajectory import TrajectoryAnalyzer, TrajectoryResult
from severity_agent.hl7.live_timeline import LiveTimeline


def live_prediction_page(patient_id: Optional[str] = None):
    """Renders the comprehensive Continuous Live Prediction & Trajectory Page."""
    client = ui.context.client
    loader = get_data_loader()

    # A supplied ID that does not exist is an error, never a random patient.
    pid = patient_id or app.storage.user.get("active_patient_id")
    patient = loader.get_patient(pid) if pid else None
    if pid and not patient:
        patient_not_found(pid)
        return
    pid = str(pid) if pid else "synthetic-scenario"

    # Continuous Engine Instances
    history_engine = PredictionHistory()
    tier_detector = TierChangeDetector(non_downgrading=True)
    live_timeline = LiveTimeline()
    scheduler = PredictionScheduler(
        history=history_engine,
        tier_detector=tier_detector,
        timeline=live_timeline,
        interval_sim_minutes=5.0,
        speed_multiplier=600.0,
    )

    # UI Components
    trajectory_indicator = TrajectoryIndicator()
    trend_chart = TrendChart()
    tier_changes_list = TierChangesList()
    pattern_evolution = PatternEvolution()
    feature_trends = FeatureTrends()
    timeline_feed = PredictionTimelineFeed()

    # State
    page_state = {
        "current_tier": "STABLE",
        "sim_time_str": "00:00",
        "speed": 600.0,
        "is_running": False,
        "is_paused": False,
        "total_predictions": 0,
    }

    # -------------------------------------------------------------------------
    # 1. Top Header: Demographics, Timer, Controls
    # -------------------------------------------------------------------------
    with ui.header().classes("w-full bg-white border-b border-teal-100 px-6 py-2.5 items-center justify-between z-20"):
        # Left: Back + Patient Demographics
        with ui.row().classes("items-center gap-4"):
            ui.button(icon="arrow_back", on_click=lambda: ui.navigate.to(f"/live_monitor?patient_id={pid}" if patient else "/")).props("flat round color=teal-7").tooltip(
                "Return to Live Monitor"
            )
            with ui.row().classes("items-center gap-2.5"):
                ui.icon("radar", size="28px", color="teal-7")
                with ui.column().classes("gap-0"):
                    with ui.row().classes("items-center gap-2"):
                        ui.label("FIXED SYNTHETIC SCENARIO · NOT A PATIENT").classes("text-sm font-bold text-slate-900 font-mono tracking-wider")
                        tier_badge = ui.badge("—", color="teal-1").classes("text-xs font-mono font-bold px-2 text-teal-700")
                        ui.badge("SYNTHETIC · 5-MIN STEPS", color="teal-1").classes("text-[10px] font-mono text-teal-700 border border-teal-100")

                    ui.label(
                        (f"Selected record #{pid} is NOT used by this scenario"
                         if patient else "No record selected; the scenario would ignore it anyway")
                    ).classes("text-xs text-amber-700 font-mono")

        # Center: Continuous Simulation Clock
        with ui.row().classes("items-center gap-2 bg-white px-4 py-1.5 rounded-lg border border-teal-100"):
            ui.html('<div class="pulse-indicator"></div>')
            ui.label("SIM TIME:").classes("text-xs font-bold text-slate-500 font-mono")
            clock_label = ui.label("00:00").classes("text-base font-extrabold text-teal-700 font-mono")
            ui.label("/ 10:00").classes("text-xs text-slate-500 font-mono")
            pred_count_label = ui.badge("0/120 steps", color="teal-1").classes("text-[10px] font-mono text-slate-700 border border-teal-100")

        # Right: Speed & Action Controls
        with ui.row().classes("items-center gap-2"):
            ui.label("SPEED:").classes("text-xs font-bold text-slate-500 font-mono mr-1")

            speed_btns = {}
            for spd in [60.0, 300.0, 600.0, 1200.0]:
                btn = ui.button(
                    f"{int(spd)}x",
                    on_click=lambda s=spd: set_speed(s),
                ).props(f"{'unelevated color=primary' if spd == 600.0 else 'flat color=slate-6'} dense size=sm").classes(
                    "font-bold font-mono px-2"
                )
                speed_btns[spd] = btn

            ui.separator().props("vertical").classes("mx-1 h-6")

            start_btn = ui.button(
                "Start Sim",
                icon="play_arrow",
                on_click=lambda: start_simulation(),
            ).props("unelevated color=emerald dense size=sm").classes("font-bold")

            pause_btn = ui.button(
                "Pause",
                icon="pause",
                on_click=lambda: toggle_pause(),
            ).props("flat color=amber-8 dense size=sm").classes("font-bold")

            reset_btn = ui.button(
                "Reset",
                icon="restart_alt",
                on_click=lambda: reset_simulation(),
            ).props("flat color=rose-7 dense size=sm").classes("font-bold")

            ui.separator().props("vertical").classes("mx-1 h-6")

            ui.button(
                "HL7 Stream",
                icon="sensors",
                on_click=lambda: ui.navigate.to("/hl7_stream"),
            ).props("size=sm flat color=slate-600").classes("font-mono")

    # -------------------------------------------------------------------------
    # 2. Main Body Container
    # -------------------------------------------------------------------------
    with ui.column().classes("w-full max-w-7xl mx-auto px-6 py-5 gap-5"):
        simulation_banner("The same invented deteriorating scenario runs for every record, because the scheduler gets no patient features. The probabilities are the real calibrated v2 models, but the inputs are invented and the models ask one hour-6 question from six-hour aggregates, so re-scoring them every five minutes is a demonstration, not continuous prediction. Deterioration stops applying once the invented vasopressor starts. Nothing is shown until the first synthetic step.")

        # Top Section: 3 Large Metric Cards (Mortality, Deterioration, Severe)
        with ui.row().classes("w-full grid grid-cols-1 md:grid-cols-2 gap-4"):
            # Deterioration Card
            with ui.card().classes("glass-card p-4 justify-between border-l-4 border-l-rose-500 rounded-xl shadow-lg"):
                with ui.row().classes("w-full justify-between items-center"):
                    ui.label("NEW ORGAN SUPPORT IN 24 H · EXPLORATORY (SYNTHETIC INPUTS)").classes("text-xs font-bold text-rose-600 font-mono tracking-wider")
                    det_delta_badge = ui.badge("Δ +0.0%", color="teal-1").classes("text-xs font-mono text-rose-700 border border-rose-200")
                with ui.row().classes("items-baseline gap-2 mt-1"):
                    det_val_label = ui.label("—").classes("text-3xl font-extrabold text-rose-600 font-mono")
                    det_total_label = ui.label("no prediction yet").classes("text-xs text-slate-500 font-mono")
                ui.label("61 events in training; stops applying once support starts").classes("text-[11px] text-slate-500 font-mono")

            # Mortality Risk Card
            with ui.card().classes("glass-card p-4 justify-between border-l-4 border-l-amber-500 rounded-xl shadow-lg"):
                with ui.row().classes("w-full justify-between items-center"):
                    ui.label("IN-HOSPITAL MORTALITY (SYNTHETIC INPUTS)").classes("text-xs font-bold text-amber-700 font-mono tracking-wider")
                    mort_delta_badge = ui.badge("Δ +0.0%", color="teal-1").classes("text-xs font-mono text-amber-700 border border-amber-200")
                with ui.row().classes("items-baseline gap-2 mt-1"):
                    mort_val_label = ui.label("—").classes("text-3xl font-extrabold text-amber-700 font-mono")
                    mort_total_label = ui.label("no prediction yet").classes("text-xs text-slate-500 font-mono")
                ui.label("Calibrated at hour 6; APACHE IV still discriminates better").classes("text-[11px] text-slate-500 font-mono")

        # Trajectory Velocity Indicator
        trajectory_indicator.render()

        # Plotly Trend Chart (10-Hour Window)
        trend_chart.render()

        # Bottom 2-Column Split: Clinical Logs & Physiological Telemetry
        with ui.row().classes("w-full grid grid-cols-1 lg:grid-cols-2 gap-5"):
            # Left Column: Tier Transitions & Syndromes
            with ui.column().classes("w-full gap-5"):
                tier_changes_list.render()
                pattern_evolution.render()

            # Right Column: Feature Trends & Live Event Stream
            with ui.column().classes("w-full gap-5"):
                feature_trends.render()
                timeline_feed.render()
        disclaimer_footer()

    # -------------------------------------------------------------------------
    # Simulation Callback & Update Handlers
    # -------------------------------------------------------------------------
    def handle_prediction_update(record: PredictionRecord):
        """Dispatched on every 5-minute prediction tick."""
        if not getattr(client, "has_socket_connection", True):
            return

        with client:
            page_state["total_predictions"] += 1
            page_state["current_tier"] = record.effective_tier
            page_state["sim_time_str"] = record.sim_time_str

            # Update Header
            clock_label.text = record.sim_time_str
            pred_count_label.text = f"{page_state['total_predictions']}/120 steps"

            tier_color = TIER_COLORS.get(record.effective_tier, "#178A50")
            tier_badge.text = record.effective_tier
            tier_badge.style(f"background-color: {tier_color}33; color: {tier_color}; border: 1px solid {tier_color};")

            # Update Metric Cards
            if record.deterioration_risk is None:
                det_val_label.text = "not applicable"
                det_total_label.text = "organ support has started"
                det_delta_badge.text = "—"
            else:
                det_val_label.text = f"{record.deterioration_risk*100.0:.1f}%"
                det_total_label.text = "next 24 h, from hour 6"
                d = record.delta_deterioration
                det_delta_badge.text = "Δ —" if d is None else f"Δ {d*100.0:+.1f}%"

            mort_pct = record.mortality_risk * 100.0
            mort_val_label.text = f"{mort_pct:.1f}%"
            mort_total_label.text = "hour-6 question, re-scored"
            mort_sign = "+" if record.delta_mortality >= 0 else ""
            mort_delta_badge.text = f"Δ {mort_sign}{record.delta_mortality*100.0:.1f}%"

            # Update Components
            recent_history = history_engine.get_history(pid)
            traj_res = TrajectoryAnalyzer.analyze(recent_history)
            trajectory_indicator.update(traj_res)

            tier_evts = tier_detector.get_tier_changes(pid)
            trend_chart.update(recent_history, tier_evts)
            tier_changes_list.update(tier_evts)

            pattern_evolution.update(record.active_patterns)
            feature_trends.update(record.features_snapshot)
            timeline_feed.update(live_timeline.get_events(pid))

            if page_state["total_predictions"] >= 120:
                page_state["is_running"] = False
                start_btn.props(remove="disable")
                ui.notify("Synthetic scenario finished (120 steps).", color="info")

    scheduler.on_prediction = handle_prediction_update

    def set_speed(speed: float):
        page_state["speed"] = speed
        scheduler.set_speed(speed)
        for s, b in speed_btns.items():
            if s == speed:
                b.props("unelevated color=primary")
            else:
                b.props("flat color=slate-6")

    async def start_simulation():
        if page_state["is_running"]:
            return
        page_state["is_running"] = True
        page_state["is_paused"] = False
        start_btn.props("disable")
        ui.notify(f"Replaying the fixed synthetic scenario at {int(page_state['speed'])}x.", color="info")
        await scheduler.start(patient_id=pid, total_hours=10.0, speed_multiplier=page_state["speed"])

    def toggle_pause():
        if not page_state["is_running"]:
            return
        if page_state["is_paused"]:
            scheduler.resume()
            page_state["is_paused"] = False
            pause_btn.text = "Pause"
            pause_btn.props("color=amber-8")
        else:
            scheduler.pause()
            page_state["is_paused"] = True
            pause_btn.text = "Resume"
            pause_btn.props("color=emerald-7")

    async def reset_simulation():
        await scheduler.stop()
        history_engine.clear_history(pid)
        tier_detector.reset(pid)
        live_timeline.clear(pid)
        page_state["is_running"] = False
        page_state["is_paused"] = False
        page_state["total_predictions"] = 0
        start_btn.props(remove="disable")
        clock_label.text = "00:00"
        pred_count_label.text = "0/120 steps"
        tier_badge.text = "—"
        tier_badge.style("background-color: #178A5033; color: #178A50; border: 1px solid #178A50;")
        det_val_label.text = "—"
        mort_val_label.text = "—"
        ui.notify("Simulation state reset.", color="secondary")
