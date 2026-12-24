"""PDF of one historical record: scores, flags, missing data, limits.

The disclaimer sits on the cover rather than the last page, and table cells
wrap instead of truncating evidence at 60 characters.
"""

from __future__ import annotations
import io
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm, mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    HRFlowable,
    PageBreak,
)
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from xml.sax.saxutils import escape

from severity_agent.clinical_language import DISCLAIMER, INTENDED_USE

# ── Colours ────────────────────────────────────────────────────────────────────
_PAGE_BG    = colors.HexColor("#ffffff")
_CARD_BG    = colors.HexColor("#e6f4f5")
_ACCENT     = colors.HexColor("#008c95")
_CYAN       = colors.HexColor("#008c95")  # presentation teal; legacy name
_TEXT       = colors.HexColor("#0b2530")
_SUBTEXT    = colors.HexColor("#5a6b73")
_CRITICAL   = colors.HexColor("#e63946")
_HIGH       = colors.HexColor("#e67e22")
_MODERATE   = colors.HexColor("#c98a00")
_STABLE     = colors.HexColor("#178a50")
_WHITE      = colors.white

_TIER_COLOURS = {
    "CRITICAL": _CRITICAL,
    "HIGH":     _HIGH,
    "MODERATE": _MODERATE,
    "STABLE":   _STABLE,
}

_URGENCY_COLOURS = {
    "IMMEDIATE": _CRITICAL,
    "URGENT":  _HIGH,
    "MONITOR": _MODERATE,
    "ROUTINE": _STABLE,
}


# ── Style helpers ──────────────────────────────────────────────────────────────
def _make_styles() -> dict:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "title", parent=base["Normal"],
            fontSize=22, textColor=_TEXT, fontName="Helvetica-Bold",
            spaceAfter=4, alignment=TA_CENTER,
        ),
        "subtitle": ParagraphStyle(
            "subtitle", parent=base["Normal"],
            fontSize=11, textColor=_SUBTEXT, fontName="Helvetica",
            spaceAfter=2, alignment=TA_CENTER,
        ),
        "section": ParagraphStyle(
            "section", parent=base["Normal"],
            fontSize=13, textColor=_CYAN, fontName="Helvetica-Bold",
            spaceBefore=14, spaceAfter=4,
        ),
        "body": ParagraphStyle(
            "body", parent=base["Normal"],
            fontSize=9, textColor=_TEXT, fontName="Helvetica",
            spaceAfter=4, leading=14,
        ),
        "small": ParagraphStyle(
            "small", parent=base["Normal"],
            fontSize=8, textColor=_SUBTEXT, fontName="Helvetica",
            spaceAfter=2, leading=11,
        ),
        "mono": ParagraphStyle(
            "mono", parent=base["Normal"],
            fontSize=8, textColor=_SUBTEXT, fontName="Courier",
            spaceAfter=2, leading=11,
        ),
        "disclaimer": ParagraphStyle(
            "disclaimer", parent=base["Normal"],
            fontSize=7.5, textColor=colors.HexColor("#5a6b73"),
            fontName="Helvetica-Oblique", spaceAfter=2, leading=11,
        ),
    }


def _hr() -> HRFlowable:
    return HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#d5e3e6"), spaceAfter=4)


# ── Main Export Function ───────────────────────────────────────────────────────
def export_pdf(
    patient_id: Any,
    assessment_dict: Dict[str, Any],
    patient_vitals: Dict[str, Any],
    english_report: str = "",
    sbar_text: str = "",
    output_path: Optional[str] = None,
) -> bytes:
    """Generate the full ICU Guard PDF report and return raw bytes.

    Args:
        patient_id:       Patient identifier string.
        assessment_dict:  ``FullClinicalAssessment.to_dict()`` output.
        patient_vitals:   Raw vitals row dict.
        english_report:   Pre-generated English narrative string.
        sbar_text:        Pre-generated SBAR string.
        output_path:      If provided, also write the PDF to this file path.

    Returns:
        PDF bytes.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        rightMargin=1.8 * cm,
        leftMargin=1.8 * cm,
        topMargin=2 * cm,
        bottomMargin=1.8 * cm,
    )
    S = _make_styles()
    story: List = []
    W = A4[0] - 3.6 * cm  # usable width

    # ── 1. Cover page ──────────────────────────────────────────────────────────
    tier = assessment_dict.get("severity_tier", "UNKNOWN")
    tier_color = _TIER_COLOURS.get(tier, _ACCENT)
    score = assessment_dict.get("overall_score", 0.0)
    ts = datetime.now().strftime("%Y-%m-%d  %H:%M")

    story.append(Spacer(1, 30))
    story.append(Paragraph("ICU GUARD v5.0", S["title"]))
    story.append(Paragraph("Research prototype — not for clinical use", S["subtitle"]))
    story.append(Spacer(1, 8))
    story.append(_hr())
    story.append(Spacer(1, 8))

    cover_data = [
        ["Patient ID", str(patient_id)],
        ["Generated", ts],
        ["Severity Tier", tier],
        ["Composite Score", f"{score:.1f} / 10.0"],
        ["Most prominent finding", assessment_dict.get("most_prominent_finding", "—")],
        ["Trajectory", assessment_dict.get("trajectory", "—")],
    ]
    cover_tbl = Table(cover_data, colWidths=[5 * cm, W - 5 * cm])
    cover_tbl.setStyle(TableStyle([
        ("BACKGROUND",  (0, 0), (0, -1), colors.HexColor("#e6f4f5")),
        ("BACKGROUND",  (1, 0), (1, -1), colors.HexColor("#ffffff")),
        ("TEXTCOLOR",   (0, 0), (0, -1), _SUBTEXT),
        ("TEXTCOLOR",   (1, 0), (1, -1), _TEXT),
        ("FONTNAME",    (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME",    (1, 0), (1, -1), "Helvetica"),
        ("FONTSIZE",    (0, 0), (-1, -1), 9),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.HexColor("#ffffff"), colors.HexColor("#f4f8f8")]),
        ("GRID",        (0, 0), (-1, -1), 0.3, colors.HexColor("#d5e3e6")),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING",  (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        # Highlight tier row
        ("BACKGROUND",  (1, 2), (1, 2), tier_color),
        ("TEXTCOLOR",   (1, 2), (1, 2), _WHITE),
        ("FONTNAME",    (1, 2), (1, 2), "Helvetica-Bold"),
    ]))
    story.append(cover_tbl)
    story.append(Spacer(1, 12))
    story.append(Paragraph(escape(DISCLAIMER), S["body"]))
    story.append(Paragraph(escape(INTENDED_USE), S["small"]))
    story.append(PageBreak())

    # ── 2. Risk Summary ────────────────────────────────────────────────────────
    story.append(Paragraph("1. CALIBRATED HOUR-6 PROBABILITIES", S["section"]))
    story.append(_hr())
    probs = assessment_dict.get("probabilities", {})
    eligibility = assessment_dict.get("model_eligibility", {}) or {}
    def _pct(v, key=None):
        if v is not None:
            return f"{v*100:.1f}%"
        return eligibility.get(key) or "not applicable"
    risk_data = [
        ["Question the model answers", "Probability", "What limits it"],
        [Paragraph("In-hospital mortality at hour 6 (not 28-day)", S["body"]),
         _pct(probs.get('p_mortality'), 'mortality'),
         Paragraph("Calibrated, first-6-hour features only. APACHE IV predicted mortality still discriminates better on the same rows, having seen 24 hours.", S["small"])],
        [Paragraph("New vasopressor or ventilation in the next 24 h (exploratory)", S["body"]),
         _pct(probs.get('p_deterioration'), 'deterioration'),
         Paragraph("61 events among patients on no organ support at hour 6. Not shown where support had already started, because the question no longer exists.", S["small"])],
        [Paragraph("Severity", S["body"]), "not modelled",
         Paragraph("The old target was circular and was not retrained. APACHE IV, where shown, is a first-24-hour score.", S["small"])],
        ["Composite severity (arbitrary 0-10 scale)", f"{score:.1f} / 10", tier],
    ]
    risk_tbl = _make_table(risk_data, col_widths=[6 * cm, 4 * cm, W - 10 * cm])
    story.append(risk_tbl)

    # Escalation
    if assessment_dict.get("escalation_occurred"):
        story.append(Spacer(1, 6))
        story.append(Paragraph("Rule raised the tier above the model scores", S["section"]))
        for r in assessment_dict.get("escalation_reasons", []):
            story.append(Paragraph(escape(f"• {r}"), S["body"]))

    story.append(Spacer(1, 10))

    # ── 3. Organ Systems ───────────────────────────────────────────────────────
    story.append(Paragraph("2. ELEVEN RULES (ABSENCE IS NOT NORMALITY)", S["section"]))
    story.append(_hr())
    organs = assessment_dict.get("organs", {})
    org_data = [["System", "Grade", "Description", "Key Evidence"]]
    for name, info in organs.items():
        grade = info.get("grade", 0)
        desc  = info.get("description", "")
        evid  = "; ".join(info.get("evidence", []))
        org_data.append([Paragraph(escape(name), S["body"]), "not assessed" if grade is None else str(grade), Paragraph(escape(desc), S["small"]), Paragraph(escape(evid or "no evidence recorded"), S["small"])])
    org_tbl = _make_table(org_data, col_widths=[3.5*cm, 1.5*cm, 6*cm, W-11*cm])
    _color_grade_column(org_tbl, col=1, data=org_data)
    story.append(org_tbl)

    # ── 4. Clinical Syndromes ──────────────────────────────────────────────────
    story.append(Paragraph("3. FINDINGS THAT OCCURRED TOGETHER (NOT DIAGNOSES)", S["section"]))
    story.append(_hr())
    pats = assessment_dict.get("patterns", [])
    if pats:
        pat_data = [["Flag", "Rule strength", "Review", "Flag and missing data"]]
        for p in pats:
            pat_data.append([
                Paragraph(escape(p.get("name", "")), S["body"]),
                p.get("confidence", ""), p.get("urgency", ""),
                Paragraph(escape(p.get("recommendation", "")), S["small"]),
            ])
        story.append(_make_table(pat_data, col_widths=[5*cm, 2.5*cm, 2.5*cm, W-10*cm]))
    else:
        story.append(Paragraph("No flag combination fired on the available data. That is not evidence of absence.", S["body"]))

    story.append(Spacer(1, 10))

    # ── 5. Action Plan ─────────────────────────────────────────────────────────
    story.append(Paragraph("4. FLAGS FOR CLINICIAN REVIEW", S["section"]))
    story.append(_hr())
    recs = assessment_dict.get("recommendations", {})
    if recs:
        story.append(Paragraph(escape(recs.get('headline', '')), S["body"]))
        story.append(Spacer(1, 4))
        for act in recs.get("priority_flags", []):
            story.append(Paragraph(escape(f"• {act}"), S["body"]))
        for caution in recs.get("data_limitations", []):
            story.append(Paragraph(escape(caution), S["small"]))
    else:
        story.append(Paragraph("No review flags were produced.", S["body"]))

    story.append(PageBreak())

    # ── 6. English Narrative ───────────────────────────────────────────────────
    if english_report:
        story.append(Paragraph("5. FULL CLINICAL NARRATIVE (English)", S["section"]))
        story.append(_hr())
        for line in english_report.split("\n"):
            if line.startswith("="):
                continue
            story.append(Paragraph(escape(line) or " ", S["mono"]))
        story.append(PageBreak())

    # ── 7. Uncertainty ─────────────────────────────────────────────────────────
    unc = assessment_dict.get("uncertainty")
    if unc:
        story.append(Paragraph("6. MISSINGNESS AND HAND-SET MARGINS", S["section"]))
        story.append(_hr())
        u_data = [
            ["Caution level (not reliability)", unc.get("reliability_tier", "—")],
            ["Composite Uncertainty", f"{unc.get('composite_uncertainty', 0)*100:.1f}%"],
            ["Missingness/OOD heuristic", f"{unc.get('epistemic_uncertainty', 0)*100:.1f}%"],
            ["Score-boundary heuristic", f"{unc.get('aleatoric_uncertainty', 0)*100:.1f}%"],
            ["OOD Score", f"{unc.get('ood_score', 0)*100:.1f}%"],
        ]
        story.append(_make_table(u_data, col_widths=[6*cm, W-6*cm]))
        if unc.get("advisory"):
            story.append(Spacer(1, 6))
            story.append(Paragraph(escape(unc["advisory"]), S["small"]))
        story.append(Spacer(1, 10))

    # ── 8. SBAR ────────────────────────────────────────────────────────────────
    if sbar_text:
        story.append(Paragraph("7. SBAR-SHAPED SUMMARY (NOT A HANDOFF)", S["section"]))
        story.append(_hr())
        for line in sbar_text.split("\n"):
            if line.startswith("="):
                continue
            story.append(Paragraph(escape(line) or " ", S["mono"]))
        story.append(Spacer(1, 10))

    # ── 9. Disclaimer ──────────────────────────────────────────────────────────
    story.append(_hr())
    story.append(Paragraph(escape(DISCLAIMER), S["disclaimer"]))

    doc.build(story)
    pdf_bytes = buf.getvalue()

    if output_path:
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        with open(output_path, "wb") as f:
            f.write(pdf_bytes)

    return pdf_bytes


# ── Helper utilities ───────────────────────────────────────────────────────────
def _tier_text(prob: float) -> str:
    if prob >= 0.7:
        return "CRITICAL"
    if prob >= 0.5:
        return "HIGH"
    if prob >= 0.3:
        return "MODERATE"
    return "LOW"


def _make_table(data: List[List], col_widths: List) -> Table:
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0), colors.HexColor("#e6f4f5")),
        ("TEXTCOLOR",     (0, 0), (-1, 0), _CYAN),
        ("FONTNAME",      (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, -1), 8.5),
        ("TEXTCOLOR",     (0, 1), (-1, -1), _TEXT),
        ("FONTNAME",      (0, 1), (-1, -1), "Helvetica"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#ffffff"), colors.HexColor("#f4f8f8")]),
        ("GRID",          (0, 0), (-1, -1), 0.25, colors.HexColor("#d5e3e6")),
        ("LEFTPADDING",   (0, 0), (-1, -1), 6),
        ("TOPPADDING",    (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return tbl


def _color_grade_column(tbl: Table, col: int, data: List[List]) -> None:
    """Apply per-row background to a grade column based on value."""
    grade_bg = {0: colors.HexColor("#e8f6ee"), 1: colors.HexColor("#fff3e6"), 2: colors.HexColor("#fdecec")}
    for i, row in enumerate(data[1:], start=1):
        try:
            g = int(row[col])
            bg = grade_bg.get(g, colors.HexColor("#e6f4f5"))
            tbl.setStyle(TableStyle([("BACKGROUND", (col, i), (col, i), bg)]))
        except (ValueError, IndexError):
            pass
