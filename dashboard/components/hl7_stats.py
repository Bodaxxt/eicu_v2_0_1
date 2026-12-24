"""Counts from the in-code sample messages. Nothing is connected.

Throughput, pipeline latency and "5/5 devices online" used to be constants
typed into this file. The cards now show only what the page actually did:
how many sample messages it holds, how many abnormal flags the parser found,
and how long local parsing took, measured rather than asserted.
"""

from __future__ import annotations

from typing import Any, Dict
from nicegui import ui


class HL7StatsBar:
    """
    Renders top KPI banner cards for the HL7 streaming dashboard.
    """

    def __init__(self):
        self.total_msgs_label = None
        self.throughput_label = None
        self.active_dev_label = None
        self.alerts_label = None
        self.latency_label = None
        self.uptime_label = None

    def render(self):
        """Construct the 5-card metric banner."""
        with ui.grid(columns="repeat(auto-fit, minmax(180px, 1fr))").classes("w-full gap-3"):
            # 1. Total Messages
            with ui.card().classes("bg-white border border-teal-100 p-3.5 rounded-xl"):
                with ui.row().classes("items-center justify-between w-full"):
                    ui.label("SAMPLE MESSAGES").classes("text-[11px] font-bold text-slate-500 font-mono tracking-wider")
                    ui.icon("inventory_2", size="18px", color="teal-7")
                self.total_msgs_label = ui.label("0").classes("text-2xl font-extrabold text-slate-900 font-mono mt-1")
                ui.label("HL7 v2.5 ORU^R01").classes("text-[10px] text-slate-500 font-mono")

            # 2. Ingestion Throughput
            with ui.card().classes("bg-white border border-teal-100 p-3.5 rounded-xl"):
                with ui.row().classes("items-center justify-between w-full"):
                    ui.label("CONNECTION").classes("text-[11px] font-bold text-slate-500 font-mono tracking-wider")
                    ui.icon("speed", size="18px", color="emerald-7")
                self.throughput_label = ui.label("None").classes("text-2xl font-extrabold text-emerald-700 font-mono mt-1")
                ui.label("No socket is opened by this page").classes("text-[10px] text-slate-500 font-mono")

            # 3. Active Devices
            with ui.card().classes("bg-white border border-teal-100 p-3.5 rounded-xl"):
                with ui.row().classes("items-center justify-between w-full"):
                    ui.label("DEVICE TYPES IN SAMPLES").classes("text-[11px] font-bold text-slate-500 font-mono tracking-wider")
                    ui.icon("sensors", size="18px", color="teal-7")
                self.active_dev_label = ui.label("5 types").classes("text-2xl font-extrabold text-teal-700 font-mono mt-1")
                ui.label("Not connected to any device").classes("text-[10px] text-slate-500 font-mono")

            # 4. Critical Abnormal Flags (HH / LL)
            with ui.card().classes("bg-white border border-teal-100 p-3.5 rounded-xl"):
                with ui.row().classes("items-center justify-between w-full"):
                    ui.label("CRITICAL VALUES").classes("text-[11px] font-bold text-slate-500 font-mono tracking-wider")
                    ui.icon("warning", size="18px", color="red-7")
                self.alerts_label = ui.label("0").classes("text-2xl font-extrabold text-red-600 font-mono mt-1")
                ui.label("HH / LL flags in samples").classes("text-[10px] text-slate-500 font-mono")

            # 5. Pipeline Latency
            with ui.card().classes("bg-white border border-teal-100 p-3.5 rounded-xl"):
                with ui.row().classes("items-center justify-between w-full"):
                    ui.label("LOCAL PARSE TIME").classes("text-[11px] font-bold text-slate-500 font-mono tracking-wider")
                    ui.icon("bolt", size="18px", color="amber-8")
                self.latency_label = ui.label("—").classes("text-2xl font-extrabold text-amber-700 font-mono mt-1")
                ui.label("Measured in this process").classes("text-[10px] text-slate-500 font-mono")

    def update(self, total: int, alerts: int, parse_ms=None, **_ignored):
        """Show measured local counts only."""
        if self.total_msgs_label:
            self.total_msgs_label.set_text(f"{total:,}")
        if self.alerts_label:
            self.alerts_label.set_text(str(alerts))
        if self.latency_label:
            self.latency_label.set_text("—" if parse_ms is None else f"{parse_ms:.1f} ms")
