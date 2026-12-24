"""Alerts for the simulated monitor, with the controls that make them usable.

Every alert carries a stable key that does not contain the tick number, which
is what makes deduplication possible at all: the old keys changed every
second, so a patient sitting at MAP 58 produced a red toast and a chime every
tick, and twenty times a second at 50x speed. A key now stays quiet for a
cooldown period, sound can be muted, and an alert can be acknowledged, after
which it stays silent until its condition clears and fires again. Suppressed
repeats are counted rather than hidden, because alert burden is the thing a
reviewer should be able to see.
"""

import time
from typing import Dict, List, Optional, Set
from nicegui import ui
from dashboard.streaming.live_analyzer import LiveAlert

COOLDOWN_SECONDS = 30.0


class AlertSystem:
    """Deduplicated, acknowledgeable alerts for synthetic data."""

    def __init__(self, enable_sound: bool = False, cooldown: float = COOLDOWN_SECONDS):
        # Sound starts off. Forcing audio on a page of synthetic data was
        # never a defensible default.
        self.enable_sound = enable_sound
        self.cooldown = cooldown
        self.alert_history: List[LiveAlert] = []
        self._last_shown: Dict[str, float] = {}
        self._acknowledged: Set[str] = set()
        self._active: Dict[str, LiveAlert] = {}
        self.suppressed = 0
        self._list_container = None
        self._summary_label = None

    # -- state ---------------------------------------------------------
    def should_show(self, alert: LiveAlert, now: Optional[float] = None) -> bool:
        now = time.monotonic() if now is None else now
        if alert.id in self._acknowledged:
            return False
        last = self._last_shown.get(alert.id)
        return last is None or (now - last) >= self.cooldown

    def acknowledge(self, key: str) -> None:
        self._acknowledged.add(key)
        self._active.pop(key, None)
        self._refresh()

    def clear_condition(self, key: str) -> None:
        """A condition that stopped firing may alert again if it returns."""
        self._acknowledged.discard(key)
        self._last_shown.pop(key, None)
        self._active.pop(key, None)

    def sync_active(self, current_keys: Set[str]) -> None:
        for key in list(self._active) + list(self._acknowledged):
            if key not in current_keys:
                self.clear_condition(key)

    def set_sound(self, enabled: bool) -> None:
        self.enable_sound = enabled

    # -- display -------------------------------------------------------
    def render_controls(self) -> None:
        with ui.card().classes("w-full glass-card p-3 flex flex-col gap-2 border border-teal-100/60"):
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
                ui.label("SIMULATED ALERTS").classes("text-xs font-bold text-slate-900 tracking-wider")
                self._summary_label = ui.label("0 shown · 0 repeats suppressed").classes(
                    "text-[11px] text-slate-500 font-mono")
                ui.switch("Sound", value=self.enable_sound,
                          on_change=lambda e: self.set_sound(bool(e.value))).props("dense color=amber-8")
                ui.button("Acknowledge all", icon="done_all",
                          on_click=lambda: [self.acknowledge(k) for k in list(self._active)]
                          ).props("flat dense size=sm color=teal-7")
            ui.label(f"One alert per condition per {int(self.cooldown)}s. Acknowledged alerts "
                     "stay silent until the condition clears.").classes("text-[11px] text-slate-500")
            self._list_container = ui.column().classes("w-full gap-1.5")

    def _refresh(self) -> None:
        if self._summary_label is not None:
            self._summary_label.text = (f"{len(self.alert_history)} shown · "
                                        f"{self.suppressed} repeats suppressed · "
                                        f"{len(self._acknowledged)} acknowledged")
        if self._list_container is None:
            return
        self._list_container.clear()
        with self._list_container:
            if not self._active:
                ui.label("No unacknowledged simulated alert.").classes("text-xs text-slate-500 italic")
            for key, alert in list(self._active.items()):
                with ui.row().classes("w-full items-center justify-between gap-2 px-2 py-1.5 "
                                      "rounded bg-white/70 border border-teal-100"):
                    ui.label(f"[{alert.severity}] {alert.title} — {alert.message}").classes(
                        "text-xs text-slate-900")
                    ui.button("Acknowledge", icon="check",
                              on_click=lambda k=key: self.acknowledge(k)
                              ).props("flat dense size=sm color=teal-7")

    def trigger_alert(self, alert: LiveAlert) -> bool:
        """Show an alert unless its condition is cooling down or acknowledged."""
        self._active[alert.id] = alert
        if not self.should_show(alert):
            self.suppressed += 1
            self._refresh()
            return False
        self._last_shown[alert.id] = time.monotonic()
        self.alert_history.append(alert)
        if self.enable_sound:
            self._play_chime(alert.severity)
        try:
            ui.notify(
                message=f"SIMULATION [{alert.title}] {alert.message}",
                type="negative" if alert.severity == "CRITICAL" else
                     "warning" if alert.severity == "WARNING" else "info",
                position="top-right", duration=5000, close_button=True, icon=alert.icon,
            )
        except Exception:
            pass
        self._refresh()
        return True

    def _play_chime(self, severity: str) -> None:
        freq = 880 if severity == "CRITICAL" else 659
        duration = 0.22 if severity == "CRITICAL" else 0.15
        gain = 0.08 if severity == "CRITICAL" else 0.04
        try:
            ui.run_javascript(f"""
            try {{
                let ctx = new (window.AudioContext || window.webkitAudioContext)();
                let osc = ctx.createOscillator(); let g = ctx.createGain();
                osc.type = "sine"; osc.frequency.setValueAtTime({freq}, ctx.currentTime);
                g.gain.setValueAtTime({gain}, ctx.currentTime);
                g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + {duration});
                osc.connect(g); g.connect(ctx.destination); osc.start();
                osc.stop(ctx.currentTime + {duration});
            }} catch (e) {{}}
            """)
        except Exception:
            pass
