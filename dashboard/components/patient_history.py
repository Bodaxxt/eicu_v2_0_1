"""Patient-history context panel.

History is shown for human context only. The five comorbidity flags have
unverifiable timing/provenance in the cohort and are deliberately NOT model
features. Optional intake fields live only in this page session: they are not
saved, not sent to the models, and not sent to an LLM automatically.
"""
from __future__ import annotations

import math
from typing import Any, Dict

from nicegui import ui

COMORBIDITIES = (
    ("has_diabetes", "Diabetes"),
    ("has_ckd", "Chronic kidney disease"),
    ("has_chf", "Heart failure"),
    ("has_copd", "COPD"),
    ("has_hypertension", "Hypertension"),
)

INTAKE_FIELDS = (
    ("known_conditions", "Known conditions", "e.g. diabetes, CKD — no names or IDs"),
    ("allergies", "Allergies", "Substance and reaction, if known"),
    ("current_meds", "Current medications", "Names only here; do not use as an order"),
    ("baseline_function", "Baseline function", "Mobility, cognition, home oxygen/dialysis"),
    ("code_status_goals", "Code status / goals", "Documented goals or limitations, if known"),
    ("suspected_infection_source", "Suspected infection source", "Suspected only — not a diagnosis"),
    ("devices_lines", "Devices / lines", "Airway, vascular access, drains, urinary catheter"),
)


def _clean(value: Any) -> str:
    if value is None:
        return "Not recorded"
    if isinstance(value, float) and math.isnan(value):
        return "Not recorded"
    text = str(value).strip()
    return text if text and text.lower() not in {"nan", "none", "nat"} else "Not recorded"


def _number(value: Any, digits: int = 1) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "Not recorded"
    if math.isnan(number):
        return "Not recorded"
    return f"{number:.{digits}f}"


def _one_hot(row: Dict[str, Any], prefix: str) -> str:
    hits = []
    for key, value in row.items():
        if not key.startswith(prefix):
            continue
        try:
            if float(value) == 1.0:
                hits.append(key[len(prefix):] or "Unspecified")
        except (TypeError, ValueError):
            continue
    return ", ".join(hits) if hits else "Not recorded"


def history_summary(row: Dict[str, Any]) -> Dict[str, Any]:
    """Pure, testable extraction of display-only history fields."""
    sex = _clean(row.get("gender"))
    return {
        "age": _number(row.get("age_clean", row.get("age")), 0),
        "sex_code": sex,
        "admission_source": _clean(row.get("unitadmitsource")),
        "admission_type": _one_hot(row, "admissiontype_"),
        "unit_type": _one_hot(row, "unittype_"),
        "unit_visit_number": _clean(row.get("unitvisitnumber")),
        "bmi": _number(row.get("bmi")),
        "weight_kg": _number(row.get("admissionweight")),
        "height_cm": _number(row.get("admissionheight"), 0),
        "comorbidities": {
            label: ("Recorded" if str(row.get(key)) in {"1", "1.0", "True"} else "Not recorded")
            for key, label in COMORBIDITIES
        },
    }


def render_patient_history(row: Dict[str, Any]) -> None:
    summary = history_summary(row)
    intake: Dict[str, str] = {key: "" for key, _, _ in INTAKE_FIELDS}

    with ui.card().classes("w-full").style(
        "background:#ffffff;border:1px solid #cfdde0;border-top:3px solid #0b2530;"
        "border-radius:4px;padding:20px;"
    ):
        ui.label("PATIENT HISTORY — CONTEXT ONLY").classes(
            "text-xs font-black tracking-widest text-slate-900"
        )
        ui.label(
            "Historical cohort fields. Comorbidity timing/provenance cannot be "
            "verified from this repository, so these flags are NOT used by the "
            "current models and must not be read as confirmed present-on-admission history."
        ).classes("text-xs text-amber-900 bg-amber-50 border border-amber-300 p-3")

        facts = [
            ("Age", summary["age"]),
            ("Sex code", summary["sex_code"]),
            ("Admission source", summary["admission_source"]),
            ("Admission type", summary["admission_type"]),
            ("Unit type", summary["unit_type"]),
            ("Unit visit", summary["unit_visit_number"]),
            ("BMI", summary["bmi"]),
            ("Admission weight (kg)", summary["weight_kg"]),
            ("Admission height (cm)", summary["height_cm"]),
        ]
        with ui.grid(columns=3).classes("w-full gap-3"):
            for label, value in facts:
                with ui.column().classes("gap-0 border-l-2 border-teal-700 pl-3"):
                    ui.label(label.upper()).classes("text-[10px] font-bold tracking-wider text-slate-500")
                    ui.label(value).classes("text-sm font-bold text-slate-900")

        ui.label("RECORDED COMORBIDITY FLAGS — NOT MODEL INPUTS").classes(
            "text-[11px] font-black tracking-wider text-slate-700 mt-2"
        )
        with ui.row().classes("w-full gap-2 flex-wrap"):
            for label, value in summary["comorbidities"].items():
                color = "#0b2530" if value == "Recorded" else "#5a6b73"
                ui.badge(f"{label}: {value}", color="transparent").style(
                    f"border:1px solid {color};color:{color};border-radius:2px;"
                    "padding:4px 8px;font-size:11px;"
                )

        with ui.expansion(
            "Optional structured history intake — this session only",
            icon="assignment",
        ).classes("w-full border border-slate-300 mt-2"):
            ui.label(
                "Documentation aid only. Entries stay in this browser page session, "
                "are not saved to a database, and are not sent to the ML models or "
                "LLM automatically. Do not enter names, national IDs, phone numbers, "
                "exact dates, or other identifying details."
            ).classes("text-xs text-rose-900 bg-rose-50 border border-rose-300 p-3")

            inputs = {}
            with ui.grid(columns=2).classes("w-full gap-3"):
                for key, label, hint in INTAKE_FIELDS:
                    inputs[key] = ui.textarea(label=label, placeholder=hint).classes("w-full")

            preview = ui.column().classes("w-full gap-1 border-t border-slate-200 pt-3")
            preview.set_visibility(False)

            def show_preview() -> None:
                for key, _, _ in INTAKE_FIELDS:
                    intake[key] = (inputs[key].value or "").strip()
                preview.clear()
                preview.set_visibility(True)
                with preview:
                    ui.label("SESSION HISTORY NOTE — HUMAN CONFIRMATION REQUIRED").classes(
                        "text-[11px] font-black tracking-wider text-slate-800"
                    )
                    entered = False
                    for key, label, _ in INTAKE_FIELDS:
                        if intake[key]:
                            entered = True
                            ui.label(f"{label}: {intake[key]}").classes("text-sm text-slate-800")
                    if not entered:
                        ui.label("No intake fields entered.").classes("text-sm text-slate-500")
                    ui.label(
                        "This note does not change the tier, probabilities, or flags."
                    ).classes("text-xs italic text-slate-500")

            def clear_intake() -> None:
                for field in inputs.values():
                    field.value = ""
                for key in intake:
                    intake[key] = ""
                preview.clear()
                preview.set_visibility(False)

            with ui.row().classes("gap-2"):
                ui.button("Preview session note", on_click=show_preview).props("outline color=primary")
                ui.button("Clear", on_click=clear_intake).props("flat color=negative")
