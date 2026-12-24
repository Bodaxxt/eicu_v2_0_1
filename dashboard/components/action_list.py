"""Review flags in priority order, each with its missing data.

This replaced a treatment plan grouped by STAT and 15-minute orders. Priority
here means how soon someone should look at a finding, not when to give
anything, and no item is hidden because another flag came first.
"""

from __future__ import annotations
from typing import TYPE_CHECKING
from nicegui import ui

if TYPE_CHECKING:
    from severity_agent.recommendations import ReviewPlan

# Urgency display metadata
_URGENCY_META: dict[str, dict] = {
    "IMMEDIATE": {
        "label": "Review first",
        "color": "#ef4444",
        "bg": "rgba(239,68,68,0.12)",
        "border": "#ef4444",
        "icon": "emergency",
        "order": 0,
    },
    "URGENT": {
        "label": "Urgent review",
        "color": "#f97316",
        "bg": "rgba(249,115,22,0.12)",
        "border": "#f97316",
        "icon": "schedule",
        "order": 1,
    },
    "MONITOR": {
        "label": "Review",
        "color": "#eab308",
        "bg": "rgba(234,179,8,0.12)",
        "border": "#eab308",
        "icon": "hourglass_bottom",
        "order": 2,
    },
    "ROUTINE": {
        "label": "Routine",
        "color": "#22c55e",
        "bg": "rgba(34,197,94,0.12)",
        "border": "#22c55e",
        "icon": "check_circle",
        "order": 3,
    },
}

_CATEGORY_ICON: dict[str, str] = {
    "FLAG": "flag",
    "INSUFFICIENT_DATA": "help_outline",
}


def render_action_list(plan: "ReviewPlan | Any | None") -> None:
    """Render the prioritized clinical action list card."""
    if hasattr(plan, "recommendations"):
        plan = plan.recommendations
    with ui.card().classes("w-full").style(
        "background: #ffffff; border: 1px solid #d5e3e6; border-radius: 12px; padding: 20px;"
    ):
        # ── Header ─────────────────────────────────────────────────────────────
        with ui.row().classes("items-center gap-3 mb-4"):
            ui.icon("assignment", size="24px").style("color: #008c95;")
            ui.label("Flags for clinician review").style(
                "color: #0b2530; font-size: 16px; font-weight: 700;"
            )
            if plan:
                n_stat = sum(1 for it in plan.items if it.urgency in ("IMMEDIATE", "URGENT"))
                if n_stat:
                    ui.badge(f"{n_stat} to review first", color="red").style(
                        "font-size: 11px; font-weight: 700;"
                    )

        if not plan:
            ui.label("No review flags available.").style(
                "color: #5a6b73; font-style: italic;"
            )
            return

        # ── Protocol banner ────────────────────────────────────────────────────
        ui.label(plan.headline).style(
            "color: #008c95; font-size: 13px; font-weight: 600; margin-bottom: 14px;"
        )

        # ── Sort actions by urgency order ──────────────────────────────────────
        sorted_items = sorted(
            plan.items,
            key=lambda it: _URGENCY_META.get(it.urgency, {"order": 99})["order"],
        )

        for item in sorted_items:
            meta = _URGENCY_META.get(item.urgency, _URGENCY_META["ROUTINE"])
            cat_icon = _CATEGORY_ICON.get(item.category, "help_outline")

            with ui.expansion(item.action_text[:90] + ("\u2026" if len(item.action_text) > 90 else "")).style(
                f"background: {meta['bg']}; border: 1px solid {meta['border']}33; "
                "border-radius: 8px; margin-bottom: 8px;"
            ).props("dense"):
                with ui.row().classes("items-center gap-2 mb-1"):
                    ui.label(meta["label"]).style(
                        f"background: {meta['color']}22; color: {meta['color']}; "
                        "padding: 2px 8px; border-radius: 20px; font-size: 11px; "
                        "font-weight: 700; letter-spacing: 0.05em;"
                    )
                    with ui.row().classes("items-center gap-1").style(
                        "background: #e6f4f5; padding: 2px 8px; "
                        "border-radius: 20px;"
                    ):
                        ui.icon(cat_icon, size="14px").style("color: #5a6b73;")
                        ui.label(item.category).style(
                            "color: #5a6b73; font-size: 11px;"
                        )

                ui.label(item.action_text).style(
                    "color: #0b2530; font-size: 13px; margin-top: 4px;"
                )

                with ui.row().classes("items-start gap-2 mt-3").style(
                    "background: #e6f4f5; padding: 8px 12px; border-radius: 6px;"
                ):
                    ui.icon("info_outline", size="14px").style(
                        "color: #008c95; margin-top: 2px; flex-shrink: 0;"
                    )
                    ui.label(item.rationale).style(
                        "color: #5a6b73; font-size: 12px; line-height: 1.5;"
                    )

                ui.label(f"Not in this data: {item.missing_data}").style(
                    "color: #5a6b73; font-size: 11px; margin-top: 6px; font-style: italic;"
                )

        # ── Contraindications / Cautions ───────────────────────────────────────
        if plan.data_limitations:
            ui.separator().style("margin: 14px 0; border-color: #d5e3e6;")
            with ui.row().classes("items-center gap-2 mb-2"):
                ui.icon("warning_amber", size="18px").style("color: #f59e0b;")
                ui.label("Limits of this data").style(
                    "color: #f59e0b; font-size: 13px; font-weight: 600;"
                )
            for caution in plan.data_limitations:
                with ui.row().classes("items-start gap-2 mb-1"):
                    ui.icon("report", size="14px").style(
                        "color: #f97316; margin-top: 2px; flex-shrink: 0;"
                    )
                    ui.label(caution).style(
                        "color: #92400e; font-size: 12px; line-height: 1.5;"
                    )
