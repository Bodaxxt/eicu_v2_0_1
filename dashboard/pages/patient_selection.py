"""
ICU Guard v5.0 — Patient Selection Page
Provides clinical registry navigation, tiered triage overview, live search,
patient preview dialog, and simulation bootstrapping.
"""

from typing import Dict, Any, Optional
from nicegui import ui, app

from dashboard.config import config
from dashboard.utils.constants import (
    TIER_CRITICAL,
    TIER_HIGH,
    TIER_MODERATE,
    TIER_STABLE,
    ALL_TIERS,
    TIER_COLORS,
)
from dashboard.utils.data_loader import get_data_loader
from dashboard.components.patient_table import PatientTable
from dashboard.components.disclaimer import disclaimer_footer


def patient_selection_page():
    """Renders the main clinical patient selection interface."""
    loader = get_data_loader()
    stats = loader.get_summary_stats()
    all_records = loader.get_filtered_records()

    # Page State
    selected_patient_container: Dict[str, Any] = {"patient": all_records[0] if all_records else None}

    # -------------------------------------------------------------------------
    # 1. Header Bar: Hospital Branding & Telemetry Status
    # -------------------------------------------------------------------------
    with ui.header().classes("w-full bg-white px-6 pt-3 pb-5 items-center justify-between z-20"):
        with ui.row().classes("items-center gap-4"):
            ui.html("""
                <div style="width:46px;height:46px;background:#0b2530;display:flex;align-items:center;justify-content:center;">
                  <svg width="34" height="18" viewBox="0 0 34 18" aria-hidden="true">
                    <path d="M1 11 H9 L13 4 L18 15 L21 11 H33" fill="none" stroke="#ffffff" stroke-width="2.4"/>
                    <path d="M21 11 H33" fill="none" stroke="#e63946" stroke-width="2.4"/>
                  </svg>
                </div>
            """)
            with ui.column().classes("gap-0"):
                ui.label("ICU GUARD").classes("text-[22px] leading-none font-black tracking-tight text-slate-900")
                ui.label("Research prototype · eICU-CRD Demo v2.0.1 · not for clinical use").classes("text-xs text-slate-500 mt-1")

        with ui.row().classes("items-center gap-5"):
            with ui.row().classes("items-center gap-2"):
                ui.html('<div class="pulse-indicator"></div>')
                ui.label("Historical demo data").classes("text-xs font-bold text-slate-700")
            ui.button("Live prediction", on_click=lambda: ui.navigate.to("/live_prediction")).props("flat color=primary size=sm")
            ui.button("HL7 stream", on_click=lambda: ui.navigate.to("/hl7_stream")).props("flat color=primary size=sm")

    # -------------------------------------------------------------------------
    # 2. Main Body Container
    # -------------------------------------------------------------------------
    with ui.column().classes("w-full max-w-7xl mx-auto px-6 pt-1 pb-6 gap-5"):

        # ---------------------------------------------------------------------
        # Hero figure + ruled KPI strip. The story is the audit: the first
        # build called 91% critical; the rebuilt scoring calls 26.4%.
        # ---------------------------------------------------------------------
        total = max(stats["total_patients"], 1)
        tier_rows = [
            ("CRITICAL", stats["critical_count"], TIER_COLORS[TIER_CRITICAL], "Extreme recorded values or high model score"),
            ("HIGH", stats["high_count"], TIER_COLORS[TIER_HIGH], "Rule flags and/or model scores"),
            ("MODERATE", stats["moderate_count"], TIER_COLORS[TIER_MODERATE], "Fewer or milder flags"),
            ("STABLE", stats["stable_count"], TIER_COLORS[TIER_STABLE], "No flag raised the tier"),
        ]
        dot_counts = [round(count / total * 100) for _, count, _, _ in tier_rows]
        dot_counts[-1] += 100 - sum(dot_counts)
        dots = []
        dot_index = 0
        for (_, _, color, _), n_dots in zip(tier_rows, dot_counts):
            for _ in range(n_dots):
                dots.append(
                    f'<span class="icu-dot" style="background:{color};animation-delay:{dot_index * 9}ms"></span>'
                )
                dot_index += 1

        with ui.card().classes("w-full icu-hero"):
            with ui.row().classes("w-full items-end justify-between gap-10 flex-wrap"):
                with ui.column().classes("gap-3 max-w-2xl"):
                    ui.label(f"First six hours · {stats['total_patients']:,} historical stays").classes("icu-eyebrow")
                    ui.html(
                        '<div class="icu-hero-title">The alarm was<br>the problem. '
                        f'<span class="icu-red">{1552 / total * 100:.0f}%</span> became '
                        f'<span class="icu-teal">{stats["critical_pct"]:.1f}%.</span></div>'
                    )
                    ui.label(
                        "The first build called almost everyone critical. The rebuilt scoring "
                        "separates the cohort, shows the recorded evidence, and says plainly "
                        "when data is missing."
                    ).classes("text-[15px] leading-relaxed text-slate-600 max-w-xl")
                with ui.column().classes("gap-3"):
                    ui.html(f'<div class="icu-dot-field">{"".join(dots)}</div>')
                    ui.label("100 dots = the whole demo cohort, coloured by current tier.").classes(
                        "text-xs text-slate-500"
                    )

        def set_tier_filter(tier_name: str) -> None:
            tier_select.value = tier_name
            apply_filters()

        with ui.element("div").classes("w-full icu-kpi-strip"):
            with ui.element("div").classes("icu-kpi").on("click", lambda: set_tier_filter("ALL")):
                ui.label("DEMO COHORT").classes("text-[11px] font-extrabold tracking-[0.14em] text-slate-500")
                ui.label(f"{stats['total_patients']:,}").classes("text-4xl font-black tracking-tight text-slate-900 mt-2")
                ui.label("eICU-CRD Demo v2.0.1 stays").classes("text-xs text-slate-500 mt-1")
                ui.html('<div class="icu-kpi-bar"><span style="width:100%;background:#0b2530"></span></div>')
            for tier_name, count, color, note in tier_rows:
                share = count / total * 100
                with ui.element("div").classes("icu-kpi").on(
                    "click", lambda tier_name=tier_name: set_tier_filter(tier_name)
                ):
                    ui.label(tier_name).classes("text-[11px] font-extrabold tracking-[0.14em]").style(f"color:{color}")
                    ui.label(f"{count:,}").classes("text-4xl font-black tracking-tight mt-2").style(f"color:{color}")
                    ui.label(f"{share:.1f}% · {note}").classes("text-xs text-slate-500 mt-1 leading-snug")
                    ui.html(
                        f'<div class="icu-kpi-bar"><span style="width:{share:.1f}%;background:{color}"></span></div>'
                    )

        # ---------------------------------------------------------------------
        # Active Selected Patient Banner & Action Launcher
        # ---------------------------------------------------------------------
        selected_banner = ui.card().classes("w-full icu-selected-panel p-5")

        def refresh_selected_banner():
            selected_banner.clear()
            p = selected_patient_container["patient"]
            with selected_banner:
                if p:
                    tier_color = TIER_COLORS.get(p.get("tier", "STABLE"), "#178A50")
                    with ui.row().classes("w-full items-center justify-between flex-wrap gap-4"):
                        with ui.row().classes("items-center gap-4"):
                            ui.label("REC").classes("text-[10px] font-black tracking-[0.18em] text-teal-300 border border-teal-700 px-2 py-2")
                            with ui.column().classes("gap-1"):
                                with ui.row().classes("items-center gap-2"):
                                    ui.label("SELECTED RECORD").classes("text-[11px] text-teal-300 font-extrabold tracking-[0.16em]")
                                    ui.label(f"#{p.get('id', 'N/A')}").classes("text-2xl font-black tracking-tight text-white")
                                    ui.badge(p.get("tier", "STABLE"), color="transparent").style(
                                        f"border: 1px solid {tier_color}; color: {tier_color}; background-color: {tier_color}22; font-weight: bold;"
                                    )
                                with ui.row().classes("items-center gap-3 text-[13px] text-slate-300"):
                                    ui.label(f"Age {p.get('age', 'N/A')}")
                                    ui.label("•")
                                    ui.label(f"Sex code {p.get('gender', 'N/A')}")
                                    ui.label("•")
                                    ui.label(f"APACHE IV {p.get('apache', 'N/A')}")
                                    ui.label("•")
                                    ui.label(f"New support in 24 h* {p.get('p_deterioration_pct', '—')}")

                        with ui.row().classes("items-center gap-3"):
                            ui.button(
                                "Preview",
                                on_click=lambda: open_patient_preview(selected_patient_container["patient"]),
                            ).props("outline color=white")

                            ui.button(
                                "Open assessment",
                                on_click=lambda: ui.navigate.to(
                                    f"/final_assessment?patient_id={selected_patient_container['patient'].get('id')}"
                                ),
                            ).props("unelevated color=secondary text-color=white").classes("font-bold px-5")
                            ui.button(
                                "Simulate",
                                on_click=lambda: start_simulation(selected_patient_container["patient"]),
                            ).props("flat color=white")
                else:
                    ui.label("No record selected. Choose a row in the registry below.").classes("text-sm text-slate-300")

        refresh_selected_banner()

        # ---------------------------------------------------------------------
        # Filter & Search Control Toolbar
        # ---------------------------------------------------------------------
        with ui.element("div").classes("w-full border-y border-slate-300 py-4"):
            with ui.row().classes("w-full items-center justify-between gap-4 flex-wrap"):
                # Left: Filter by Tier & Search
                with ui.row().classes("items-center gap-3 flex-wrap"):
                    ui.label("REGISTRY").classes("text-[11px] font-extrabold tracking-[0.16em] text-slate-900")
                    ui.label("Tier").classes("text-xs font-bold text-slate-500")

                    tier_select = ui.select(
                        options=["ALL"] + ALL_TIERS,
                        value="ALL",
                        on_change=lambda e: apply_filters(),
                    ).props("dense outlined options-dense").classes("w-44")

                    search_input = ui.input(
                        placeholder="Search record ID or age",
                        on_change=lambda e: apply_filters(),
                    ).props("dense outlined clearable").classes("w-64")

                # Right: Quick Random & Simulation Actions
                with ui.row().classes("items-center gap-3"):
                    ui.button(
                        "Random record",
                        on_click=lambda: select_random_patient(),
                    ).props("flat color=primary").classes("font-semibold text-xs")

                    ui.button(
                        "Simulate selected",
                        on_click=lambda: start_simulation(selected_patient_container["patient"]),
                    ).props("unelevated color=secondary text-color=white").classes("font-bold text-xs px-4")

        # ---------------------------------------------------------------------
        # Patient Registry Table
        # ---------------------------------------------------------------------
        table_container = ui.column().classes("w-full")

        def handle_patient_selection(row: Dict[str, Any]) -> None:
            """Triggered when a row or preview button is clicked."""
            selected_patient_container["patient"] = row
            refresh_selected_banner()
            open_patient_preview(row)

        def handle_patient_simulate(row: Dict[str, Any]) -> None:
            """Triggered when direct select/simulate is clicked on a table row."""
            selected_patient_container["patient"] = row
            refresh_selected_banner()
            start_simulation(row)

        with table_container:
            patient_table = PatientTable(
                records=all_records,
                on_select=handle_patient_selection,
                on_simulate=handle_patient_simulate,
            )

        def apply_filters() -> None:
            """Filters records based on selected tier and search string."""
            current_tier = tier_select.value
            query = search_input.value
            filtered = loader.get_filtered_records(tier_filter=current_tier, search_query=query)
            patient_table.update_rows(filtered)

        def select_random_patient() -> None:
            """Selects a random patient from the cohort."""
            rand_patient = loader.get_random_patient()
            selected_patient_container["patient"] = rand_patient
            refresh_selected_banner()
            ui.notify(
                f"Selected Random Patient #{rand_patient.get('id')} ({rand_patient.get('tier')})",
                type="info",
                position="top-right",
            )
            open_patient_preview(rand_patient)

        def start_simulation(patient: Optional[Dict[str, Any]]) -> None:
            """Starts patient simulation and passes patient context to Stage 2."""
            if not patient:
                ui.notify("Please select a patient first.", type="warning", position="top")
                return

            pid = patient.get("id")
            tier = patient.get("tier")
            ui.notify(
                f"Opening the synthetic simulation for record #{pid} [{tier}]. Values there are generated, not measured.",
                type="positive",
                position="top",
                close_button=True,
            )
            app.storage.user["active_patient_id"] = pid
            ui.navigate.to(f"/live_monitor?patient_id={pid}")

        # ---------------------------------------------------------------------
        # Patient Clinical Detail Modal Dialog
        # ---------------------------------------------------------------------
        preview_dialog = ui.dialog().classes("z-50")

        def open_patient_preview(patient: Dict[str, Any]) -> None:
            """Opens detailed modal preview for the selected patient."""
            if not patient:
                return

            preview_dialog.clear()
            with preview_dialog, ui.card().classes("w-[680px] max-w-[95vw] glass-card-elevated p-6 gap-4 border border-teal-100"):
                pid = patient.get("id", "Unknown")
                tier = patient.get("tier", "STABLE")
                tier_color = TIER_COLORS.get(tier, "#178A50")

                # Dialog Title Header
                with ui.row().classes("w-full justify-between items-center border-b border-teal-100/60 pb-3"):
                    with ui.row().classes("items-center gap-3"):
                        ui.label("06h").classes("text-sm font-black text-teal-700 border border-teal-700 px-1.5 py-1")
                        with ui.column().classes("gap-0"):
                            ui.label(f"Record #{pid}").classes("text-xl font-black tracking-tight text-slate-900")
                            ui.label("Recorded six-hour aggregates").classes("text-xs text-slate-500")

                    ui.badge(tier, color="transparent").style(
                        f"border: 1px solid {tier_color}; color: {tier_color}; background-color: {tier_color}22; font-weight: bold; font-size: 0.85rem; padding: 4px 10px;"
                    )

                # Patient Demographics & Scores
                with ui.row().classes("w-full grid grid-cols-2 sm:grid-cols-4 gap-3 py-2"):
                    with ui.card().classes("bg-white p-3 border border-slate-300"):
                        ui.label("AGE").classes("text-[10px] text-slate-500 font-bold")
                        ui.label(str(patient.get("age", "N/A"))).classes("text-base font-bold text-slate-900")

                    with ui.card().classes("bg-white p-3 border border-slate-300"):
                        ui.label("SEX CODE").classes("text-[10px] text-slate-500 font-bold")
                        ui.label(str(patient.get("gender", "N/A"))).classes("text-base font-bold text-slate-900")

                    with ui.card().classes("bg-white p-3 border border-slate-300"):
                        ui.label("APACHE IV").classes("text-[10px] text-slate-500 font-bold")
                        ui.label(str(patient.get("apache", "N/A"))).classes("text-base font-bold text-slate-900")

                    with ui.card().classes("bg-white p-3 border border-slate-300"):
                        ui.label("NEW SUPPORT IN 24 H (EXPLORATORY)").classes("text-[10px] text-slate-500 font-bold")
                        ui.label(patient.get("p_deterioration_pct", "N/A")).classes("text-base font-bold text-rose-600")

                # Key Bedside Physiological Markers (from features if available)
                ui.label("RECORDED EXTREMES (MAY NOT BE SIMULTANEOUS):").classes("text-xs font-bold text-slate-500 tracking-wider mt-2")
                with ui.row().classes("w-full grid grid-cols-2 sm:grid-cols-4 gap-3"):
                    # Heart Rate
                    def _fmt(v, unit, nd=0):
                        try:
                            f = float(v)
                        except (TypeError, ValueError):
                            return "N/A"
                        return "N/A" if f != f else f"{f:.{nd}f} {unit}"
                    hr_str = _fmt(patient.get("heartrate_mean", patient.get("heartrate_max")), "bpm")
                    mbp_str = _fmt(patient.get("meanbp_min"), "mmHg")
                    sao2_str = _fmt(patient.get("sao2_min"), "%")
                    lac_str = _fmt(patient.get("lactate_max"), "mmol/L", nd=1)
                    for label, value in [
                        ("Heart rate", hr_str),
                        ("Mean BP (min)", mbp_str),
                        ("SaO2 (min)", sao2_str),
                        ("Lactate (max)", lac_str),
                    ]:
                        with ui.card().classes("bg-white p-3 border border-slate-300"):
                            ui.label(label).classes("text-[11px] text-slate-500 font-bold")
                            ui.label(value).classes("text-base font-extrabold text-slate-900")

                ui.label(
                    "Extremes are recorded aggregates from the first six hours and may not "
                    "have occurred at the same moment. Missing values stay missing."
                ).classes("text-xs text-slate-500 leading-relaxed")

                with ui.row().classes("w-full justify-end items-center gap-3 pt-3 border-t border-slate-300"):
                    ui.button("Close", on_click=preview_dialog.close).props("flat color=primary")
                    ui.button(
                        "Simulate",
                        on_click=lambda: (preview_dialog.close(), start_simulation(patient)),
                    ).props("outline color=primary")
                    ui.button(
                        "Open assessment",
                        on_click=lambda: ui.navigate.to(f"/final_assessment?patient_id={pid}"),
                    ).props("unelevated color=primary text-color=white").classes("font-bold")

            preview_dialog.open()
