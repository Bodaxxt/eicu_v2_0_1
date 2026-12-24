"""
ICU Guard v5.0 — High-Performance Cohort Data Loader & Caching Engine
Loads multilabel_cohort.csv, computes clinical severity tiers via SeverityAgent,
and persists cached results for millisecond UI loading.
"""

import hashlib
import json
import os
import pickle
import logging
from typing import Dict, Any, List, Optional, Union
import numpy as np
import pandas as pd

from dashboard.config import config
from dashboard.utils.constants import (
    TIER_CRITICAL,
    TIER_HIGH,
    TIER_MODERATE,
    TIER_STABLE,
    ALL_TIERS,
)

logger = logging.getLogger("icu_guard.data_loader")

# Files whose contents can change a tier. The cache had no invalidation at
# all before phase 2, so changing a threshold left the dashboard showing
# the old tiers until somebody deleted dashboard/cache/ by hand -- which
# is also how a 91%-CRITICAL screen can survive its own fix.
RULE_SOURCES = (
    "severity_agent/data_quality.py", "severity_agent/config.py",
    "severity_agent/detectors.py", "severity_agent/patterns.py",
    "severity_agent/severity.py", "severity_agent/agent.py",
    "dashboard/utils/data_loader.py", "training/predict.py", "training/common.py",
)


def cache_fingerprint() -> Dict[str, Any]:
    """What the cached tiers were computed from.

    RULES_VERSION is the human-readable part and should be bumped with any
    threshold change, but the fingerprint does not rely on anyone
    remembering: it hashes the rule sources themselves, and records the
    size and mtime of the cohort and the model bundle.
    """
    from severity_agent.data_quality import RULES_VERSION
    base = config.COHORT_CSV.parent
    h = hashlib.sha256()
    for rel in RULE_SOURCES:
        f = base / rel
        h.update(rel.encode())
        h.update(f.read_bytes() if f.exists() else b"<missing>")
    def stamp(f):
        # Content hash, not mtime: copying or unzipping the project changes
        # mtimes (zip keeps only 2-second granularity), which would throw
        # away a perfectly valid cache and force a ~1-minute recompute on
        # first launch. The files here are small (cohort ~1.3 MB), so
        # hashing them costs milliseconds.
        if not f.exists():
            return {"size": None, "sha256": None}
        data = f.read_bytes()
        return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    # Every v2 artifact, by name: the old fingerprint stamped one pickle,
    # so swapping models at a new path would have left stale tiers looking
    # current. data_loader.py and training/predict.py count as rule sources
    # for the same reason.
    artifacts = {f.name: stamp(f) for f in sorted(config.ARTIFACTS_DIR.glob("*"))
                 if f.is_file()}
    return {"rules_version": RULES_VERSION, "rules_sha256": h.hexdigest(),
            "cohort": stamp(config.COHORT_CSV), "artifacts": artifacts}


def _fingerprint_path():
    return config.CACHE_DIR / "cohort_with_tiers_cache.fingerprint.json"
logging.basicConfig(level=logging.INFO)


class DataLoader:
    """Manages cohort dataset, clinical tier calculation, and disk caching."""

    def __init__(self):
        self._df: Optional[pd.DataFrame] = None
        self._patient_map: Dict[str, Dict[str, Any]] = {}
        self._is_loaded: bool = False

    def load_cohort(self, force_recompute: bool = False) -> pd.DataFrame:
        """
        Loads the 1,706 patient cohort with precomputed clinical tiers.
        Uses cached parquet/pickle if available; otherwise computes via SeverityAgent.
        """
        if self._df is not None and not force_recompute:
            return self._df

        # 1. Disk cache, but only if it was computed by these rules from
        #    these inputs. A cache written before fingerprinting existed
        #    has no sidecar and is therefore never trusted.
        if not force_recompute:
            current = cache_fingerprint()
            try:
                saved = json.loads(_fingerprint_path().read_text())
            except Exception:
                saved = None
            if saved != current:
                if config.CACHE_PICKLE.exists() or config.CACHE_FILE.exists():
                    logger.info(
                        "Cached tiers were computed under different rules or inputs "
                        f"(saved={saved and saved.get('rules_version')}, "
                        f"current={current['rules_version']}); recomputing.")
                return self.load_cohort(force_recompute=True)
        if not force_recompute:
            if config.CACHE_PICKLE.exists():
                try:
                    logger.info(f"Loading cached cohort from: {config.CACHE_PICKLE}")
                    with open(config.CACHE_PICKLE, "rb") as f:
                        df = pickle.load(f)
                    self._process_loaded_df(df)
                    return self._df
                except Exception as pe:
                    logger.warning(f"Pickle cache load failed: {pe}. Trying parquet...")

            if config.CACHE_FILE.exists():
                try:
                    logger.info(f"Loading cached cohort from: {config.CACHE_FILE}")
                    df = pd.read_parquet(config.CACHE_FILE)
                    self._process_loaded_df(df)
                    return self._df
                except Exception as e:
                    logger.warning(f"Parquet cache load failed: {e}. Recomputing...")

        # 2. Compute Tiers from Raw Cohort CSV
        logger.info(f"Loading raw cohort from: {config.COHORT_CSV}")
        if not config.COHORT_CSV.exists():
            raise FileNotFoundError(f"Cohort CSV not found at: {config.COHORT_CSV}")

        raw_df = pd.read_csv(config.COHORT_CSV)
        logger.info(f"Cohort loaded: {raw_df.shape[0]} patients, {raw_df.shape[1]} features.")

        # Import SeverityAgent to compute deterministic clinical tiers
        from severity_agent.agent import SeverityAgent

        agent = SeverityAgent(artifacts_dir=str(config.ARTIFACTS_DIR))
        logger.info("Computing clinical severity tiers across cohort via SeverityAgent.batch_assess()...")
        
        batch_results = agent.batch_assess(raw_df, id_column="patientunitstayid")
        
        # Merge batch assessment results into DataFrame
        assess_df = pd.DataFrame(batch_results)
        
        # Merge on patientunitstayid == patient_id
        df = raw_df.copy()
        df["patient_id_str"] = df["patientunitstayid"].astype(str)
        assess_df["patient_id_str"] = assess_df["patient_id"].astype(str)
        
        merged_df = df.merge(
            assess_df[
                [
                    "patient_id_str",
                    "severity_tier",
                    "overall_score",
                    "p_mortality",
                    "p_deterioration", "mortality_status", "deterioration_status",
                    "active_red_flags_count",
                    "recommended_action",
                ]
            ],
            on="patient_id_str",
            how="left",
        )
        
        # Fallback if any missing
        merged_df["severity_tier"] = merged_df["severity_tier"].fillna("NOT ASSESSED")  # missing is not MODERATE

        # Cache to disk for instant future loads
        try:
            config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
            # Try parquet first, with pickle fallback
            try:
                # Convert active patterns or list cols if any
                merged_df.to_parquet(config.CACHE_FILE, index=False)
                logger.info(f"Saved parquet cache: {config.CACHE_FILE}")
            except Exception as pe:
                logger.warning(f"Could not save parquet ({pe}), saving pickle...")
            
            with open(config.CACHE_PICKLE, "wb") as pf:
                pickle.dump(merged_df, pf, protocol=pickle.HIGHEST_PROTOCOL)
            logger.info(f"Saved pickle cache: {config.CACHE_PICKLE}")
            _fingerprint_path().write_text(json.dumps(cache_fingerprint(), indent=2))
        except Exception as ce:
            logger.error(f"Failed to cache cohort data: {ce}")

        self._process_loaded_df(merged_df)
        return self._df

    def _process_loaded_df(self, df: pd.DataFrame) -> None:
        """Adds normalized UI presentation columns and indexes by patient ID."""
        df = df.copy()

        # Display ID
        if "patientunitstayid" in df.columns:
            df["id"] = df["patientunitstayid"].astype(str)
        elif "patient_id" in df.columns:
            df["id"] = df["patient_id"].astype(str)
        else:
            df["id"] = df.index.astype(str)

        # Standardize Age
        if "age_clean" in df.columns:
            df["age"] = df["age_clean"].apply(
                lambda v: f"{int(v)}" if pd.notna(v) and str(v) != "> 89" else str(v)
            )
        elif "age" in df.columns:
            df["age"] = df["age"].fillna("N/A").astype(str)
        else:
            df["age"] = "N/A"

        # Standardize Gender
        if "gender" in df.columns:
            df["gender"] = df["gender"].fillna("Unknown").astype(str).str.capitalize()
        else:
            df["gender"] = "Unknown"

        # Standardize APACHE IV Score
        if "apachescore" in df.columns:
            df["apache"] = df["apachescore"].apply(
                lambda v: f"{int(v)}" if pd.notna(v) and v > 0 else "N/A"
            )
        else:
            df["apache"] = "N/A"

        # Severity Tier
        if "severity_tier" in df.columns:
            df["tier"] = df["severity_tier"].astype(str)
        else:
            df["tier"] = "NOT ASSESSED"

        # Formatted Probabilities
        if "p_deterioration" in df.columns:
            # Ineligible reads as what it is. "N/A" invited the reader to
            # assume missing data; most of these patients are ventilated.
            status = df.get("deterioration_status", "")
            df["p_deterioration_pct"] = [
                f"{v * 100:.1f}%" if pd.notna(v)
                else ("not applicable — already on organ support"
                      if isinstance(s, str) and "organ support" in s
                      else "not applicable")
                for v, s in zip(df["p_deterioration"],
                                status if hasattr(status, "__iter__") and not isinstance(status, str)
                                else [""] * len(df))]
        else:
            df["p_deterioration_pct"] = "—"

        # Numeric sort keys. Sorting the formatted text put 9% above 80%.
        for col in ("p_deterioration", "p_mortality"):
            df[col + "_sort"] = (pd.to_numeric(df[col], errors="coerce") * 100.0
                                 if col in df.columns else None)
        if "p_mortality" in df.columns:
            df["p_mortality_pct"] = df["p_mortality"].apply(
                lambda v: f"{v * 100:.1f}%" if pd.notna(v) else "not applicable"
            )
        else:
            df["p_mortality_pct"] = "—"

        self._df = df

        # Index patient dictionary for O(1) instant bedside lookup
        records = df.to_dict(orient="records")
        self._patient_map = {str(r["id"]): r for r in records}
        self._is_loaded = True
        logger.info(f"Processed and indexed {len(self._patient_map)} clinical patients.")

    def get_patient(self, patient_id: Union[str, int]) -> Optional[Dict[str, Any]]:
        """Instant O(1) lookup of a patient record by ID."""
        if not self._is_loaded:
            self.load_cohort()
        return self._patient_map.get(str(patient_id))

    def get_patient_row(self, patient_id: Union[str, int]) -> Optional[Dict[str, Any]]:
        """Return the full raw feature row for a patient, suitable for SeverityAgent.full_assessment().

        This returns all cohort columns without the normalised UI columns so the
        agent receives a clean numeric feature dict.

        Args:
            patient_id: Patient identifier string or int.

        Returns:
            Dict with all raw cohort features, or ``None`` if patient not found.
        """
        if not self._is_loaded:
            self.load_cohort()
        if self._df is None:
            return None
        pid_str = str(patient_id)
        mask = self._df["id"] == pid_str
        if not mask.any():
            return None
        row = self._df[mask].iloc[0]
        return row.to_dict()

    def get_random_patient(self) -> Dict[str, Any]:
        """Returns a random patient from the cohort."""
        if not self._is_loaded:
            self.load_cohort()
        import random
        return random.choice(list(self._patient_map.values()))

    def get_summary_stats(self) -> Dict[str, Any]:
        """Computes summary statistics for header dashboard KPI cards."""
        if not self._is_loaded:
            self.load_cohort()

        tier_counts = self._df["tier"].value_counts().to_dict()
        total_patients = len(self._df)

        return {
            "total_patients": total_patients,
            "critical_count": tier_counts.get(TIER_CRITICAL, 0),
            "high_count": tier_counts.get(TIER_HIGH, 0),
            "moderate_count": tier_counts.get(TIER_MODERATE, 0),
            "stable_count": tier_counts.get(TIER_STABLE, 0),
            "critical_pct": (tier_counts.get(TIER_CRITICAL, 0) / max(total_patients, 1)) * 100,
        }

    def get_filtered_records(
        self,
        tier_filter: Optional[str] = None,
        search_query: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Filters patient records by clinical tier and search term."""
        if not self._is_loaded:
            self.load_cohort()

        filtered_df = self._df

        if tier_filter and tier_filter.upper() != "ALL":
            filtered_df = filtered_df[filtered_df["tier"] == tier_filter.upper()]

        if search_query and search_query.strip():
            query = search_query.strip().lower()
            filtered_df = filtered_df[
                filtered_df["id"].str.lower().str.contains(query)
                | filtered_df["gender"].str.lower().str.contains(query)
                | filtered_df["age"].str.lower().str.contains(query)
            ]

        return filtered_df.to_dict(orient="records")


# Global Singleton Instance
_data_loader_instance: Optional[DataLoader] = None


def get_data_loader() -> DataLoader:
    """Singleton access to DataLoader instance."""
    global _data_loader_instance
    if _data_loader_instance is None:
        _data_loader_instance = DataLoader()
    return _data_loader_instance
