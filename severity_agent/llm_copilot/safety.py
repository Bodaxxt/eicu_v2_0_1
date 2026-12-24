"""Guardrails for the optional language-model layer.

Two limits matter here, and neither is a guarantee. The scrubber removes
known identifier fields and obvious identifier patterns, but free text a user
types can still contain anything, so this is identifier reduction rather than
"zero PHI" or HIPAA compliance. The output filter is stricter in effect:
every copilot response passes through stamp_advisory, and a response carrying
a dose or a treatment order is replaced outright instead of being shown with
a disclaimer underneath it.
"""

import re
from typing import Dict, Any

from severity_agent.clinical_language import INTENDED_USE

ADVISORY_WATERMARK = f"""
[RESEARCH PROTOTYPE — NOT FOR CLINICAL USE]
{INTENDED_USE}
Language-model text is unverified, cites no checked source, and must not be
used to diagnose or treat anyone.
"""

SYSTEM_GUARDRAILS = (
    "You are explaining the output of a student research prototype built on "
    "historical demo data. You are not the treating clinician and you have no "
    "access to guidelines or the patient. Never give a dose, a drug choice, a "
    "fluid volume, a ventilator setting, a transfusion decision or any other "
    "treatment order, even if asked directly; explain instead which data the "
    "prototype lacks. Do not name a syndrome diagnosis the data cannot "
    "establish, do not invent probabilities or citations, and say plainly when "
    "the record cannot answer the question. If structured history is ever "
    "provided after explicit human confirmation, only extract or summarise it, "
    "cite the source field for every statement, abstain when fields are missing "
    "or conflicting, and never infer a diagnosis, allergy, medication, code "
    "status, or infection source that was not explicitly recorded."
)

_DOSE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:mg/kg|mcg/kg|mcg\b|µg|units?/min|u/kg|ml/kg|l/hr|g/kg|mg/day|mg\s+iv|g\s+iv|ml/hr)",
    re.IGNORECASE,
)
_ORDER = re.compile(
    r"\b(?:administer|start|initiate|give|infuse|transfuse|intubate|prescribe|order|titrate)\b"
    r"[^.\n]{0,60}\b(?:antibiotic|antimicrobial|norepinephrine|vasopressin|insulin|"
    r"crystalloid|fluid|dobutamine|milrinone|terlipressin|hydrocortisone|albumin|"
    r"tranexamic|bicarbonate|platelet|cryoprecipitate|prbc|blood|diuretic|vasopressor|"
    r"inotropic|ventilation|dialysis|rrt|cvvhdf|bundle|protocol|antimicrobial)\b",
    re.IGNORECASE,
)


_ORDER_NOUN = re.compile(
    r"\b(?:titration|intubation|transfusion|bolus|infusion)\b[^.\n]{0,40}"
    r"\b(?:indicated|required|recommended|needed)\b|"
    r"\b(?:requires?|needs?|start|give)\b[^.\n]{0,40}\b(?:fluid|bolus|antibiotic|vasopressor|insulin|dialysis|transfusion)\b",
    re.IGNORECASE)
# Assertive staging/diagnosis the data cannot support. Negations the product
# itself writes ("KDIGO staging is not possible") don't match a stage number.
_UNSUPPORTED = re.compile(
    r"\bKDIGO stage \d|\b28-day (?:all-cause )?mortality (?:is|of)\b|"
    r"\bconformal\b[^.\n]{0,40}\bguarantee|\bcausal (?:graph|effect|inference) (?:shows|proves|estimates)|"
    r"\b(?:diagnosis is|diagnosed with|patient has sepsis|septic shock is present|"
    r"ards is present|aki is present|dic is present)\b",
    re.IGNORECASE)

def contains_treatment_order(text: str) -> bool:
    return bool(_DOSE.search(text) or _ORDER.search(text) or _ORDER_NOUN.search(text)
                or _UNSUPPORTED.search(text) or re.search(r"\bSTAT\b", text))


class PHIScrubber:
    """Removes known identifier fields. Reduction, not a privacy guarantee."""

    PHI_FIELDS = {
        'patientunitstayid', 'uniquepid', 'patient_id', 'mrn', 'name',
        'hospitalid', 'wardid', 'unitdischargeoffset', 'hospitaldischargeoffset',
        'det_event_offset', 'severe_event_offset', 'lac_crit_offset',
        # Session history intake is documentation-only and is never forwarded
        # to an LLM automatically.
        'known_conditions', 'allergies', 'current_meds', 'baseline_function',
        'code_status_goals', 'suspected_infection_source', 'devices_lines',
        'patient_history', 'history_intake'
    }

    @classmethod
    def sanitize_features(cls, patient_features: Dict[str, Any]) -> Dict[str, Any]:
        clean = {}
        for k, v in patient_features.items():
            if any(phi in k.lower() for phi in cls.PHI_FIELDS):
                continue
            if isinstance(v, str) and re.search(r'\d{4}-\d{2}-\d{2}', v):
                continue
            clean[k] = v
        return clean

    @classmethod
    def sanitize_text(cls, text: str) -> str:
        """Mask obvious identifiers. Free text can still leak, so users are
        told not to type identifying details rather than promised safety."""
        sanitized = re.sub(r'Patient\s*(ID)?\s*[:#-]?\s*\w+', 'Patient: [ANONYMIZED]', text, flags=re.IGNORECASE)
        sanitized = re.sub(r'[\w.+-]+@[\w-]+\.[\w.-]+', '[EMAIL-MASKED]', sanitized)
        sanitized = re.sub(r'(?:\+?\d[\d\s().-]{7,}\d)', '[PHONE-MASKED]', sanitized)
        return re.sub(r'\b\d{6,10}\b', '[ID-MASKED]', sanitized)


def stamp_advisory(text: str) -> str:
    """Block treatment orders, then stamp the intended use on what remains."""
    if contains_treatment_order(text):
        text = (
            "This response was withheld because it contained a dose or a "
            "treatment order. ICU Guard is a research prototype on historical "
            "demo data: it does not know the diagnosis, allergies, current "
            "drugs, weight basis, goals of care or contraindications, so it "
            "cannot recommend treatment for anyone. It can explain which rule "
            "flags fired and which data are missing."
        )
    watermark = ADVISORY_WATERMARK.strip()
    if watermark in text:
        return text
    return f"{watermark}\n\n{text}\n\n{watermark}"
