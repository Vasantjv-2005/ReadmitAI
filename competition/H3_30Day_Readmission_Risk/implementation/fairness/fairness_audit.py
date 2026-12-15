"""Subgroup Fairness Audit across age_band, sex, and payer_type for H3."""
from __future__ import annotations

import json
from typing import Any

import pandas as pd

from implementation.config.settings import ARTIFACTS_DIR, FAIRNESS_REPORT_PATH, ID_COL, TRAIN_LABELS_CSV
from implementation.evaluation.scorer import score_predictions


def run_fairness_audit() -> dict[str, Any]:
    labels = pd.read_csv(TRAIN_LABELS_CSV)
    oof = pd.read_csv(ARTIFACTS_DIR / "train_oof_predictions.csv")
    sc = score_predictions(oof[ID_COL], oof["risk_score"], labels)

    warnings: list[str] = []
    annotated_subgroups: dict[str, dict[str, Any]] = {}

    for group_col, groups in sc["subgroups"].items():
        annotated_subgroups[group_col] = {}
        recalls = [v["recall_at_50_pooled"] for v in groups.values() if v.get("recall_at_50_pooled") is not None]
        max_rec = max(recalls) if recalls else 0.0
        min_rec = min(recalls) if recalls else 0.0
        if recalls and (max_rec - min_rec) > 0.15:
            warnings.append(
                f"Subgroup '{group_col}' shows a {round((max_rec - min_rec) * 100, 1)} pp gap in pooled Recall@50 across groups."
            )

        for lv, metrics in groups.items():
            small_sample = metrics["n"] < 200 or metrics["n_unplanned"] < 15
            cal_gap = abs(metrics["mean_predicted"] - metrics["observed_rate"])
            if small_sample:
                warnings.append(f"Small sample size for {group_col}={lv} (n={metrics['n']}, positives={metrics['n_unplanned']}).")
            if cal_gap > 0.03:
                warnings.append(f"Calibration gap > 3pp for {group_col}={lv} (pred={metrics['mean_predicted']}, obs={metrics['observed_rate']}).")
            annotated_subgroups[group_col][lv] = {
                **metrics,
                "sample_size_warning": small_sample,
                "calibration_gap": round(cal_gap, 4),
            }

    report = {
        "primary_score": sc["primary_score"],
        "subgroups": annotated_subgroups,
        "warnings": warnings,
        "responsibility_statement": (
            "Demographic and payer attributes are audited transparently and must never be used to deny care. "
            "Predictions are not post-hoc forced to equal rates."
        ),
    }
    FAIRNESS_REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    FAIRNESS_REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_fairness_audit()
    print("Fairness warnings:", len(rep["warnings"]))
