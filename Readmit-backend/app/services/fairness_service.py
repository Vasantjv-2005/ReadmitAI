from pathlib import Path

import pandas as pd

from app.core.config import ROOT_DIR
from app.schemas.report import FairnessAuditGroup, FairnessAuditReport

FAIRNESS_REPORT_PATH = ROOT_DIR / "app" / "reports" / "fairness_audit.csv"

REQUIRED_FAIRNESS_COLUMNS = {
    "audited_attribute",
    "group",
    "records",
    "observed_readmission_rate",
    "average_predicted_risk",
}


def get_fairness_audit_report(
    report_path: Path = FAIRNESS_REPORT_PATH,
) -> FairnessAuditReport:
    """Load and validate the generated synthetic fairness audit CSV."""
    if not report_path.is_file():
        raise FileNotFoundError(f"Fairness audit report not found: {report_path}")

    df = pd.read_csv(report_path)
    missing = REQUIRED_FAIRNESS_COLUMNS - set(df.columns)
    if missing:
        raise ValueError(
            f"Fairness audit report missing required columns: {sorted(missing)}"
        )
    if df.empty:
        raise ValueError("Fairness audit report contains no rows.")

    groups = [
        FairnessAuditGroup(
            audited_attribute=str(row["audited_attribute"]),
            group=str(row["group"]),
            records=int(row["records"]),
            observed_readmission_rate=float(row["observed_readmission_rate"]),
            average_predicted_risk=float(row["average_predicted_risk"]),
        )
        for row in df.to_dict(orient="records")
    ]

    return FairnessAuditReport(
        synthetic_data=True,
        notice=(
            "Descriptive subgroup comparisons on synthetic data only. "
            "They do not establish clinical or real-world fairness."
        ),
        groups=groups,
    )
