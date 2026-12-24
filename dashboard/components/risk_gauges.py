"""The two calibrated hour-6 probabilities, actually rendered.

This file used to end at line 100, mid-function, after computing margins it
never drew -- so the final assessment page showed no model scores at all,
and a test that asserted nothing kept it that way. It also demanded all
three old targets, which would have hidden mortality the moment "severe"
was dropped. Now each model renders on its own: a number where the question
applies, "not applicable" with the reason where it does not.

The bars run 0-50% rather than 0-100%, because calibrated probabilities in
this cohort mostly live under 30% and a full-scale gauge would make a
patient at three times the base rate look reassuring. The marker is the
model's HIGH rung from tier_thresholds.json. Margins are hand-set offsets
with no coverage property, and they say so.
"""
from typing import Any
import plotly.graph_objects as go
from nicegui import ui

from severity_agent.config import ML_PROBABILITY_THRESHOLDS, MODEL_TARGETS

AXIS_MAX_PCT = 50.0


def create_plotly_gauge(title: str, val_pct: float, interval_str: str = "",
                        accent_color: str = "#3b82f6",
                        marker_pct: float | None = None) -> go.Figure:
    """A single gauge on a stated 0-50% axis, with the HIGH rung marked."""
    gauge = {
        "axis": {"range": [0, AXIS_MAX_PCT], "tickwidth": 1, "tickcolor": "#9db2b8",
                 "tickfont": {"size": 10, "color": "#5a6b73"}, "ticksuffix": "%"},
        "bar": {"color": accent_color, "thickness": 0.28},
        "bgcolor": "rgba(15, 23, 42, 0.7)", "borderwidth": 1,
        "bordercolor": "rgba(255, 255, 255, 0.08)",
    }
    if marker_pct is not None:
        gauge["threshold"] = {"line": {"color": "#0b2530", "width": 2},
                              "thickness": 0.8, "value": min(marker_pct, AXIS_MAX_PCT)}
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=val_pct,
        number={"suffix": "%", "valueformat": ".1f",
                "font": {"size": 28, "color": "#0b2530", "family": "Courier New, monospace"}},
        title={"text": f"<b>{title}</b>", "font": {"size": 12, "color": "#5a6b73"}},
        gauge=gauge))
    fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      margin={"t": 35, "b": 10, "l": 25, "r": 25}, height=180)
    return fig


def render_risk_gauges(assessment: Any, *args: Any, **kwargs: Any) -> None:
    """Render each v2 model separately; ineligible is shown, not hidden."""
    if isinstance(assessment, dict) and "probabilities" not in assessment:
        probs, eligibility = assessment, kwargs.get("eligibility", {}) or {}
        unc = kwargs.get("uncertainty")
    elif isinstance(assessment, dict):
        probs = assessment.get("probabilities", {}) or {}
        eligibility = assessment.get("model_eligibility", {}) or {}
        unc = kwargs.get("uncertainty")
    else:
        probs = getattr(assessment, "probabilities", {}) or {}
        eligibility = getattr(assessment, "model_eligibility", {}) or {}
        unc = getattr(assessment, "uncertainty", None)
    for a in args:
        if unc is None and hasattr(a, "targets"):
            unc = a
    targets = getattr(unc, "targets", {}) or {} if unc else {}

    with ui.column().classes("w-full gap-2"):
        ui.label("Calibrated hour-6 probabilities").classes("text-xl font-extrabold tracking-tight text-slate-900")
        ui.label("Axis 0–50% · ink mark = HIGH rung").classes("text-xs text-slate-500 -mt-1")
        with ui.row().classes("w-full grid grid-cols-1 md:grid-cols-2 gap-4"):
            for key, spec in MODEL_TARGETS.items():
                p = probs.get(f"p_{key}")
                with ui.card().classes("glass-card p-5 border border-teal-100"):
                    if p is None:
                        ui.label(spec["label"].upper()).classes(
                            "text-xs font-bold text-slate-500 font-mono tracking-wider")
                        ui.label("Not applicable").classes("text-4xl font-extrabold tracking-tight text-slate-700")
                        ui.label(eligibility.get(key) or
                                 "this model did not score this record; a missing "
                                 "probability is not a low one").classes(
                            "text-xs text-amber-700")
                    else:
                        high = ML_PROBABILITY_THRESHOLDS.get(key, {}).get("high")
                        pct = p * 100.0
                        fill = min(pct, AXIS_MAX_PCT) / AXIS_MAX_PCT * 100.0
                        marker = None if high is None else min(high * 100.0, AXIS_MAX_PCT) / AXIS_MAX_PCT * 100.0
                        accent = "#e63946" if key == "mortality" else "#008c95"
                        marker_html = "" if marker is None else (
                            f'<span title="HIGH rung" style="position:absolute;left:{marker:.1f}%;top:-5px;'
                            'width:2px;height:24px;background:#0b2530;"></span>'
                        )
                        ui.html(f"""
                            <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:16px;">
                              <div style="font-size:11px;font-weight:800;letter-spacing:.12em;text-transform:uppercase;color:#5a6b73;">{spec['label']}</div>
                              <div style="font-size:52px;line-height:.95;font-weight:850;letter-spacing:-.04em;color:#0b2530;">{pct:.1f}<span style="font-size:24px;color:{accent};">%</span></div>
                            </div>
                            <div style="position:relative;height:14px;margin-top:18px;background:repeating-linear-gradient(90deg,#e1ebed 0 1px,transparent 1px 10%);border-top:1px solid #cfdde0;border-bottom:1px solid #cfdde0;">
                              <span style="position:absolute;left:0;top:3px;height:7px;width:{fill:.1f}%;background:{accent};transform-origin:left;animation:icu-rule-in 850ms cubic-bezier(.16,1,.3,1) both;"></span>
                              {marker_html}
                            </div>
                            <div style="display:flex;justify-content:space-between;margin-top:7px;font-size:10px;color:#5a6b73;"><span>0%</span><span>10</span><span>20</span><span>30</span><span>40</span><span>50%</span></div>
                        """).classes("w-full")
                        if p * 100.0 > AXIS_MAX_PCT:
                            ui.label(f"above the 50% axis: {p*100:.1f}%").classes("text-xs text-amber-700")
                        t = targets.get(key) if isinstance(targets, dict) else None
                        if t is not None:
                            ui.label(f"Hand-set margin [{t.approx_margin_lower*100:.1f}% – "
                                     f"{t.approx_margin_upper*100:.1f}%] · no coverage guarantee").classes(
                                "text-[11px] text-slate-500 font-mono")
                    ui.label(spec["note"] + ".").classes("text-[11px] text-slate-500")
        ui.label("No severity probability exists: that target was circular and was not "
                 "retrained. APACHE IV in the header is a first-24-hour score, and on "
                 "mortality it still beats this model (model_artifacts_v2/REPORT.md).").classes(
            "text-[11px] text-slate-500")
