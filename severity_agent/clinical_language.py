"""Shared, honest wording for every clinical output ICU Guard produces.

Phase 1 of the repair plan removed treatment orders, doses and syndrome
diagnoses from the system. The data behind this prototype cannot support
them: it has no infection source, no FiO2 or PEEP, no baseline creatinine,
no medication list, no allergies, and its vital signs are six-hour
aggregates whose extremes may not even come from the same moment.

So every rule now does exactly one thing when it fires. It flags the finding
for clinician review, it says which recorded values raised the flag, and it
names the information that would be needed before anyone could call it a
diagnosis. Keeping that wording in one module is deliberate: a dose or an
order cannot creep back into one report template while the others stay
clean, and a single text search over this file covers the whole product.
"""

INTENDED_USE = (
    "ICU Guard is an educational research prototype built on historical, "
    "de-identified demo data (eICU-CRD Demo v2.0.1). It is not a medical "
    "device, it has not been clinically or prospectively validated, and it "
    "must not be used for clinical care or for decisions about a real patient."
)

DISCLAIMER = (
    "Research prototype on historical demo data — not for clinical use. "
    "Rule outputs are flags for review, not diagnoses, and the system does "
    "not recommend treatment."
)

SIMULATION_BADGE = "SIMULATION — synthetic data"

# What each flag or system would need before the finding could be interpreted
# clinically. This is the honest replacement for a treatment protocol: the
# system states the limits of what it saw instead of acting as if the
# diagnosis were settled.
MISSING_CONTEXT = {
    "SIRS/Lactate Screen": (
        "infection source, cultures, antibiotics and a SOFA change from "
        "baseline, so this screen cannot establish sepsis"
    ),
    "SIRS screen with hypotension and/or hyperlactatemia": (
        "infection source, cultures, fluid response and vasopressor timing, "
        "so this flag cannot establish hypotension with hyperlactatemia"
    ),
    "Respiratory": (
        "FiO2, PEEP, ventilation status and chest imaging, so oxygen values "
        "here cannot be graded as a syndrome"
    ),
    "Hypoxemia flag": (
        "FiO2, PEEP, timing, bilateral opacities on imaging and cardiac "
        "assessment, which a Berlin ARDS assessment would require"
    ),
    "Hypoxemia without hypercapnia": (
        "FiO2, PEEP, imaging and whether the blood gas values came from the "
        "same sample"
    ),
    "Hypercapnia with acidemia": (
        "whether PaCO2 and pH came from the same blood gas, baseline CO2, "
        "ventilation status and sedation"
    ),
    "Renal": (
        "baseline creatinine, the timing of any change, chronic kidney "
        "disease status and dialysis, so KDIGO staging is not possible"
    ),
    "Renal dysfunction flag": (
        "baseline creatinine, the timing of any change, chronic kidney "
        "disease status, nephrotoxic drugs and dialysis"
    ),
    "Combined hepatic and renal dysfunction": (
        "cirrhosis and ascites status, shock, nephrotoxins, structural kidney "
        "disease and response to volume expansion, which an exclusion "
        "diagnosis such as hepatorenal syndrome would require"
    ),
    "Hepatic": "bilirubin in this cohort, liver history, and the medication list",
    "Coagulation": (
        "anticoagulant drugs, fibrinogen, D-dimer and prothrombin time in "
        "seconds, so an ISTH DIC score cannot be computed"
    ),
    "Thrombocytopenia with coagulopathy": (
        "D-dimer or FDP, fibrinogen, prothrombin time in seconds, a known "
        "underlying cause and the medication list"
    ),
    "Neurological": (
        "sedation, ventilation and airway status, and any delirium "
        "assessment such as CAM-ICU or RASS"
    ),
    "Reduced consciousness (GCS 9-14)": (
        "CAM-ICU or RASS, sedation, and whether the level of consciousness "
        "fluctuated over time, so this flag is not delirium"
    ),
    "Reduced consciousness with respiratory compromise": (
        "airway and ventilation status and sedation; many low GCS values in "
        "this cohort come from patients who were already ventilated"
    ),
    "Hemodynamic": (
        "whether extreme readings persisted or were single artifacts, plus "
        "fluids, drug doses and cardiac assessment"
    ),
    "Hypotension with narrow pulse pressure": (
        "ECG, troponin, echocardiography and signs of congestion, so a "
        "cardiogenic cause cannot be separated from bleeding or dehydration"
    ),
    "Anemia with hypotension and/or tachycardia": (
        "a bleeding source, the change in hemoglobin over time, trauma and "
        "timing, so acute hemorrhage cannot be separated from chronic anemia"
    ),
    "Hypotension recorded with vasopressor support": (
        "drug names and doses, fluid volume and timing, and whether the low "
        "pressure and the vasopressor overlapped in time"
    ),
    "Hematologic": (
        "active bleeding, symptoms, cardiac ischemia, blood compatibility "
        "and patient preference"
    ),
    "Metabolic": (
        "whether pH and lactate came from the same sample, ketones, toxins "
        "and the cause of the acid-base disturbance"
    ),
    "Severe acidemia": (
        "the cause of the acidemia, repeat blood gas timing, ketones, toxins "
        "and renal replacement status"
    ),
    "Endocrine": (
        "ketones, bicarbonate, calculated anion gap, osmolality, diabetes "
        "history and current glucose-lowering drugs"
    ),
    "Hyperglycemia with acidemia and/or hypernatremia": (
        "ketones, bicarbonate, calculated anion gap, osmolality and mental "
        "status, so this flag cannot establish DKA or a hyperosmolar state"
    ),
    "Nutritional": (
        "recent intake, weight change, albumin in this cohort and a dietitian "
        "assessment"
    ),
    "Multi-system dysfunction (SOFA-style systems)": (
        "the systems that could not be assessed at all, and whether the "
        "extreme values in different systems occurred at the same time"
    ),
    "Physiological instability after surgical admission": (
        "the operation performed, drains and wound findings, and anaesthetic "
        "drugs"
    ),
}

_DEFAULT_MISSING = (
    "the clinical context, medication list and timing that these six-hour "
    "aggregates do not record"
)


def missing_context(name: str) -> str:
    """Information this dataset does not contain for a given flag."""
    return MISSING_CONTEXT.get(name, _DEFAULT_MISSING)


def flag_for_review(name: str, reason: str = "") -> str:
    """The only action wording the system produces for a raised flag."""
    text = f"Flag for clinician review: {name}."
    if reason:
        text += f" Reason: {reason}."
    text += (
        f" Not available in this data: {missing_context(name)}. "
        "This prototype does not diagnose or recommend treatment."
    )
    return text


def no_flag(name: str) -> str:
    """Wording when a rule did not fire. Absence is not reassurance."""
    return (
        f"No {name} flag on the data available. That is not evidence the "
        f"condition is absent, because the data lacks {missing_context(name)}."
    )


def system_action(name: str, grade) -> str:
    """Suggested-action wording for one graded system."""
    if grade is None:
        return (
            "Insufficient data — this system was not assessed. Obtain the "
            "missing measurement before relying on it."
        )
    if grade == 0:
        return (
            "No flag from this rule on the recorded values. Absence of a "
            "flag is not a normal clinical assessment."
        )
    return flag_for_review(name, f"this rule graded the recorded values {grade} of 3")
