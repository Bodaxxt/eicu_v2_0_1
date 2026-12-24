"""
ICU Guard v5.0 — Organ Cards Component
Renders the 11 evidence-based physiological organ failure detectors
with clinical injury grades (0-3), evidence findings, progress bars, and guideline references.
"""

from typing import Dict, Any
from nicegui import ui
from dashboard.utils.constants import TIER_COLORS, TIER_CRITICAL, TIER_HIGH, TIER_MODERATE, TIER_STABLE

ORGAN_ICONS = {
    "Respiratory": "O2",
    "Hemodynamic": "BP",
    "Renal": "Cr",
    "Neurological": "GCS",
    "SIRS/Lactate Screen": "SIRS",
    "Hepatic": "LFT",
    "Coagulation": "COAG",
    "Metabolic": "pH",
    "Endocrine": "GLU",
    "Hematologic": "CBC",
    "Nutritional": "NUT",
}

GRADE_COLORS = {
    0: ("#178A50", "Grade 0: no flag on recorded values"),
    1: ("#C98A00", "Grade 1: Mild Stress"),
    2: ("#E67E22", "Grade 2: clearly abnormal values"),
    3: ("#E63946", "Grade 3: extreme recorded values"),
    # Phase 2: not assessed is its own state, and it must not render green.
    None: ("#64748B", "Not assessed — insufficient data"),
}


def render_organ_cards(organ_assessments: Any) -> None:
    """Renders the 11 organ failure assessment cards in an ultra-clean responsive grid."""
    if hasattr(organ_assessments, "organ_assessments"):
        organ_assessments = organ_assessments.organ_assessments
    organ_assessments = organ_assessments or {}

    with ui.card().classes("w-full glass-card p-4 flex flex-col gap-3"):
        with ui.row().classes("w-full justify-between items-center border-b border-teal-100/60 pb-2"):
            with ui.row().classes("items-center gap-2"):
                ui.label("11").classes("text-sm font-black text-teal-700")
                ui.label("11 RULES OVER RECORDED VALUES").classes("text-xs font-bold text-slate-900 tracking-wider")
            
            failing_count = sum(1 for a in organ_assessments.values() if a.at_least(2))
            ui.badge(f"{failing_count} graded 2 or above", color="red-1" if failing_count > 0 else "teal-1").classes(
                "text-xs font-bold " + ("text-rose-700" if failing_count > 0 else "text-teal-700")
            )

        # 3-column Grid for desktop, 2 for tablet, 1 for mobile
        with ui.row().classes("w-full grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5 pt-1"):
            for organ_name, assessment in organ_assessments.items():
                grade = assessment.grade
                color, grade_label = GRADE_COLORS.get(grade, GRADE_COLORS[None])
                icon = ORGAN_ICONS.get(organ_name, "—")
                progress_pct = 0 if grade is None else int((grade / 3.0) * 100)

                with ui.card().classes(
                    "bg-white p-3.5 border flex flex-col justify-start transition-all hover:border-teal-600 min-w-0 overflow-hidden"
                ).style(f"border-color: {color}44; border-left: 4px solid {color};"):
                    # Card Header
                    with ui.row().classes("w-full justify-between items-start"):
                        with ui.row().classes("items-center gap-2"):
                            ui.label(icon).classes("text-[10px] font-black tracking-widest px-1.5 py-1 border").style(f"color: {color}; border-color: {color}66; background: {color}12;")
                            with ui.column().classes("gap-0 min-w-0"):
                                ui.label(organ_name.upper()).classes("text-xs font-black text-slate-900 tracking-wider")
                                ui.label(assessment.guideline_reference).classes("text-[10px] leading-snug text-slate-500 break-words")

                        ui.badge("n/a" if grade is None else f"G{grade}", color="transparent").style(
                            f"background-color: {color}22; color: {color}; border: 1px solid {color}66; font-weight: 800; font-size: 0.72rem; padding: 2px 7px;"
                        ).tooltip(grade_label)

                    # Progress Bar
                    ui.html(f"""
                        <div class="w-full bg-teal-50 rounded-full h-1.5 mt-2.5 overflow-hidden">
                            <div style="width: {max(progress_pct, 6)}%; height: 100%; background-color: {color}; border-radius: 9999px;"></div>
                        </div>
                    """)

                    # Clinical Description
                    ui.label(assessment.description).classes("text-xs text-slate-700 font-medium mt-2 leading-snug line-clamp-2")

                    # Evidence Bullets
                    if assessment.clinical_evidence:
                        with ui.column().classes("w-full gap-1 mt-2 bg-white/60 p-2 rounded border border-teal-100/80"):
                            ui.label("EVIDENCE:").classes("text-[9px] font-bold text-slate-500 tracking-wider")
                            for ev in assessment.clinical_evidence[:2]:
                                ui.label(f"• {ev}").classes("text-[11px] leading-relaxed text-slate-700 break-words whitespace-normal")

                    # Suggested Action
                    if assessment.suggested_action:
                        ui.label(assessment.suggested_action).classes(
                            "text-[11px] leading-relaxed text-teal-800 mt-2 break-words whitespace-normal"
                        )
