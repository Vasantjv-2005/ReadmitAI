"""Reproducible Data Quality Audit for H3 30-Day Readmission Risk."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from implementation.config.settings import (
    AUDIT_REPORT_PATH,
    CLINICAL_RANGES,
    ICD10_REF_CSV,
    ID_COL,
    PATIENT_COL,
    SAMPLE_SUBMISSION_PATH,
    TARGET_COL,
    TEST_CSV,
    TRAIN_CSV,
    TRAIN_LABELS_CSV,
)


def _normalize_icd(code: Any) -> str:
    if pd.isna(code):
        return ""
    s = str(code).strip().upper().replace(" ", "")
    return re.sub(r"[^A-Z0-9.]", "", s)


def _profile_dataframe(df: pd.DataFrame) -> dict[str, Any]:
    missing_pct = {col: round(float(df[col].isna().mean() * 100.0), 3) for col in df.columns}
    dtypes = {col: str(df[col].dtype) for col in df.columns}
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    numeric_stats: dict[str, dict[str, float | None]] = {}
    for col in numeric_cols:
        s = df[col].dropna()
        if len(s) == 0:
            numeric_stats[col] = {"count": 0, "mean": None, "std": None, "min": None, "median": None, "max": None}
        else:
            numeric_stats[col] = {
                "count": int(len(s)),
                "mean": round(float(s.mean()), 4),
                "std": round(float(s.std()), 4),
                "min": round(float(s.min()), 4),
                "median": round(float(s.median()), 4),
                "max": round(float(s.max()), 4),
            }

    outlier_checks: dict[str, dict[str, int]] = {}
    for col, (lo, hi) in CLINICAL_RANGES.items():
        if col in df.columns:
            vals = pd.to_numeric(df[col], errors="coerce")
            below = int((vals < lo).sum())
            above = int((vals > hi).sum())
            if below or above:
                outlier_checks[col] = {"below_range": below, "above_range": above}

    return {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "column_names": list(df.columns),
        "dtypes": dtypes,
        "missing_pct": missing_pct,
        "duplicate_encounter_ids": int(df[ID_COL].duplicated().sum()) if ID_COL in df.columns else 0,
        "unique_patients": int(df[PATIENT_COL].nunique()) if PATIENT_COL in df.columns else 0,
        "repeat_patient_rows": int(df[PATIENT_COL].duplicated().sum()) if PATIENT_COL in df.columns else 0,
        "numeric_stats": numeric_stats,
        "clinical_range_flags": outlier_checks,
        "admit_date_min": str(df["admit_date"].min()) if "admit_date" in df.columns else None,
        "admit_date_max": str(df["admit_date"].max()) if "admit_date" in df.columns else None,
        "discharge_date_min": str(df["discharge_date"].min()) if "discharge_date" in df.columns else None,
        "discharge_date_max": str(df["discharge_date"].max()) if "discharge_date" in df.columns else None,
    }


def run_data_audit(save_path: Path = AUDIT_REPORT_PATH) -> dict[str, Any]:
    train = pd.read_csv(TRAIN_CSV)
    labels = pd.read_csv(TRAIN_LABELS_CSV)
    test = pd.read_csv(TEST_CSV)
    icd_ref = pd.read_csv(ICD10_REF_CSV)
    sample_sub = pd.read_csv(SAMPLE_SUBMISSION_PATH)

    ref_codes_dot = set(icd_ref["icd10_code"].astype(str).str.strip().str.upper())
    ref_codes_nodot = {c.replace(".", "") for c in ref_codes_dot}

    def _icd_coverage(df: pd.DataFrame) -> dict[str, Any]:
        raw = df["primary_dx_code"].astype(str).str.strip()
        norm = raw.map(_normalize_icd)
        nodot = norm.str.replace(".", "", regex=False)
        exact = int(norm.isin(ref_codes_dot).sum())
        nodot_match = int(nodot.isin(ref_codes_nodot).sum())
        prefix3 = int(nodot.str[:3].isin({c[:3] for c in ref_codes_nodot}).sum())
        return {
            "total_rows": int(len(df)),
            "exact_ref_match": exact,
            "nodot_normalized_match": nodot_match,
            "prefix3_category_match": prefix3,
            "unmatched_after_nodot": int(len(df) - nodot_match),
        }

    # Label alignment check
    merged = train[[ID_COL, TARGET_COL, "readmitted_30d", "readmission_type"]].merge(
        labels[[ID_COL, TARGET_COL, "readmitted_30d", "readmission_type", "discharge_week_start", "age_band"]],
        on=ID_COL,
        suffixes=("_train", "_labels"),
    )
    target_mismatch = int((merged[f"{TARGET_COL}_train"] != merged[f"{TARGET_COL}_labels"]).sum())

    # Patient overlap check (must be 0)
    train_pts = set(train[PATIENT_COL].astype(str))
    test_pts = set(test[PATIENT_COL].astype(str))
    patient_overlap = len(train_pts & test_pts)

    # Categorical distributions
    cat_cols = ["sex", "payer_type", "admission_type", "department", "discharge_disposition", "followup_scheduled"]
    cat_dist = {
        c: {str(k): int(v) for k, v in train[c].fillna("MISSING").value_counts().items()}
        for c in cat_cols
        if c in train.columns
    }

    report: dict[str, Any] = {
        "train_profile": _profile_dataframe(train),
        "test_profile": _profile_dataframe(test),
        "train_labels_rows": int(len(labels)),
        "icd10_reference_rows": int(len(icd_ref)),
        "sample_submission_rows": int(len(sample_sub)),
        "schema_comparison": {
            "train_only_columns": sorted(set(train.columns) - set(test.columns)),
            "test_only_columns": sorted(set(test.columns) - set(train.columns)),
            "shared_feature_columns": len(set(train.columns) & set(test.columns)),
        },
        "label_alignment": {
            "joined_rows": int(len(merged)),
            "target_mismatch_count": target_mismatch,
            "unplanned_30d_rate": round(float(train[TARGET_COL].mean()), 6),
            "unplanned_30d_positives": int(train[TARGET_COL].sum()),
            "readmitted_30d_rate": round(float(train["readmitted_30d"].mean()), 6),
            "planned_readmissions_count": int((train["readmission_type"] == "planned").sum()),
            "discharge_weeks_train": int(labels["discharge_week_start"].nunique()),
        },
        "patient_leakage_check": {
            "train_test_patient_overlap": int(patient_overlap),
        },
        "icd10_coverage": {
            "train": _icd_coverage(train),
            "test": _icd_coverage(test),
        },
        "categorical_distributions_train": cat_dist,
    }

    save_path.parent.mkdir(parents=True, exist_ok=True)
    save_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    res = run_data_audit()
    print(json.dumps({
        "train_rows": res["train_profile"]["rows"],
        "test_rows": res["test_profile"]["rows"],
        "unplanned_30d_rate": res["label_alignment"]["unplanned_30d_rate"],
        "planned_readmissions": res["label_alignment"]["planned_readmissions_count"],
        "train_test_patient_overlap": res["patient_leakage_check"]["train_test_patient_overlap"],
        "train_clinical_flags": res["train_profile"]["clinical_range_flags"],
        "test_clinical_flags": res["test_profile"]["clinical_range_flags"],
        "icd10_train": res["icd10_coverage"]["train"],
        "icd10_test": res["icd10_coverage"]["test"],
    }, indent=2))
