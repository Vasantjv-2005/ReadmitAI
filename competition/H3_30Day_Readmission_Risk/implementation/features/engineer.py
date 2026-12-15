"""Leakage-safe discharge-time feature engineering for H3."""
from __future__ import annotations

import numpy as np
import pandas as pd

from implementation.preprocessing.cleaner import (
    CATEGORICAL_COLS,
    FORBIDDEN_LEAKAGE_COLS,
    LAB_COLS,
    H3Cleaner,
)


def assert_no_leakage(columns: list[str]) -> None:
    leaked = FORBIDDEN_LEAKAGE_COLS.intersection(set(columns))
    if leaked:
        raise ValueError(f"Data leakage detected! Forbidden columns in feature matrix: {sorted(leaked)}")


def build_features(cleaned: pd.DataFrame) -> pd.DataFrame:
    feat = pd.DataFrame(index=cleaned.index)

    # 1. Utilization history (strictly prior to or at discharge)
    feat["prior_admissions_6m"] = cleaned["prior_admissions_6m"]
    feat["prior_admissions_12m"] = cleaned["prior_admissions_12m"]
    feat["prior_ed_visits_12m"] = cleaned["prior_ed_visits_12m"]
    feat["days_since_last_discharge"] = cleaned["days_since_last_discharge"]
    feat["has_prior_admission"] = (cleaned["days_since_last_discharge_missing"] == 0).astype(int)
    feat["prior_adm_ratio_6m_12m"] = np.where(
        cleaned["prior_admissions_12m"] > 0,
        cleaned["prior_admissions_6m"] / cleaned["prior_admissions_12m"].clip(lower=1),
        0.0,
    )
    feat["total_prior_utilization"] = cleaned["prior_admissions_12m"] + cleaned["prior_ed_visits_12m"]
    feat["is_frequent_utilizer"] = (
        (cleaned["prior_admissions_12m"] >= 2) | (cleaned["prior_ed_visits_12m"] >= 3)
    ).astype(int)
    feat["recent_readmit_history_30d"] = (
        (cleaned["days_since_last_discharge_missing"] == 0) & (cleaned["days_since_last_discharge"] <= 30)
    ).astype(int)

    # 2. Clinical & laboratory features + missingness
    for col in LAB_COLS:
        feat[col] = cleaned[col]
        feat[f"{col}_missing"] = cleaned[f"{col}_missing"]

    miss_cols = [f"{c}_missing" for c in LAB_COLS]
    feat["n_labs_missing"] = cleaned[miss_cols].sum(axis=1)
    feat["n_labs_ordered"] = len(LAB_COLS) - feat["n_labs_missing"]

    # Abnormal lab indicators (only flagged when lab was actually measured)
    feat["abn_low_hb"] = ((cleaned["hb_g_dl_missing"] == 0) & (cleaned["hb_g_dl"] < 10.0)).astype(int)
    feat["abn_high_creatinine"] = ((cleaned["creatinine_mg_dl_missing"] == 0) & (cleaned["creatinine_mg_dl"] > 1.5)).astype(int)
    feat["abn_low_sodium"] = ((cleaned["sodium_mmol_l_missing"] == 0) & (cleaned["sodium_mmol_l"] < 135.0)).astype(int)
    feat["abn_high_potassium"] = ((cleaned["potassium_mmol_l_missing"] == 0) & (cleaned["potassium_mmol_l"] > 5.0)).astype(int)
    feat["abn_low_albumin"] = ((cleaned["albumin_g_dl_missing"] == 0) & (cleaned["albumin_g_dl"] < 3.5)).astype(int)
    feat["abn_high_hba1c"] = ((cleaned["hba1c_pct_missing"] == 0) & (cleaned["hba1c_pct"] >= 6.5)).astype(int)
    feat["abn_wbc"] = (
        (cleaned["wbc_10e9_l_missing"] == 0)
        & ((cleaned["wbc_10e9_l"] < 4.0) | (cleaned["wbc_10e9_l"] > 11.0))
    ).astype(int)
    abn_cols = ["abn_low_hb", "abn_high_creatinine", "abn_low_sodium", "abn_high_potassium", "abn_low_albumin", "abn_high_hba1c", "abn_wbc"]
    feat["n_abnormal_labs"] = feat[abn_cols].sum(axis=1)

    # Diagnosis & procedure complexity
    feat["n_secondary_dx"] = cleaned["n_secondary_dx"]
    feat["primary_dx_known"] = cleaned["primary_dx_known"]
    feat["n_procedures"] = cleaned["_procedures"].map(
        lambda s: len([x for x in s.split(";") if x.strip()]) if s else 0
    )
    feat["length_of_stay_days"] = cleaned["length_of_stay_days"]
    feat["log_los"] = np.log1p(cleaned["length_of_stay_days"].clip(lower=0))

    # 3. Discharge & temporal features
    feat["n_discharge_medications"] = cleaned["n_discharge_medications"]
    feat["polypharmacy_5plus"] = (cleaned["n_discharge_medications"] >= 5).astype(int)
    feat["is_emergency"] = (cleaned["admission_type"] == "Emergency").astype(int)
    feat["is_lama_dama"] = cleaned["discharge_disposition"].str.contains("LAMA|DAMA", case=False, na=False).astype(int)
    feat["is_home_health"] = (cleaned["discharge_disposition"] == "Home health").astype(int)
    feat["followup_not_scheduled"] = (cleaned["followup_scheduled"] == "N").astype(int)
    feat["followup_missing"] = cleaned["followup_missing"]
    feat["discharge_dayofweek"] = cleaned["_discharge_date"].dt.day_of_week.fillna(0).astype(int)
    feat["discharge_is_weekend"] = feat["discharge_dayofweek"].isin([5, 6]).astype(int)
    feat["discharge_month"] = cleaned["_discharge_date"].dt.month.fillna(1).astype(int)

    # 4. Demographics
    feat["age"] = cleaned["age"]
    feat["age_75_plus"] = (cleaned["age"] >= 75).astype(int)
    feat["age_x_prior_adm"] = cleaned["age"] * cleaned["prior_admissions_12m"]
    feat["meds_x_sec_dx"] = cleaned["n_discharge_medications"] * cleaned["n_secondary_dx"]

    # 5. Categorical columns (to be one-hot / ordinal encoded in sklearn ColumnTransformer)
    for col in CATEGORICAL_COLS + ["primary_dx_top25"]:
        feat[col] = cleaned[col].astype(str)

    assert_no_leakage(list(feat.columns))
    return feat


class H3FeaturePipeline:
    """Fits cleaner + feature schema on train, produces aligned numeric/one-hot DataFrame."""

    def __init__(self) -> None:
        self.cleaner = H3Cleaner()
        self.feature_columns_: list[str] = []
        self.cat_cols = CATEGORICAL_COLS + ["primary_dx_top25"]

    def fit_transform(self, df: pd.DataFrame) -> pd.DataFrame:
        cleaned = self.cleaner.fit(df).transform(df)
        raw_feat = build_features(cleaned)
        encoded = pd.get_dummies(raw_feat, columns=self.cat_cols, drop_first=False, dtype=float)
        self.feature_columns_ = list(encoded.columns)
        assert_no_leakage(self.feature_columns_)
        return encoded

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        cleaned = self.cleaner.transform(df)
        raw_feat = build_features(cleaned)
        encoded = pd.get_dummies(raw_feat, columns=self.cat_cols, drop_first=False, dtype=float)
        aligned = encoded.reindex(columns=self.feature_columns_, fill_value=0.0)
        assert_no_leakage(list(aligned.columns))
        return aligned
