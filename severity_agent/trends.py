"""Variability inside a six-hour window. Not a trend.

The inputs are minima, maxima, means and standard deviations. They show how
far a value ranged, but they carry no order, so they cannot say whether a
patient improved or worsened. Earlier versions printed a rapid-decompensation
direction from a count of extreme values; the direction is now reported as not
assessable, and the score is named for the variability it actually counts.
"""

from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
import math
import logging

logger = logging.getLogger(__name__)


@dataclass
class VariableTrend:
    """Temporal velocity and dynamic spread for a single physiological parameter."""
    variable_name: str
    min_value: Optional[float]
    max_value: Optional[float]
    mean_value: Optional[float]
    std_value: Optional[float]
    dynamic_range: Optional[float]
    status: str                         # "STABLE", "VOLATILE", "EXTREME_VALUE", "RECOVERING"
    clinical_note: str


@dataclass
class PatientTrendReport:
    """Window variability; direction is not assessable."""
    overall_direction: str              # "IMPROVING", "DETERIORATING", "STABLE", "VOLATILE"
    variability_score: float               # 0.0 (Quiescent) to 1.0 (Rapid Decompensation)
    autonomic_instability_detected: bool
    variable_trends: Dict[str, VariableTrend]
    trend_narrative: str
    clinical_flags: List[str] = field(default_factory=list)


class TrendAnalyzer:
    """Counts extreme values and variability in one aggregate window."""

    def analyze(self, vitals: Dict[str, Any]) -> PatientTrendReport:
        trends: Dict[str, VariableTrend] = {}
        flags: List[str] = []
        instability_count = 0

        # 1. Heart Rate Trend
        hr_min = self._get_f(vitals, 'heartrate_min')
        hr_max = self._get_f(vitals, 'heartrate_max')
        hr_mean = self._get_f(vitals, 'heartrate_mean')
        hr_std = self._get_f(vitals, 'heartrate_std')
        hr_range = (hr_max - hr_min) if (hr_max is not None and hr_min is not None) else None

        hr_status = "STABLE"
        hr_note = "Heart rate stable within observation window."
        if hr_std is not None and hr_std > 18.0:
            hr_status = "VOLATILE"
            range_str = f", Range {hr_range:.1f} bpm" if hr_range is not None else ""
            hr_note = f"Wide heart-rate spread (SD {hr_std:.1f} bpm{range_str})."
            flags.append(f"Wide heart-rate spread (HR SD={hr_std:.1f})")
            instability_count += 1
        elif hr_max is not None and hr_max > 130.0:
            hr_status = "EXTREME_VALUE"
            hr_note = f"High recorded heart rate ({hr_max:.0f} bpm)."

        trends['heartrate'] = VariableTrend(
            variable_name="Heart Rate",
            min_value=hr_min, max_value=hr_max, mean_value=hr_mean, std_value=hr_std,
            dynamic_range=hr_range, status=hr_status, clinical_note=hr_note
        )

        # 2. Perfusion Pressure (MAP) Trend
        map_min = self._get_f(vitals, 'meanbp_min')
        map_max = self._get_f(vitals, 'meanbp_max')
        map_mean = self._get_f(vitals, 'meanbp_mean')
        map_std = self._get_f(vitals, 'meanbp_std')
        map_range = (map_max - map_min) if (map_max is not None and map_min is not None) else None

        map_status = "STABLE"
        map_note = "Perfusion pressure adequately maintained."
        if map_min is not None and map_min < 55.0:
            map_status = "EXTREME_VALUE"
            map_note = f"Low recorded MAP (MAP {map_min:.1f} mmHg < 55 mmHg)."
            flags.append(f"Severe MAP Nadir ({map_min:.1f} mmHg)")
            instability_count += 2
        elif map_std is not None and map_std > 15.0:
            map_status = "VOLATILE"
            map_note = f"Wide MAP spread (MAP SD {map_std:.1f} mmHg)."
            flags.append(f"Wide MAP spread (MAP SD={map_std:.1f})")
            instability_count += 1

        trends['meanbp'] = VariableTrend(
            variable_name="Mean Blood Pressure",
            min_value=map_min, max_value=map_max, mean_value=map_mean, std_value=map_std,
            dynamic_range=map_range, status=map_status, clinical_note=map_note
        )

        # 3. Respiratory Mechanics Trend
        rr_min = self._get_f(vitals, 'respiration_min', 'resprate_min')
        rr_max = self._get_f(vitals, 'respiration_max', 'resprate_max')
        rr_mean = self._get_f(vitals, 'respiration_mean', 'resprate_mean')
        rr_std = self._get_f(vitals, 'respiration_std', 'resprate_std')
        rr_range = (rr_max - rr_min) if (rr_max is not None and rr_min is not None) else None

        rr_status = "STABLE"
        rr_note = "Respiratory pattern acceptable."
        if rr_max is not None and rr_max > 32.0:
            rr_status = "EXTREME_VALUE"
            rr_note = f"High recorded respiratory rate ({rr_max:.0f} breaths/min)."
            flags.append(f"High recorded respiratory rate ({rr_max:.0f} /min)")
            instability_count += 1

        trends['respiration'] = VariableTrend(
            variable_name="Respiratory Rate",
            min_value=rr_min, max_value=rr_max, mean_value=rr_mean, std_value=rr_std,
            dynamic_range=rr_range, status=rr_status, clinical_note=rr_note
        )

        # Direction cannot be recovered from window extremes.
        direction = "NOT_ASSESSABLE"
        score = 0.15 if instability_count == 0 else (0.55 if instability_count < 3 else 0.85)
        narrative = (
            f"{instability_count} variability or extreme-value signal(s) in the "
            "six-hour window. Aggregates carry no order, so whether the patient "
            "was improving or worsening cannot be determined from them."
        )

        return PatientTrendReport(
            overall_direction=direction,
            variability_score=score,
            autonomic_instability_detected=(instability_count > 0),
            variable_trends=trends,
            trend_narrative=narrative,
            clinical_flags=flags
        )

    @staticmethod
    def _get_f(vitals: Dict[str, Any], *keys: str) -> Optional[float]:
        for k in keys:
            if k in vitals:
                val = vitals[k]
                if val is not None and not (isinstance(val, float) and math.isnan(val)):
                    try:
                        return float(val)
                    except:
                        continue
        return None
