"""Leakage-safe preprocessing and ICD-10 normalization for H3."""
from __future__ import annotations

import re
from typing import Any

import numpy as np
import pandas as pd

from implementation.config.settings import CLINICAL_RANGES, ICD10_REF_CSV

LAB_COLS = [
    "hb_g_dl",
    "creatinine_mg_dl",
    "sodium_mmol_l",
    "potassium_mmol_l",
    "albumin_g_dl",
    "hba1c_pct",
    "wbc_10e9_l",
]

NUMERIC_BASE_COLS = [
    "age",
    "length_of_stay_days",
    "prior_admissions_6m",
    "prior_admissions_12m",
    "prior_ed_visits_12m",
    "days_since_last_discharge",
    "n_discharge_medications",
    "n_secondary_dx",
] + LAB_COLS

CATEGORICAL_COLS = [
    "sex",
    "payer_type",
    "admission_type",
    "department",
    "discharge_disposition",
    "followup_scheduled",
    "primary_dx_chapter",
]

FORBIDDEN_LEAKAGE_COLS = {
    "encounter_id",
    "patient_id",
    "admit_date",
    "discharge_date",
    "readmitted_30d",
    "readmission_type",
    "unplanned_30d",
    "discharge_week_start",
}


def normalize_icd_code(val: Any) -> str:
    if pd.isna(val):
        return "UNKNOWN"
    s = str(val).strip().upper().replace(" ", "")
    s = re.sub(r"[^A-Z0-9.]", "", s)
    return s or "UNKNOWN"


def load_icd10_lookup() -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    ref = pd.read_csv(ICD10_REF_CSV)
    nodot_to_std: dict[str, str] = {}
    std_to_chapter: dict[str, str] = {}
    prefix3_to_chapter: dict[str, str] = {}
    for _, row in ref.iterrows():
        std = normalize_icd_code(row["icd10_code"])
        chap = str(row["chapter"]).strip()
        nodot = std.replace(".", "")
        nodot_to_std[nodot] = std
        std_to_chapter[std] = chap
        if len(nodot) >= 3:
            prefix3_to_chapter.setdefault(nodot[:3], chap)
    return nodot_to_std, std_to_chapter, prefix3_to_chapter


class H3Cleaner:
    """Fits medians and ICD-10 lookup on training data only; transforms train/val/test consistently."""

    def __init__(self) -> None:
        self.medians: dict[str, float] = {}
        self.nodot_to_std, self.std_to_chapter, self.prefix3_to_chapter = load_icd10_lookup()
        self.top_dx_codes: list[str] = []

    def _clean_base(self, df: pd.DataFrame) -> pd.DataFrame:
        out = pd.DataFrame(index=df.index)

        # ICD-10 normalization (preserving raw traceability outside feature matrix)
        raw_dx = df["primary_dx_code"].map(normalize_icd_code)
        nodot = raw_dx.str.replace(".", "", regex=False)
        mapped_std = nodot.map(lambda c: self.nodot_to_std.get(c, c))
        out["primary_dx_std"] = mapped_std
        out["primary_dx_prefix3"] = nodot.str[:3].replace("", "UNK")
        out["primary_dx_known"] = nodot.isin(self.nodot_to_std).astype(int)
        out["primary_dx_chapter"] = mapped_std.map(
            lambda c: self.std_to_chapter.get(
                c, self.prefix3_to_chapter.get(c.replace(".", "")[:3], "Other / Unmapped")
            )
        )

        # Missingness indicators BEFORE imputation
        for col in LAB_COLS + ["days_since_last_discharge"]:
            out[f"{col}_missing"] = df[col].isna().astype(int)

        out["followup_missing"] = df["followup_scheduled"].isna().astype(int)
        out["primary_dx_desc_missing"] = df["primary_dx_desc"].isna().astype(int)

        # Numeric parsing, clinical range flags, and clipping
        for col in NUMERIC_BASE_COLS:
            vals = pd.to_numeric(df[col], errors="coerce")
            if col in CLINICAL_RANGES:
                lo, hi = CLINICAL_RANGES[col]
                out[f"{col}_out_of_range"] = ((vals < lo) | (vals > hi)).fillna(False).astype(int)
                vals = vals.clip(lower=lo, upper=hi)
            out[col] = vals

        # Categoricals
        out["sex"] = df["sex"].fillna("UNKNOWN").astype(str).str.strip()
        out["payer_type"] = df["payer_type"].fillna("UNKNOWN").astype(str).str.strip()
        out["admission_type"] = df["admission_type"].fillna("UNKNOWN").astype(str).str.strip()
        out["department"] = df["department"].fillna("UNKNOWN").astype(str).str.strip()
        out["discharge_disposition"] = df["discharge_disposition"].fillna("UNKNOWN").astype(str).str.strip()
        out["followup_scheduled"] = df["followup_scheduled"].fillna("MISSING").astype(str).str.strip().str.upper()

        # Raw columns needed by feature engineer (dates / secondary_dx / procedures)
        out["_admit_date"] = pd.to_datetime(df["admit_date"], errors="coerce")
        out["_discharge_date"] = pd.to_datetime(df["discharge_date"], errors="coerce")
        out["_secondary_dx_codes"] = df["secondary_dx_codes"].fillna("").astype(str)
        out["_procedures"] = df["procedures"].fillna("").astype(str)
        return out

    def fit(self, df: pd.DataFrame) -> "H3Cleaner":
        cleaned = self._clean_base(df)
        for col in NUMERIC_BASE_COLS:
            med = float(cleaned[col].median()) if cleaned[col].notna().any() else 0.0
            self.medians[col] = med
        self.top_dx_codes = cleaned["primary_dx_prefix3"].value_counts().head(25).index.tolist()
        return self

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        cleaned = self._clean_base(df)
        for col, med in self.medians.items():
            cleaned[col] = cleaned[col].fillna(med)
        cleaned["primary_dx_top25"] = cleaned["primary_dx_prefix3"].where(
            cleaned["primary_dx_prefix3"].isin(self.top_dx_codes), "OTHER"
        )
        return cleaned
