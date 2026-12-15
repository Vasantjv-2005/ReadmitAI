"""Central configuration for Zenith '26 H3 30-Day Unplanned Readmission Risk."""
from __future__ import annotations

from pathlib import Path

IMPLEMENTATION_DIR = Path(__file__).resolve().parents[1]
_BASE_DIR = IMPLEMENTATION_DIR.parent
COMPETITION_PACK_DIR = (
    _BASE_DIR / "H3_30Day_Readmission_Risk"
    if (_BASE_DIR / "H3_30Day_Readmission_Risk" / "data").exists()
    else _BASE_DIR
)
DATA_DIR = COMPETITION_PACK_DIR / "data"
OFFICIAL_EVALUATE_PATH = COMPETITION_PACK_DIR / "evaluate.py"
OFFICIAL_BASELINE_PATH = COMPETITION_PACK_DIR / "baseline" / "baseline.py"
SAMPLE_SUBMISSION_PATH = COMPETITION_PACK_DIR / "sample_submission.csv"

TRAIN_CSV = DATA_DIR / "train.csv"
TRAIN_LABELS_CSV = DATA_DIR / "train_labels.csv"
TEST_CSV = DATA_DIR / "test.csv"
ICD10_REF_CSV = DATA_DIR / "icd10_reference.csv"

ARTIFACTS_DIR = IMPLEMENTATION_DIR / "models" / "artifacts"
AUDIT_REPORT_PATH = IMPLEMENTATION_DIR / "data" / "audit_report.json"
EVALUATION_REPORT_PATH = IMPLEMENTATION_DIR / "evaluation" / "evaluation_report.json"
FAIRNESS_REPORT_PATH = IMPLEMENTATION_DIR / "fairness" / "fairness_report.json"
SHAP_SUMMARY_PATH = IMPLEMENTATION_DIR / "explainability" / "shap_summary.json"
SUBMISSION_CSV_PATH = IMPLEMENTATION_DIR / "submission" / "H3_predictions.csv"

TARGET_COL = "unplanned_30d"
ID_COL = "encounter_id"
PATIENT_COL = "patient_id"
RANDOM_SEED = 42
K_PER_WEEK = 50
N_ECE_BINS = 10
ECE_CAP = 0.10
W_AP = 0.4
W_RECALL = 0.4
W_CAL = 0.2

CLINICAL_RANGES = {
    "age": (18.0, 110.0),
    "length_of_stay_days": (1.0, 365.0),
    "prior_admissions_6m": (0.0, 50.0),
    "prior_admissions_12m": (0.0, 100.0),
    "prior_ed_visits_12m": (0.0, 100.0),
    "days_since_last_discharge": (0.0, 3650.0),
    "n_discharge_medications": (0.0, 50.0),
    "n_secondary_dx": (0.0, 50.0),
    "hb_g_dl": (2.0, 25.0),
    "creatinine_mg_dl": (0.1, 25.0),
    "sodium_mmol_l": (100.0, 180.0),
    "potassium_mmol_l": (1.5, 9.0),
    "albumin_g_dl": (0.5, 7.0),
    "hba1c_pct": (3.0, 20.0),
    "wbc_10e9_l": (0.2, 200.0),
}
