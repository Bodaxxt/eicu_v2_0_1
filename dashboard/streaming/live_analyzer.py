"""Rule flags over synthetic frames. The models do not run here.

Earlier versions fed arbitration a hand-written formula labelled "mock
probabilities" in the code and presented on screen as live AI analysis, and
they derived trajectory from the tier alone, so an improving critical patient
was described as rapidly deteriorating. Probabilities are now absent rather
than invented, which means the tier is rules-only and the page says so, and
trajectory is computed from the synthetic series itself or reported as
insufficient history.
"""

from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
import collections

from severity_agent.detectors import (
    RespiratoryDetector,
    HemodynamicDetector,
    RenalDetector,
    NeurologicalDetector,
    SirsLactateScreen,
    HepaticDetector,
    CoagulationDetector,
    MetabolicDetector,
    EndocrineDetector,
    HematologicDetector,
    NutritionalDetector,
    OrganAssessment,
)
from severity_agent.patterns import (
    SirsPerfusionFlagPattern,
    HypoxemiaFlagPattern,
    RenalDysfunctionFlagPattern,
    MultiSystemDysfunctionPattern,
    ReducedConsciousnessRespiratoryPattern,
    NarrowPulsePressureHypotensionPattern,
    AnemiaHypotensionPattern,
    ThrombocytopeniaCoagulopathyPattern,
    ReducedConsciousnessPattern,
    HypotensionWithVasopressorPattern,
    HypoxemiaWithoutHypercapniaPattern,
    HypercapniaAcidemiaPattern,
    CombinedHepaticRenalPattern,
    SurgicalAdmissionInstabilityPattern,
    SevereAcidemiaPattern,
    HyperglycemiaAcidemiaPattern,
    PatternMatch,
)
from severity_agent.severity import SeverityEvaluator
from dashboard.streaming.data_streamer import StreamFrame
from dashboard.utils.constants import (
    TIER_CRITICAL,
    TIER_HIGH,
    TIER_MODERATE,
    TIER_STABLE,
    TIER_COLORS,
)


@dataclass
class LiveAlert:
    """Represents a time-stamped clinical alarm event."""
    id: str
    timestamp: str
    severity: str  # "CRITICAL", "WARNING", "INFO"
    color: str
    title: str
    message: str
    icon: str


@dataclass
class TrendItem:
    """Represents the velocity of change for a physiological vital sign."""
    metric: str
    direction: str  # "UP", "DOWN", "FLAT"
    arrow: str
    delta_text: str
    is_worsening: bool


@dataclass
class LiveAnalysisResult:
    """Synthesized analysis output from a single telemetry tick."""
    tick: int
    timestamp_str: str
    current_tier: str
    tier_color: str
    trajectory: str
    organ_assessments: Dict[str, OrganAssessment]
    detected_patterns: List[PatternMatch]
    new_alerts: List[LiveAlert]
    top_trends: List[TrendItem]
    vitals_history: Dict[str, List[float]]
    overall_score: float
    recommended_action: str


class LiveAnalyzer:
    """Runs rule flags over synthetic frames."""

    def __init__(self, history_len: int = 20):
        self.history_len = history_len

        # Rolling buffers for sparklines
        self.history: Dict[str, collections.deque] = {
            "hr": collections.deque(maxlen=history_len),
            "map": collections.deque(maxlen=history_len),
            "sbp": collections.deque(maxlen=history_len),
            "rr": collections.deque(maxlen=history_len),
            "temp": collections.deque(maxlen=history_len),
            "sao2": collections.deque(maxlen=history_len),
            "gcs": collections.deque(maxlen=history_len),
            "lactate": collections.deque(maxlen=history_len),
        }

        # Pre-instantiate Detectors & Patterns for instant evaluation
        self.detectors = [
            RespiratoryDetector(),
            HemodynamicDetector(),
            RenalDetector(),
            NeurologicalDetector(),
            SirsLactateScreen(),
            HepaticDetector(),
            CoagulationDetector(),
            MetabolicDetector(),
            EndocrineDetector(),
            HematologicDetector(),
            NutritionalDetector(),
        ]
        self.patterns = [
            SirsPerfusionFlagPattern(),
            HypoxemiaFlagPattern(),
            RenalDysfunctionFlagPattern(),
            MultiSystemDysfunctionPattern(),
            ReducedConsciousnessRespiratoryPattern(),
            NarrowPulsePressureHypotensionPattern(),
            AnemiaHypotensionPattern(),
            ThrombocytopeniaCoagulopathyPattern(),
            ReducedConsciousnessPattern(),
            HypotensionWithVasopressorPattern(),
            HypoxemiaWithoutHypercapniaPattern(),
            HypercapniaAcidemiaPattern(),
            CombinedHepaticRenalPattern(),
            SurgicalAdmissionInstabilityPattern(),
            SevereAcidemiaPattern(),
            HyperglycemiaAcidemiaPattern(),
        ]
        self.severity_evaluator = SeverityEvaluator()

        self._alert_counter = 0
        self._last_alert_keys = set()

    def analyze_frame(self, frame: StreamFrame) -> LiveAnalysisResult:
        """Processes a single telemetry frame and returns clinical assessment."""
        v = frame.vitals
        features = frame.full_features

        # Update rolling history
        for key in ["hr", "map", "sbp", "rr", "temp", "sao2", "gcs", "lactate"]:
            if key in v:
                self.history[key].append(v[key])

        # 1. Eleven rules over synthetic values
        organ_assessments: Dict[str, OrganAssessment] = {}
        for d in self.detectors:
            assessment = d.assess(features)
            organ_assessments[assessment.organ_name] = assessment

        # 2. Sixteen flag combinations
        matched_patterns: List[PatternMatch] = []
        for p in self.patterns:
            match = p.evaluate(organ_assessments, features)
            if match.detected:
                matched_patterns.append(match)

        # Rules only. No model runs on synthetic frames, and a hand formula
        # dressed as a probability would be worse than an honest absence.
        probabilities = {}  # no model ran; absent, never zero risk
        severity = self.severity_evaluator.evaluate(
            probabilities=probabilities,
            organ_assessments=organ_assessments,
            patterns=matched_patterns,
            vitals=features,
        )

        current_tier = severity.final_tier
        tier_color = TIER_COLORS.get(current_tier, "#178A50")

        # 4. Trajectory Assessment
        trajectory = self._determine_trajectory(current_tier, organ_assessments, matched_patterns)

        # 5. Live Alarm Generation
        new_alerts = self._generate_alerts(frame, organ_assessments, matched_patterns, current_tier)

        # 6. Trend Velocities
        top_trends = self._compute_trends()

        # Convert deques to lists for frontend
        vitals_hist = {k: list(dq) for k, dq in self.history.items()}

        return LiveAnalysisResult(
            tick=frame.tick,
            timestamp_str=frame.timestamp_str,
            current_tier=current_tier,
            tier_color=tier_color,
            trajectory=trajectory,
            organ_assessments=organ_assessments,
            detected_patterns=matched_patterns,
            new_alerts=new_alerts,
            top_trends=top_trends,
            vitals_history=vitals_hist,
            overall_score=severity.overall_score,
            recommended_action=severity.recommended_clinical_action,
        )

    def _determine_trajectory(
        self,
        tier: str,
        organs: Dict[str, OrganAssessment],
        patterns: List[PatternMatch],
    ) -> str:
        """Direction of the synthetic series, measured rather than assumed."""
        def delta(key):
            series = list(self.history[key])
            return (series[-1] - series[0]) if len(series) >= 4 else None
        moves = []
        for key, worsening_sign, threshold in (("map", -1, 4.0), ("sao2", -1, 2.0), ("hr", 1, 8.0)):
            d = delta(key)
            if d is None:
                continue
            moves.append(1 if d * worsening_sign > threshold else
                         -1 if d * worsening_sign < -threshold else 0)
        if not moves:
            return "INSUFFICIENT_HISTORY"
        score = sum(moves)
        return ("WORSENING_IN_SIMULATION" if score >= 2 else
                "IMPROVING_IN_SIMULATION" if score <= -2 else "LITTLE_CHANGE")

    def _generate_alerts(
        self,
        frame: StreamFrame,
        organs: Dict[str, OrganAssessment],
        patterns: List[PatternMatch],
        tier: str,
    ) -> List[LiveAlert]:
        """Generates real-time clinical alarms on threshold breaches or new patterns."""
        alerts: List[LiveAlert] = []
        v = frame.vitals
        ts = frame.timestamp_str

        # Threshold checks
        hr = v.get("hr", 75.0)
        mbp = v.get("map", 75.0)
        sao2 = v.get("sao2", 98.0)
        rr = v.get("rr", 16.0)
        gcs = v.get("gcs", 15.0)

        # 1. Heart Rate Alarms
        if hr > 130.0:
            alerts.append(self._make_alert(
                "hr_extreme", ts, "CRITICAL", TIER_COLORS[TIER_CRITICAL],
                "Extreme Tachycardia", f"Heart rate {hr:.0f} bpm in synthetic data", "warning"
            ))
        elif hr > 110.0:
            alerts.append(self._make_alert(
                "hr_tachy", ts, "WARNING", TIER_COLORS[TIER_HIGH],
                "High simulated heart rate", f"Heart Rate elevated at {hr:.0f} bpm", "show_chart"
            ))

        # 2. Blood Pressure / Shock
        if mbp < 60.0:
            alerts.append(self._make_alert(
                "map_shock", ts, "CRITICAL", TIER_COLORS[TIER_CRITICAL],
                "Low simulated MAP", f"MAP {mbp:.0f} mmHg in synthetic data", "local_hospital"
            ))
        elif mbp < 65.0:
            alerts.append(self._make_alert(
                "map_low", ts, "WARNING", TIER_COLORS[TIER_HIGH],
                "MAP Below Target", f"MAP {mbp:.0f} mmHg, below 65", "warning_amber"
            ))

        # 3. Hypoxemia / Respiratory
        if sao2 < 85.0:
            alerts.append(self._make_alert(
                f"sao2_crit_{frame.tick}", ts, "CRITICAL", TIER_COLORS[TIER_CRITICAL],
                "Low simulated SaO2", f"SaO2 {sao2:.0f}% in synthetic data; FiO2 unknown", "air"
            ))
        elif sao2 < 90.0:
            alerts.append(self._make_alert(
                f"sao2_low_{frame.tick}", ts, "WARNING", TIER_COLORS[TIER_HIGH],
                "Hypoxemia Alert", f"SaO2 dropped to {sao2:.0f}%", "air"
            ))

        # 4. Syndrome Pattern Alarms
        for p in patterns:
            p_key = f"pattern:{p.pattern_name}"
            if True:  # deduplication and cooldown live in AlertSystem
                rec_text = getattr(p, "clinical_recommendation", "") or (
                    p.diagnostic_criteria_met[0] if getattr(p, "diagnostic_criteria_met", None) else "Syndrome criteria met"
                )
                alerts.append(self._make_alert(
                    p_key, ts, "CRITICAL" if p.confidence == "HIGH" else "WARNING",
                    TIER_COLORS[TIER_CRITICAL] if p.confidence == "HIGH" else TIER_COLORS[TIER_HIGH],
                    f"Pattern: {p.pattern_name}",
                    f"Rule combination fired (strength {p.confidence.lower()}). Flag for review; not a diagnosis.",
                    "emergency"
                ))
                self._last_alert_keys.add(p_key)

        return alerts

    def _make_alert(self, key: str, ts: str, severity: str, color: str, title: str, msg: str, icon: str) -> LiveAlert:
        self._alert_counter += 1
        return LiveAlert(
            id=key,  # stable across ticks, by design
            timestamp=ts,
            severity=severity,
            color=color,
            title=title,
            message=msg,
            icon=icon,
        )

    def _compute_trends(self) -> List[TrendItem]:
        """Calculates direction of change for HR, MAP, and SaO2 over recent window."""
        trends: List[TrendItem] = []

        # Heart Rate
        hr_list = list(self.history["hr"])
        if len(hr_list) >= 4:
            delta = hr_list[-1] - hr_list[0]
            if abs(delta) >= 2.0:
                arrow = "↗️" if delta > 0 else "↘️"
                direction = "UP" if delta > 0 else "DOWN"
                is_worsening = (delta > 0)
                trends.append(TrendItem("Heart Rate", direction, arrow, f"{delta:+.0f} bpm", is_worsening))

        # Mean Arterial Pressure
        map_list = list(self.history["map"])
        if len(map_list) >= 4:
            delta = map_list[-1] - map_list[0]
            if abs(delta) >= 2.0:
                arrow = "↘️" if delta < 0 else "↗️"
                direction = "DOWN" if delta < 0 else "UP"
                is_worsening = (delta < 0)  # Falling MAP is worsening
                trends.append(TrendItem("Mean Arterial BP", direction, arrow, f"{delta:+.0f} mmHg", is_worsening))

        # Oxygen Saturation
        sao2_list = list(self.history["sao2"])
        if len(sao2_list) >= 4:
            delta = sao2_list[-1] - sao2_list[0]
            if abs(delta) >= 1.0:
                arrow = "↘️" if delta < 0 else "↗️"
                direction = "DOWN" if delta < 0 else "UP"
                is_worsening = (delta < 0)
                trends.append(TrendItem("SaO2 Saturation", direction, arrow, f"{delta:+.1f}%", is_worsening))

        if not trends:
            trends.append(TrendItem("Physiological Status", "FLAT", "➡️", "Stable Baseline", False))

        return trends[:3]
