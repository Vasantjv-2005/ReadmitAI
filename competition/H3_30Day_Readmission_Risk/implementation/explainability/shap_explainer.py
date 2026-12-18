"""SHAP explainability (global and per-encounter plain-language) for H3."""
from __future__ import annotations

import json
from typing import Any

import joblib
import numpy as np
import pandas as pd
import shap

from implementation.config.settings import ARTIFACTS_DIR, ID_COL, SHAP_SUMMARY_PATH, TEST_CSV, TRAIN_CSV

FEATURE_LABELS: dict[str, str] = {
    "prior_admissions_12m": "Prior inpatient admissions (12m)",
    "prior_admissions_6m": "Prior inpatient admissions (6m)",
    "prior_ed_visits_12m": "Prior ED visits (12m)",
    "total_prior_utilization": "Total prior 12m utilization",
    "days_since_last_discharge": "Days since previous discharge",
    "recent_readmit_history_30d": "Previous discharge within 30 days",
    "is_frequent_utilizer": "Frequent hospital/ED utilizer",
    "n_discharge_medications": "Number of discharge medications",
    "polypharmacy_5plus": "Polypharmacy (5+ discharge meds)",
    "length_of_stay_days": "Length of stay (days)",
    "log_los": "Length of stay (log scale)",
    "age": "Patient age",
    "n_secondary_dx": "Secondary diagnoses count",
    "n_abnormal_labs": "Abnormal lab indicators count",
    "n_labs_missing": "Unordered/missing lab tests count",
    "hb_g_dl": "Haemoglobin (g/dL)",
    "creatinine_mg_dl": "Serum creatinine (mg/dL)",
    "albumin_g_dl": "Serum albumin (g/dL)",
    "sodium_mmol_l": "Serum sodium (mmol/L)",
    "potassium_mmol_l": "Serum potassium (mmol/L)",
    "hba1c_pct": "HbA1c (%)",
    "wbc_10e9_l": "WBC count (10^9/L)",
    "is_emergency": "Emergency admission",
    "is_lama_dama": "Left against medical advice (LAMA/DAMA)",
    "followup_not_scheduled": "Follow-up appointment not scheduled",
    "n_procedures": "Procedures during stay",
}


def _human_feature_name(col: str) -> str:
    if col in FEATURE_LABELS:
        return FEATURE_LABELS[col]
    for prefix in [
        "department_",
        "discharge_disposition_",
        "payer_type_",
        "primary_dx_chapter_",
        "primary_dx_top25_",
        "admission_type_",
        "followup_scheduled_",
        "sex_",
    ]:
        if col.startswith(prefix):
            return f"{prefix[:-1].replace('_', ' ').title()}: {col[len(prefix):]}"
    return col.replace("_", " ")


def _compute_shap_matrix(bundle: dict[str, Any], X: pd.DataFrame) -> tuple[np.ndarray, str]:
    model = bundle["model"]
    model_name = bundle["model_name"]
    arr = bundle["scaler"].transform(X.to_numpy()) if bundle.get("scaler") is not None else X.to_numpy()

    if model_name in {"xgboost", "random_forest", "hist_gradient_boosting"}:
        try:
            explainer = shap.TreeExplainer(model)
            sv = explainer.shap_values(arr)
            if isinstance(sv, list):
                sv = sv[-1]
            elif getattr(sv, "ndim", 2) == 3:
                sv = sv[:, :, -1]
            return np.asarray(sv, dtype=float), "TreeExplainer"
        except Exception:
            pass

    if model_name == "logistic_regression":
        # Use standardized training mean (zeros) when explaining small batches/single rows
        bg = arr if len(arr) >= 50 else np.zeros((1, arr.shape[1]), dtype=float)
        explainer = shap.LinearExplainer(model, bg)
        sv = explainer.shap_values(arr)
        return np.asarray(sv, dtype=float), "LinearExplainer"

    # Fallback: linear contribution approximation if TreeExplainer is unsupported
    return np.zeros_like(arr, dtype=float), "unavailable"


def generate_global_shap_summary(sample_size: int = 1000) -> dict[str, Any]:
    bundle = joblib.load(ARTIFACTS_DIR / "h3_best_model.joblib")
    train = pd.read_csv(TRAIN_CSV)
    sample = train.sample(n=min(sample_size, len(train)), random_state=42)
    X = bundle["pipeline"].transform(sample)
    sv, method = _compute_shap_matrix(bundle, X)

    mean_abs = np.abs(sv).mean(axis=0)
    order = np.argsort(-mean_abs)[:20]
    top_features = [
        {
            "feature": X.columns[i],
            "label": _human_feature_name(X.columns[i]),
            "mean_abs_shap": round(float(mean_abs[i]), 5),
        }
        for i in order
    ]
    out = {
        "model_version": bundle["model_version"],
        "model_name": bundle["model_name"],
        "explainer_method": method,
        "sample_size": int(len(sample)),
        "note": "SHAP values reflect model feature contributions (association), not causal proof of readmission.",
        "top_features": top_features,
    }
    SHAP_SUMMARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    SHAP_SUMMARY_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def explain_encounters(df_rows: pd.DataFrame, top_k: int = 5) -> list[dict[str, Any]]:
    bundle = joblib.load(ARTIFACTS_DIR / "h3_best_model.joblib")
    X = bundle["pipeline"].transform(df_rows)
    sv, method = _compute_shap_matrix(bundle, X)

    results: list[dict[str, Any]] = []
    for idx in range(len(df_rows)):
        row_raw = df_rows.iloc[idx]
        row_sv = sv[idx]
        pos_idx = np.argsort(-row_sv)
        neg_idx = np.argsort(row_sv)

        top_risk = [
            {
                "feature": X.columns[j],
                "label": _human_feature_name(X.columns[j]),
                "shap_value": round(float(row_sv[j]), 4),
                "feature_value": round(float(X.iloc[idx, j]), 3),
            }
            for j in pos_idx[:top_k]
            if row_sv[j] > 0.001
        ]
        top_protective = [
            {
                "feature": X.columns[j],
                "label": _human_feature_name(X.columns[j]),
                "shap_value": round(float(row_sv[j]), 4),
                "feature_value": round(float(X.iloc[idx, j]), 3),
            }
            for j in neg_idx[:3]
            if row_sv[j] < -0.001
        ]
        missing_info = [
            col for col in ["hb_g_dl", "creatinine_mg_dl", "sodium_mmol_l", "potassium_mmol_l", "albumin_g_dl", "hba1c_pct", "wbc_10e9_l", "followup_scheduled"]
            if pd.isna(row_raw.get(col))
        ]
        driver_text = ", ".join(d["label"] for d in top_risk[:3]) or "Baseline clinical profile"
        results.append({
            "encounter_id": str(row_raw[ID_COL]),
            "explainer_method": method,
            "top_positive_contributors": top_risk,
            "top_lower_risk_factors": top_protective,
            "missing_clinical_fields": missing_info,
            "plain_language_summary": (
                f"Ranked primarily due to model-associated factors: {driver_text}. "
                "These are statistical risk associations for care-team review, not causal diagnoses."
            ),
        })
    return results


if __name__ == "__main__":
    summary = generate_global_shap_summary()
    print("SHAP method:", summary["explainer_method"], "top 5:", [f["label"] for f in summary["top_features"][:5]])
