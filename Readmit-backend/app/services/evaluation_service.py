from pathlib import Path

import pandas as pd

from app.core.config import ROOT_DIR
from app.schemas.report import ModelEvaluationReport

EVALUATION_REPORT_PATH = ROOT_DIR / "app" / "reports" / "model_evaluation.csv"

REQUIRED_EVALUATION_COLUMNS = {
    "test_records",
    "synthetic_positive_rate",
    "average_precision",
    "roc_auc",
    "brier_score",
    "recall_at_0_5_threshold",
    "threshold",
    "data_type",
    "notice",
}


def get_model_evaluation_report(
    report_path: Path = EVALUATION_REPORT_PATH,
) -> ModelEvaluationReport:
    """Load and validate the generated synthetic model evaluation CSV."""
    if not report_path.is_file():
        raise FileNotFoundError(f"Evaluation report not found: {report_path}")

    df = pd.read_csv(report_path)
    missing = REQUIRED_EVALUATION_COLUMNS - set(df.columns)
    if missing:
        raise ValueError(
            f"Evaluation report missing required columns: {sorted(missing)}"
        )
    if df.empty:
        raise ValueError("Evaluation report contains no rows.")

    row = df.iloc[0].to_dict()
    return ModelEvaluationReport(
        test_records=int(row["test_records"]),
        synthetic_positive_rate=float(row["synthetic_positive_rate"]),
        average_precision=float(row["average_precision"]),
        roc_auc=float(row["roc_auc"]),
        brier_score=float(row["brier_score"]),
        recall_at_0_5_threshold=float(row["recall_at_0_5_threshold"]),
        threshold=float(row["threshold"]),
        data_type=str(row["data_type"]),
        notice=str(row["notice"]),
    )
