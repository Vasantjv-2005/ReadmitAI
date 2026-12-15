"""Submission validator for H3_predictions.csv against test.csv & sample_submission.csv."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from implementation.config.settings import ID_COL, SAMPLE_SUBMISSION_PATH, SUBMISSION_CSV_PATH, TEST_CSV


def validate_submission_csv(csv_path=SUBMISSION_CSV_PATH) -> dict[str, Any]:
    test = pd.read_csv(TEST_CSV, dtype={ID_COL: str})
    sample = pd.read_csv(SAMPLE_SUBMISSION_PATH, dtype={ID_COL: str})
    sub = pd.read_csv(csv_path, dtype={ID_COL: str})

    errors: list[str] = []
    if list(sub.columns[:2]) != [ID_COL, "risk_score"]:
        errors.append(f"Expected columns ['{ID_COL}', 'risk_score'], got {list(sub.columns)}")
    if len(sub) != len(test):
        errors.append(f"Expected {len(test)} rows, got {len(sub)}")
    if sub[ID_COL].duplicated().any():
        errors.append(f"Found {int(sub[ID_COL].duplicated().sum())} duplicate encounter_ids")

    test_ids = set(test[ID_COL].str.strip().str.upper())
    sub_ids = set(sub[ID_COL].str.strip().str.upper())
    if test_ids != sub_ids:
        errors.append(f"ID mismatch: missing={len(test_ids - sub_ids)}, extra={len(sub_ids - test_ids)}")

    scores = pd.to_numeric(sub["risk_score"], errors="coerce")
    if scores.isna().any() or not np.isfinite(scores).all():
        errors.append("Non-numeric, NaN, or infinite risk_score values found")
    if ((scores < 0.0) | (scores > 1.0)).any():
        errors.append("risk_score values outside [0, 1] found")

    order_matches_sample = list(sub[ID_COL].str.strip()) == list(sample[ID_COL].str.strip())
    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "rows": int(len(sub)),
        "expected_rows": int(len(test)),
        "order_matches_sample_submission": order_matches_sample,
        "score_min": round(float(scores.min()), 6),
        "score_mean": round(float(scores.mean()), 6),
        "score_max": round(float(scores.max()), 6),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(validate_submission_csv(), indent=2))
