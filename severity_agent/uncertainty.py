"""How little the model scores should be trusted, stated plainly.

The margins here are hand-set offsets. They were previously called conformal
prediction intervals with a 90 percent coverage guarantee, but there is no
calibration set, no nonconformity score and no measured coverage anywhere in
this project, so that claim is gone and the offsets are labelled for what
they are. The perturbation spread and the distance-from-cohort score are real
computations, though neither has been validated against actual error.
The probabilities themselves are Platt-calibrated in nested CV
(model_artifacts_v2/REPORT.md); these margins are not, and they describe
missingness and sensitivity rather than reliability.
"""

from dataclasses import dataclass, field
from typing import Dict, Any, List, Tuple, Optional
import math
import numpy as np
import logging

from severity_agent.config import UNCERTAINTY_CONFIG

logger = logging.getLogger(__name__)


@dataclass
class TargetUncertainty:
    """Uncertainty quantification for a single predictive target."""
    target_name: str
    point_estimate: float
    ci_lower: float                 # perturbation spread, lower
    ci_upper: float                 # perturbation spread, upper
    approx_margin_lower: float          # hand-set offset, lower
    approx_margin_upper: float          # hand-set offset, upper
    interval_width: float


@dataclass
class UncertaintyReport:
    """Comprehensive uncertainty audit for clinical decision making."""
    targets: Dict[str, TargetUncertainty]
    composite_uncertainty_score: float  # 0.0 (Extremely certain) to 1.0 (Completely uncertain)
    epistemic_score: float              # Model / data gap uncertainty (missingness + OOD)
    aleatoric_score: float              # Inherent biological noise / stochastic fluctuation
    ensemble_disagreement: float        # Variance across perturbed models / inputs
    ood_score: float                    # Distance from training distribution
    reliability_tier: str  # caution level from hand formulas; "RELIABLE" stays retired because the margins are not intervals
    clinical_advisory: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "composite_uncertainty": self.composite_uncertainty_score,
            "epistemic_uncertainty": self.epistemic_score,
            "aleatoric_uncertainty": self.aleatoric_score,
            "ensemble_disagreement": self.ensemble_disagreement,
            "ood_score": self.ood_score,
            "reliability_tier": self.reliability_tier,
            "targets": {
                name: {
                    "estimate": t.point_estimate,
                    "perturbation_spread": [t.ci_lower, t.ci_upper],
                    "approximate_margin": [t.approx_margin_lower, t.approx_margin_upper],
                    "width": t.interval_width
                }
                for name, t in self.targets.items()
            },
            "advisory": self.clinical_advisory
        }


class UncertaintyQuantifier:
    """Reports missingness, sensitivity and hand-set margins."""

    # Reference population means and standard deviations from eICU training cohort
    REFERENCE_DISTRIBUTIONS = {
        'meanbp_min': {'mean': 68.2, 'std': 14.5},
        'heartrate_mean': {'mean': 86.4, 'std': 18.2},
        'respiration_max': {'mean': 24.8, 'std': 7.1},
        'creatinine_max': {'mean': 1.45, 'std': 1.25},
        'lactate_max': {'mean': 2.35, 'std': 1.85},
        'sao2_min': {'mean': 93.8, 'std': 5.8},
        'gcs_min': {'mean': 13.8, 'std': 2.9},
        'platelets_min': {'mean': 185.0, 'std': 85.0},
    }

    # Hand-set offsets chosen by the team. NOT conformal: no calibration set,
    # no nonconformity scores, no measured coverage. Display them only as
    # approximate margins.
    APPROXIMATE_MARGINS = {
        'mortality': 0.12,
        'deterioration': 0.15,
    }

    def __init__(self, bootstrap_samples: int = 100):
        self.bootstrap_samples = bootstrap_samples

    def quantify(
        self,
        probabilities: Dict[str, float],
        vitals: Dict[str, Any],
        models: Optional[Dict[str, Any]] = None,
        missingness_pct: float = 0.0
    ) -> UncertaintyReport:
        """
        Evaluate full uncertainty profile across point probabilities and patient variables.
        """
        target_results: Dict[str, TargetUncertainty] = {}
        disagreements = []

        # 1. Target-Specific Interval Estimations
        for tgt, p_val in probabilities.items():
            clean_tgt = tgt.replace('p_', '')
            
            # Bootstrap CI estimation based on model or beta-binomial sampling
            ci_low, ci_high, pert_std = self._estimate_bootstrap_ci(p_val, clean_tgt, vitals, models)
            disagreements.append(pert_std)

            # Hand-set approximate margin; no coverage property of any kind
            offset = self.APPROXIMATE_MARGINS.get(clean_tgt, 0.15)
            conf_low = max(0.0, round(p_val - offset, 4))
            conf_high = min(1.0, round(p_val + offset, 4))
            interval_w = round(conf_high - conf_low, 4)

            target_results[clean_tgt] = TargetUncertainty(
                target_name=clean_tgt,
                point_estimate=round(p_val, 4),
                ci_lower=round(ci_low, 4),
                ci_upper=round(ci_high, 4),
                approx_margin_lower=conf_low,
                approx_margin_upper=conf_high,
                interval_width=interval_w
            )

        # 2. Out-of-Distribution (OOD) Distance Calculation
        ood_score = self._compute_ood_score(vitals)

        # 3. Heuristic uncertainty terms (hand formulas; the epistemic/aleatoric
        # names are internal shorthand, not a measured decomposition)
        # Epistemic: data missingness burden + covariate shift (OOD)
        epistemic = min(1.0, (missingness_pct / 100.0) * 0.5 + ood_score * 0.5)

        # Aleatoric: physiological entropy / variance near boundary (p near 0.5 has max biological entropy)
        entropy_terms = [
            - (p * math.log(max(1e-5, p)) + (1.0 - p) * math.log(max(1e-5, 1.0 - p))) / math.log(2.0)
            if 0.0 < p < 1.0 else 0.0
            for p in probabilities.values()
        ]
        mean_entropy = sum(entropy_terms) / max(1, len(entropy_terms))
        
        # Vital volatility also fuels aleatoric noise
        hr_std = vitals.get('heartrate_std')
        bp_std = vitals.get('meanbp_std')
        def to_f(v):
            try: return float(v) if v is not None and not math.isnan(float(v)) else 0.0
            except: return 0.0
        volatility_term = min(0.4, (to_f(hr_std) / 50.0) * 0.2 + (to_f(bp_std) / 40.0) * 0.2)
        aleatoric = min(1.0, mean_entropy * 0.6 + volatility_term)

        # 4. Composite Uncertainty Score & Reliability Tier
        ens_dis = float(np.mean(disagreements)) if disagreements else 0.05
        composite_score = round(min(1.0, epistemic * 0.45 + aleatoric * 0.35 + ens_dis * 0.20), 3)

        if composite_score >= UNCERTAINTY_CONFIG['high_uncertainty_threshold'] or ood_score > 0.7:
            tier = "HIGH_UNCERTAINTY"
            advisory = "High uncertainty: much of the record is missing or unlike the demo cohort, so the model scores carry little information here."
        elif composite_score >= UNCERTAINTY_CONFIG['moderate_uncertainty_threshold'] or epistemic > 0.4:
            tier = "CAUTION"
            advisory = "Moderate uncertainty. Margins shown are hand-set offsets, not calibrated intervals, and they carry no coverage guarantee."
        else:
            tier = "LOWER_UNCERTAINTY_HEURISTIC"
            advisory = "Lower missingness and a record similar to the demo cohort. The probabilities are calibrated on the demo cohort, but these margins are still hand-set offsets, so this is not a reliability claim."

        return UncertaintyReport(
            targets=target_results,
            composite_uncertainty_score=composite_score,
            epistemic_score=round(epistemic, 3),
            aleatoric_score=round(aleatoric, 3),
            ensemble_disagreement=round(ens_dis, 3),
            ood_score=round(ood_score, 3),
            reliability_tier=tier,
            clinical_advisory=advisory
        )

    def _estimate_bootstrap_ci(
        self,
        p_val: float,
        target: str,
        vitals: Dict[str, Any],
        models: Optional[Dict[str, Any]]
    ) -> Tuple[float, float, float]:
        """Spread of scores under 3% input perturbation, when a model is available.

        This measures sensitivity to jitter, not sampling uncertainty, and
        the analytic fallback is an assumption rather than an estimate.
        """
        if models and target in models:
            m_info = models[target]
            feat_names = m_info.get('feature_names', [])
            clf = m_info.get('model')
            if clf is not None and len(feat_names) > 0:
                def _cell(v):
                    try: return float(v)
                    except (TypeError, ValueError): return np.nan
                base_vec = np.array([_cell(vitals.get(f, np.nan)) for f in feat_names], dtype=np.float32)
                # Vectorized biological perturbation (+/- 3%) across N samples
                n_samples = min(20, self.bootstrap_samples)
                pert_matrix = np.tile(base_vec, (n_samples, 1))
                np.random.seed(42)
                noise = np.random.normal(1.0, 0.03, size=pert_matrix.shape)
                valid_mask = ~np.isnan(pert_matrix)
                pert_matrix[valid_mask] = pert_matrix[valid_mask] * noise[valid_mask]
                try:
                    preds = clf.predict_proba(pert_matrix)[:, 1]
                    if len(preds) >= 5:
                        low = float(np.percentile(preds, 2.5))
                        high = float(np.percentile(preds, 97.5))
                        std = float(np.std(preds))
                        return low, high, std
                except Exception:
                    pass

        # Analytical Dirichlet/Beta distribution fallback
        alpha = max(0.5, p_val * 20.0)
        beta_param = max(0.5, (1.0 - p_val) * 20.0)
        margin = 1.96 * math.sqrt((alpha * beta_param) / (((alpha + beta_param) ** 2) * (alpha + beta_param + 1)))
        return max(0.0, p_val - margin), min(1.0, p_val + margin), margin / 2.0

    def _compute_ood_score(self, vitals: Dict[str, Any]) -> float:
        """Univariate z-scores against hand-written reference values. Not a Mahalanobis
        distance (no covariance anywhere) and not a validated out-of-distribution score."""
        z_scores = []
        for feat, ref in self.REFERENCE_DISTRIBUTIONS.items():
            for key in [f"{feat}_mean", f"{feat}_min", f"{feat}_max", feat]:
                if key in vitals:
                    val = vitals[key]
                    if val is not None and not (isinstance(val, float) and math.isnan(val)):
                        try:
                            f_val = float(val)
                            z = abs(f_val - ref['mean']) / ref['std']
                            z_scores.append(z)
                            break
                        except:
                            pass

        if not z_scores:
            return 0.5  # High uncertainty if no reference features exist

        # Normalized average deviation: z >= 3.0 represents extreme OOD
        avg_z = sum(z_scores) / len(z_scores)
        max_z = max(z_scores)
        ood_metric = min(1.0, (avg_z / 3.0) * 0.6 + (max_z / 5.0) * 0.4)
        return float(ood_metric)
