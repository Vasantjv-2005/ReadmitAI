# ReadmitAI — ZENITH ’26 (HC-03 | H3) Architecture & Submission Guide

## 1. Overview
This implementation extends the existing **ReadmitAI** platform with the **ZENITH ’26 HC-03 (H3)** 30-day unplanned hospital readmission prediction, weekly Top-50 prioritization, SHAP explainability, subgroup fairness monitoring, and Monday-morning care coordination workflow—while preserving 100% of existing operational features, routes, and MongoDB collections.

## 2. Dataset & Target
- **Target:** `unplanned_30d` (planned readmissions such as scheduled chemotherapy count as `0`).
- **Train:** `data/train.csv` (20,044 rows, 2024-01-01 to 2025-06-01, 13.51% `unplanned_30d` rate, 393 planned readmissions excluded from target).
- **Test:** `data/test.csv` (5,486 rows, 2025-06-02 to 2025-11-30, 26 Monday–Sunday weeks, 0 patient overlap with train).
- **ICD-10 Reference:** `data/icd10_reference.csv` (184 codes).

## 3. Reproducible Pipeline (`competition/H3_30Day_Readmission_Risk/implementation/`)
- `data/audit.py` — Data quality profiling, missingness %, clinical range flags, ICD-10 coverage, label alignment.
- `preprocessing/cleaner.py` — Leakage-safe `H3Cleaner` (training-only median imputation, missingness indicators, clinical clipping + range flags, dotless ICD-10 normalization).
- `features/engineer.py` — Discharge-time utilization, lab abnormality, polypharmacy, temporal features, and `assert_no_leakage()`.
- `validation/splits.py` — 5-fold patient-grouped `StratifiedGroupKFold` + chronological holdout (`>= 2025-02-01`).
- `models/train_and_evaluate.py` — Compares Logistic Regression, Random Forest, HistGradientBoosting, and XGBoost with `raw`, `sigmoid`, and `isotonic` calibration using the official `evaluate.py`.
  - **Selected Model:** `logistic_regression` + `sigmoid` calibration (`h3-v1.0.0`):
    - **5-Fold Grouped CV Primary Score:** `0.532466` (`AUC-PR = 0.373413`, `Recall@50 = 0.482308`, `ECE = 0.004911`, `ROC-AUC = 0.782214`).
    - **Temporal Holdout Primary Score:** `0.548812` (`Recall@50 = 0.64789`, `ECE = 0.012778`).
- `explainability/shap_explainer.py` — Global & per-encounter SHAP (`LinearExplainer` / `TreeExplainer`) with plain-language care-team summaries.
- `fairness/fairness_audit.py` — Subgroup audit across `age_band`, `sex`, and `payer_type` with sample-size and calibration warnings.
- `prioritization/weekly_top50.py` & `interventions/care_gap_and_interventions.py` — Weekly Top-50 ranking, 2-Nurse + 1-Pharmacist allocation, CareGap flags, and human-in-the-loop intervention recommendations.
- `submission/validator.py` — Validates `submission/H3_predictions.csv` (5,486 rows, `[0, 1]`, exact order).

## 4. MongoDB Collections (Logically Isolated)
- **Reused:** `users`, `audit_events`, `model_versions` (`h3_readmission_model`).
- **Created (idempotent indexes in `app/repositories/competition_h3_repository.py`):**
  1. `competition_h3_evaluations`
  2. `competition_h3_predictions`
  3. `competition_h3_prioritization`
  4. `competition_h3_fairness_audits`
  5. `competition_h3_interventions`

## 5. Commands
```powershell
# 1. Run Data Audit
python -m implementation.data.audit

# 2. Train, Calibrate, Evaluate & Generate H3_predictions.csv
python -m implementation.models.train_and_evaluate

# 3. Run SHAP & Fairness Audits + Validate Submission
python -m implementation.explainability.shap_explainer
python -m implementation.fairness.fairness_audit
python -m implementation.submission.validator

# 4. Official Format Check
python H3_30Day_Readmission_Risk/evaluate.py --submission implementation/submission/H3_predictions.csv --truth H3_30Day_Readmission_Risk/data/train_labels.csv
```

## 6. Clinical & Responsibility Limitations
- All competition and application data are synthetic.
- Predictions reflect statistical associations, not causal proof or clinical diagnoses.
- All interventions, escalations, and medication reviews require qualified human-in-the-loop approval.
