"""Reproducible H3 model training, calibration, comparison, and artifact persistence."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from implementation.config.settings import (
    ARTIFACTS_DIR,
    EVALUATION_REPORT_PATH,
    ID_COL,
    RANDOM_SEED,
    SUBMISSION_CSV_PATH,
    TARGET_COL,
    TEST_CSV,
    TRAIN_CSV,
    TRAIN_LABELS_CSV,
)
from implementation.evaluation.scorer import score_predictions
from implementation.features.engineer import H3FeaturePipeline
from implementation.validation.splits import make_patient_grouped_folds, make_temporal_split


def _build_candidates(pos_weight: float) -> dict[str, Any]:
    return {
        "logistic_regression": LogisticRegression(
            C=0.25,
            max_iter=1000,
            random_state=RANDOM_SEED,
        ),
        "random_forest": RandomForestClassifier(
            n_estimators=220,
            max_depth=12,
            min_samples_leaf=15,
            n_jobs=-1,
            random_state=RANDOM_SEED,
        ),
        "hist_gradient_boosting": HistGradientBoostingClassifier(
            learning_rate=0.05,
            max_iter=220,
            max_leaf_nodes=31,
            min_samples_leaf=40,
            l2_regularization=2.0,
            random_state=RANDOM_SEED,
        ),
        "xgboost": XGBClassifier(
            n_estimators=280,
            learning_rate=0.04,
            max_depth=4,
            min_child_weight=10,
            subsample=0.85,
            colsample_bytree=0.8,
            reg_lambda=3.0,
            scale_pos_weight=1.0,  # keep probabilities calibrated; calibration evaluated separately
            eval_metric="logloss",
            n_jobs=-1,
            random_state=RANDOM_SEED,
        ),
    }


def _fit_predict_candidate(
    name: str,
    model: Any,
    X_tr: pd.DataFrame,
    y_tr: np.ndarray,
    X_va: pd.DataFrame,
) -> np.ndarray:
    if name == "logistic_regression":
        scaler = StandardScaler()
        Xtr_s = scaler.fit_transform(X_tr.to_numpy())
        Xva_s = scaler.transform(X_va.to_numpy())
        model.fit(Xtr_s, y_tr)
        return model.predict_proba(Xva_s)[:, 1]
    model.fit(X_tr.to_numpy(), y_tr)
    return model.predict_proba(X_va.to_numpy())[:, 1]


def _oof_calibrate_sigmoid(raw_oof: np.ndarray, y: np.ndarray, folds: np.ndarray) -> np.ndarray:
    cal_oof = np.zeros_like(raw_oof)
    for f in np.unique(folds):
        tr = folds != f
        va = folds == f
        lr = LogisticRegression(C=1e6, max_iter=500)
        eps = 1e-6
        logits_tr = np.log(np.clip(raw_oof[tr], eps, 1 - eps) / (1 - np.clip(raw_oof[tr], eps, 1 - eps))).reshape(-1, 1)
        logits_va = np.log(np.clip(raw_oof[va], eps, 1 - eps) / (1 - np.clip(raw_oof[va], eps, 1 - eps))).reshape(-1, 1)
        lr.fit(logits_tr, y[tr])
        cal_oof[va] = lr.predict_proba(logits_va)[:, 1]
    return np.clip(cal_oof, 0.0, 1.0)


def _oof_calibrate_isotonic(raw_oof: np.ndarray, y: np.ndarray, folds: np.ndarray) -> np.ndarray:
    cal_oof = np.zeros_like(raw_oof)
    for f in np.unique(folds):
        tr = folds != f
        va = folds == f
        iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
        iso.fit(raw_oof[tr], y[tr])
        cal_oof[va] = iso.predict(raw_oof[va])
    return np.clip(cal_oof, 0.0, 1.0)


def run_training_and_evaluation() -> dict[str, Any]:
    train = pd.read_csv(TRAIN_CSV)
    labels = pd.read_csv(TRAIN_LABELS_CSV)
    test = pd.read_csv(TEST_CSV)

    y = train[TARGET_COL].to_numpy(dtype=int)
    folds = make_patient_grouped_folds(train, target_col=TARGET_COL, n_splits=5, seed=RANDOM_SEED)
    pos_weight = float((len(y) - y.sum()) / max(y.sum(), 1))

    # 1. Pre-compute fold-wise leakage-safe feature matrices
    fold_matrices: dict[int, tuple[pd.DataFrame, pd.DataFrame, np.ndarray, np.ndarray]] = {}
    for f in range(5):
        tr_idx = folds != f
        va_idx = folds == f
        pipe = H3FeaturePipeline()
        X_tr = pipe.fit_transform(train.loc[tr_idx])
        X_va = pipe.transform(train.loc[va_idx])
        fold_matrices[f] = (X_tr, X_va, y[tr_idx], y[va_idx])

    # 2. Evaluate all 4 candidate models across OOF + calibration variants
    comparison_rows: list[dict[str, Any]] = []
    oof_store: dict[str, np.ndarray] = {}

    for model_name in ["logistic_regression", "random_forest", "hist_gradient_boosting", "xgboost"]:
        t0 = time.perf_counter()
        raw_oof = np.zeros(len(train), dtype=float)
        for f in range(5):
            X_tr, X_va, y_tr, _ = fold_matrices[f]
            cand = _build_candidates(pos_weight)[model_name]
            raw_oof[folds == f] = _fit_predict_candidate(model_name, cand, X_tr, y_tr, X_va)
        elapsed = round(time.perf_counter() - t0, 2)

        sig_oof = _oof_calibrate_sigmoid(raw_oof, y, folds)
        iso_oof = _oof_calibrate_isotonic(raw_oof, y, folds)

        for cal_method, probs in [("raw", raw_oof), ("sigmoid", sig_oof), ("isotonic", iso_oof)]:
            sc = score_predictions(train[ID_COL], probs, labels)
            key = f"{model_name}__{cal_method}"
            oof_store[key] = probs
            comparison_rows.append({
                "model_key": key,
                "model_name": model_name,
                "calibration": cal_method,
                "train_seconds": elapsed,
                "primary_score": sc["primary_score"],
                "auc_pr": sc["auc_pr"],
                "recall_at_50": sc["recall_at_50_weekly_mean"],
                "ece_10bin": sc["ece_10bin"],
                "calibration_component": sc["calibration_component"],
                "auc_roc": sc["auc_roc_informational"],
                "brier": sc["brier_informational"],
            })

    comparison_rows.sort(key=lambda r: r["primary_score"], reverse=True)
    best = comparison_rows[0]
    best_model_name = best["model_name"]
    best_cal_method = best["calibration"]
    best_oof = oof_store[best["model_key"]]

    # 3. Temporal validation check on selected model
    tr_mask, va_mask = make_temporal_split(train, cutoff_date="2025-02-01")
    temp_pipe = H3FeaturePipeline()
    X_temp_tr = temp_pipe.fit_transform(train.loc[tr_mask])
    X_temp_va = temp_pipe.transform(train.loc[va_mask])
    temp_cand = _build_candidates(pos_weight)[best_model_name]
    temp_probs = _fit_predict_candidate(best_model_name, temp_cand, X_temp_tr, y[tr_mask], X_temp_va)
    temp_labels = labels[labels[ID_COL].isin(set(train.loc[va_mask, ID_COL]))].copy()
    temp_score = score_predictions(train.loc[va_mask, ID_COL], temp_probs, temp_labels)

    # 4. Fit final pipeline + model on all 20,044 train rows + calibrator from OOF
    full_pipe = H3FeaturePipeline()
    X_full = full_pipe.fit_transform(train)
    X_test = full_pipe.transform(test)
    final_model = _build_candidates(pos_weight)[best_model_name]
    scaler = None
    if best_model_name == "logistic_regression":
        scaler = StandardScaler()
        X_full_arr = scaler.fit_transform(X_full.to_numpy())
        X_test_arr = scaler.transform(X_test.to_numpy())
        final_model.fit(X_full_arr, y)
        raw_test = final_model.predict_proba(X_test_arr)[:, 1]
    else:
        final_model.fit(X_full.to_numpy(), y)
        raw_test = final_model.predict_proba(X_test.to_numpy())[:, 1]

    raw_best_oof = oof_store[f"{best_model_name}__raw"]
    calibrator = None
    if best_cal_method == "sigmoid":
        eps = 1e-6
        calibrator = LogisticRegression(C=1e6, max_iter=500)
        logits_oof = np.log(np.clip(raw_best_oof, eps, 1 - eps) / (1 - np.clip(raw_best_oof, eps, 1 - eps))).reshape(-1, 1)
        logits_test = np.log(np.clip(raw_test, eps, 1 - eps) / (1 - np.clip(raw_test, eps, 1 - eps))).reshape(-1, 1)
        calibrator.fit(logits_oof, y)
        final_test_probs = np.clip(calibrator.predict_proba(logits_test)[:, 1], 0.0, 1.0)
    elif best_cal_method == "isotonic":
        calibrator = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
        calibrator.fit(raw_best_oof, y)
        final_test_probs = np.clip(calibrator.predict(raw_test), 0.0, 1.0)
    else:
        final_test_probs = np.clip(raw_test, 0.0, 1.0)

    # 5. Save versioned H3 artifacts (completely separate from operational models/)
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    model_version = "h3-v1.0.0"
    artifact_path = ARTIFACTS_DIR / "h3_best_model.joblib"
    joblib.dump(
        {
            "model_version": model_version,
            "model_name": best_model_name,
            "calibration": best_cal_method,
            "pipeline": full_pipe,
            "scaler": scaler,
            "model": final_model,
            "calibrator": calibrator,
            "feature_columns": full_pipe.feature_columns_,
            "trained_at": datetime.now(timezone.utc).isoformat(),
        },
        artifact_path,
    )

    # Save OOF + Test predictions CSVs for downstream SHAP, fairness, prioritization, and submission
    oof_df = pd.DataFrame({ID_COL: train[ID_COL], "risk_score": np.round(best_oof, 6)})
    oof_df.to_csv(ARTIFACTS_DIR / "train_oof_predictions.csv", index=False)

    SUBMISSION_CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    sub_df = pd.DataFrame({ID_COL: test[ID_COL], "risk_score": np.round(final_test_probs, 6)})
    sub_df.to_csv(SUBMISSION_CSV_PATH, index=False)

    full_best_eval = score_predictions(train[ID_COL], best_oof, labels)
    report = {
        "model_version": model_version,
        "selected_model": best,
        "comparison": comparison_rows,
        "temporal_validation": {
            "cutoff_date": "2025-02-01",
            "train_rows": int(tr_mask.sum()),
            "val_rows": int(va_mask.sum()),
            "primary_score": temp_score["primary_score"],
            "auc_pr": temp_score["auc_pr"],
            "recall_at_50": temp_score["recall_at_50_weekly_mean"],
            "ece_10bin": temp_score["ece_10bin"],
        },
        "full_oof_eval": {
            "primary_score": full_best_eval["primary_score"],
            "auc_pr": full_best_eval["auc_pr"],
            "recall_at_50_weekly_mean": full_best_eval["recall_at_50_weekly_mean"],
            "ece_10bin": full_best_eval["ece_10bin"],
            "calibration_component": full_best_eval["calibration_component"],
            "auc_roc_informational": full_best_eval["auc_roc_informational"],
            "brier_informational": full_best_eval["brier_informational"],
            "subgroups": full_best_eval["subgroups"],
        },
        "n_features": len(full_pipe.feature_columns_),
        "artifact_path": str(artifact_path),
        "submission_path": str(SUBMISSION_CSV_PATH),
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    EVALUATION_REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    EVALUATION_REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_training_and_evaluation()
    print("SELECTED:", json.dumps(rep["selected_model"], indent=2))
    print("TEMPORAL:", json.dumps(rep["temporal_validation"], indent=2))
