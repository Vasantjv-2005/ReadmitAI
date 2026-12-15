"""Leakage-safe patient-grouped and temporal validation splits for H3."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold


def make_patient_grouped_folds(
    df: pd.DataFrame,
    target_col: str = "unplanned_30d",
    patient_col: str = "patient_id",
    n_splits: int = 5,
    seed: int = 42,
) -> np.ndarray:
    sgkf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    folds = np.zeros(len(df), dtype=int)
    for fold_idx, (_, val_idx) in enumerate(sgkf.split(df, df[target_col].to_numpy(), df[patient_col].to_numpy())):
        folds[val_idx] = fold_idx
    return folds


def make_temporal_split(
    df: pd.DataFrame,
    cutoff_date: str = "2025-02-01",
) -> tuple[np.ndarray, np.ndarray]:
    """Chronological split: earlier discharges for training, later discharges for validation.
    Excludes patients seen in training from the validation slice to prevent patient leakage."""
    dt = pd.to_datetime(df["discharge_date"])
    cutoff = pd.Timestamp(cutoff_date)
    train_mask = (dt < cutoff).to_numpy()
    train_patients = set(df.loc[train_mask, "patient_id"].astype(str))
    val_mask = ((dt >= cutoff) & (~df["patient_id"].astype(str).isin(train_patients))).to_numpy()
    return train_mask, val_mask
