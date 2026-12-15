#!/usr/bin/env python3
"""H3 baseline: plain logistic regression on a handful of numeric columns.

Deliberately simple (numpy + pandas only, no scikit-learn needed):
  * 9 numeric features, missing values filled with the training median
  * target = unplanned_30d (planned readmissions are NOT the target)
  * honest out-of-fold predictions for every train row (5 folds grouped by patient_id)
  * final model refit on all of train -> predictions for every row of data/test.csv

Run from the package root:
    python baseline/baseline.py
Outputs:
    baseline/train_oof_predictions.csv   -> score it with:  python evaluate.py --submission baseline/train_oof_predictions.csv --truth data/train_labels.csv
    submission/H3_predictions.csv        -> the file you would upload (inside teamID_H3.zip)
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FEATURES = ["age", "length_of_stay_days", "prior_admissions_6m", "prior_admissions_12m", "prior_ed_visits_12m",
            "n_discharge_medications", "n_secondary_dx", "hb_g_dl", "albumin_g_dl"]
TARGET = "unplanned_30d"
N_FOLDS = 5
FOLD_RANDOM_STATE = 7


def fit_logreg(X: np.ndarray, y: np.ndarray, l2: float = 1.0, iters: int = 50) -> np.ndarray:
    """L2-regularised logistic regression by Newton-Raphson (IRLS). Returns weights incl. intercept."""
    Xb = np.c_[np.ones(len(X)), X]
    w = np.zeros(Xb.shape[1])
    reg = np.eye(Xb.shape[1]) * l2
    reg[0, 0] = 0.0  # do not penalise the intercept
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(Xb @ w)))
        g = Xb.T @ (p - y) + reg @ w
        H = (Xb * (p * (1 - p))[:, None]).T @ Xb + reg
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def predict(w: np.ndarray, X: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-(np.c_[np.ones(len(X)), X] @ w)))


class Model:
    def fit(self, df: pd.DataFrame) -> "Model":
        X = df[FEATURES].astype(float)
        self.med = X.median()
        X = X.fillna(self.med)
        self.mu, self.sd = X.mean(), X.std().replace(0, 1)
        self.w = fit_logreg(((X - self.mu) / self.sd).to_numpy(), df[TARGET].to_numpy().astype(float))
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        X = df[FEATURES].astype(float).fillna(self.med)
        return predict(self.w, ((X - self.mu) / self.sd).to_numpy())


def main() -> None:
    train = pd.read_csv(ROOT / "data" / "train.csv")
    test = pd.read_csv(ROOT / "data" / "test.csv")
    # 1) out-of-fold predictions on train (grouped by patient so a patient is never in train and validation)
    rng = np.random.default_rng(FOLD_RANDOM_STATE)
    pids = train["patient_id"].unique()
    fold_of = dict(zip(pids, rng.integers(0, N_FOLDS, size=len(pids))))
    folds = train["patient_id"].map(fold_of).to_numpy()
    oof = np.zeros(len(train))
    for f in range(N_FOLDS):
        m = Model().fit(train[folds != f])
        oof[folds == f] = m.predict(train[folds == f])
    pd.DataFrame({"encounter_id": train["encounter_id"], "risk_score": np.round(oof, 6)}).to_csv(
        ROOT / "baseline" / "train_oof_predictions.csv", index=False)
    # 2) refit on all train, predict test
    model = Model().fit(train)
    os.makedirs(ROOT / "submission", exist_ok=True)
    pd.DataFrame({"encounter_id": test["encounter_id"], "risk_score": np.round(model.predict(test), 6)}).to_csv(
        ROOT / "submission" / "H3_predictions.csv", index=False)
    print("Baseline coefficients (standardised features):")
    for name, coef in zip(["intercept"] + FEATURES, model.w):
        print(f"  {name:<26}{coef:+.3f}")
    print(f"Wrote baseline/train_oof_predictions.csv ({len(train)} rows) and "
          f"submission/H3_predictions.csv ({len(test)} rows).")
    print("Next: python evaluate.py --submission baseline/train_oof_predictions.csv --truth data/train_labels.csv")


if __name__ == "__main__":
    main()
