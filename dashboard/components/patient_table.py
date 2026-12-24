"""
ICU Guard v5.0 — Patient Table Component
Provides sortable, filterable, paginated clinical patient registry with
custom tier badges, search, and row-click clinical preview.
"""

from typing import Callable, Dict, Any, List, Optional
from nicegui import ui

from dashboard.config import config
from dashboard.utils.constants import (
    PATIENT_TABLE_COLUMNS,
    TIER_COLORS,
    TIER_CRITICAL,
    TIER_HIGH,
    TIER_MODERATE,
    TIER_STABLE,
)


class PatientTable:
    """Encapsulates the Quasar/NiceGUI QTable for 1,706 ICU cohort patients."""

    def __init__(
        self,
        records: List[Dict[str, Any]],
        on_select: Optional[Callable[[Dict[str, Any]], None]] = None,
        on_simulate: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.all_records = records
        self.filtered_records = records[:config.ROWS_PER_PAGE]
        self.on_select = on_select
        self.on_simulate = on_simulate
        self.selected_patient: Optional[Dict[str, Any]] = None

        self._build_table()

    def _build_table(self) -> None:
        """Constructs the NiceGUI table with custom Quasar scoped slots."""
        self.table = ui.table(
            columns=PATIENT_TABLE_COLUMNS,
            rows=self.filtered_records,
            row_key="id",
            pagination={"rowsPerPage": config.ROWS_PER_PAGE, "sortBy": "id", "descending": False},
        ).classes("w-full glass-card")

        # Quasar properties for the white presentation theme, hover, and responsive layout
        self.table.props("flat bordered separator=horizontal binary-state-sort dense")

        # Custom Slot: Color-Coded TIER Badge
        self.table.add_slot(
            "body-cell-tier",
            """
            <q-td :props="props">
                <span :style="{
                    backgroundColor: props.value === 'CRITICAL' ? 'rgba(230, 57, 70, 0.12)' :
                                     props.value === 'HIGH' ? 'rgba(230, 126, 34, 0.14)' :
                                     props.value === 'MODERATE' ? 'rgba(201, 138, 0, 0.14)' : 'rgba(23, 138, 80, 0.12)',
                    color: props.value === 'CRITICAL' ? '#b42332' :
                           props.value === 'HIGH' ? '#9a4a00' :
                           props.value === 'MODERATE' ? '#7a5600' : '#0f6b3c',
                    border: '1px solid ' + (props.value === 'CRITICAL' ? '#E63946' :
                                            props.value === 'HIGH' ? '#E67E22' :
                                            props.value === 'MODERATE' ? '#C98A00' : '#178A50'),
                    padding: '3px 8px',
                    borderRadius: '2px',
                    fontWeight: '700',
                    fontSize: '0.72rem',
                    letterSpacing: '0.04em',
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '4px'
                }">
                    <span :style="{
                        width: '6px',
                        height: '6px',
                        borderRadius: '50%',
                        backgroundColor: props.value === 'CRITICAL' ? '#E63946' :
                                         props.value === 'HIGH' ? '#E67E22' :
                                         props.value === 'MODERATE' ? '#C98A00' : '#178A50'
                    }"></span>
                    {{ props.value }}
                </span>
            </q-td>
            """,
        )

        # Custom Slot: Deterioration Risk Cell
        self.table.add_slot(
            "body-cell-p_deterioration",
            """
            <q-td :props="props">
                <div class="row items-center justify-center q-gutter-xs">
                    <span class="text-caption text-weight-bold"  :class="props.value > 50 ? 'text-negative' : 'text-grey-8'">
                        {{ props.row.p_deterioration_pct }}
                    </span>
                </div>
            </q-td>
            """,
        )

        # Custom Slot: Actions (Preview & Select)
        self.table.add_slot(
            "body-cell-actions",
            """
            <q-td :props="props">
                <div class="row justify-center q-gutter-xs no-wrap">
                    <q-btn size="sm" dense flat round color="teal-7" icon="visibility" @click.stop="$parent.$emit('preview', props.row)">
                        <q-tooltip>Preview recorded values</q-tooltip>
                    </q-btn>
                    <q-btn size="sm" dense flat color="primary" label="Open" icon-right="arrow_forward" @click.stop="$parent.$emit('select', props.row)">
                        <q-tooltip>Open the synthetic simulation for this record</q-tooltip>
                    </q-btn>
                </div>
            </q-td>
            """,
        )

        # Attach Event Listeners
        self.table.on("preview", self._handle_preview)
        self.table.on("select", self._handle_select)
        self.table.on("rowClick", self._handle_row_click)

    def _handle_preview(self, e) -> None:
        row = e.args if isinstance(e.args, dict) else e.args[0] if isinstance(e.args, list) and e.args else None
        if row and self.on_select:
            self.on_select(row)

    def _handle_select(self, e) -> None:
        row = e.args if isinstance(e.args, dict) else e.args[0] if isinstance(e.args, list) and e.args else None
        if row and self.on_simulate:
            self.on_simulate(row)

    def _handle_row_click(self, e) -> None:
        """Handles click anywhere on a row to trigger selection preview."""
        try:
            # Quasar rowClick passes (evt, row, index)
            if isinstance(e.args, list) and len(e.args) > 1 and isinstance(e.args[1], dict):
                row = e.args[1]
            elif isinstance(e.args, dict):
                row = e.args
            else:
                return

            if self.on_select:
                self.on_select(row)
        except Exception:
            pass

    def update_rows(self, rows: List[Dict[str, Any]]) -> None:
        """Updates the table rows reactively upon filter/search changes."""
        self.filtered_records = rows[:100]
        self.table.rows = rows[:100]
        self.table.update()
