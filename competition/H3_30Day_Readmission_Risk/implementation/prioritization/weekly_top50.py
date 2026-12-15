"""Weekly Top-50 Patient Prioritization & Care-Team Allocation (2 Nurses + 1 Pharmacist)."""
from __future__ import annotations

from typing import Any

import pandas as pd

from implementation.config.settings import K_PER_WEEK
from implementation.interventions.care_gap_and_interventions import evaluate_encounter_care_gaps_and_interventions


def compute_discharge_week_start(discharge_dates: pd.Series) -> pd.Series:
    dt = pd.to_datetime(discharge_dates, errors="coerce")
    monday = dt - pd.to_timedelta(dt.dt.day_of_week, unit="D")
    return monday.dt.strftime("%Y-%m-%d")


def risk_tier_from_score(score: float) -> str:
    if score >= 0.45:
        return "critical"
    if score >= 0.25:
        return "high"
    if score >= 0.15:
        return "moderate"
    return "low"


def build_weekly_top50_call_lists(
    encounters_df: pd.DataFrame,
    predictions_df: pd.DataFrame,
    k_per_week: int = K_PER_WEEK,
) -> dict[str, list[dict[str, Any]]]:
    df = encounters_df.merge(predictions_df[["encounter_id", "risk_score"]], on="encounter_id", how="inner")
    if "discharge_week_start" not in df.columns:
        df["discharge_week_start"] = compute_discharge_week_start(df["discharge_date"])

    weekly_lists: dict[str, list[dict[str, Any]]] = {}
    for week, grp in df.groupby("discharge_week_start", sort=True):
        ranked = grp.sort_values(by=["risk_score", "encounter_id"], ascending=[False, True]).head(k_per_week)
        nurse_counts = {"Nurse 1": 0, "Nurse 2": 0}
        pharm_count = 0
        max_pharm_per_week = max(1, round(len(ranked) / 3))

        items: list[dict[str, Any]] = []
        for rank_idx, (_, row) in enumerate(ranked.iterrows(), start=1):
            score = float(row["risk_score"])
            n_meds = int(row.get("n_discharge_medications") or 0)
            cg_info = evaluate_encounter_care_gaps_and_interventions(row.to_dict())

            if n_meds >= 5 and pharm_count < max_pharm_per_week:
                assigned = "Pharmacist"
                pharm_count += 1
            else:
                assigned = "Nurse 1" if nurse_counts["Nurse 1"] <= nurse_counts["Nurse 2"] else "Nurse 2"
                nurse_counts[assigned] += 1

            items.append({
                "week_start": str(week),
                "rank": rank_idx,
                "encounter_id": str(row["encounter_id"]),
                "patient_id": str(row["patient_id"]),
                "discharge_date": str(row["discharge_date"]),
                "department": str(row.get("department") or "Unknown"),
                "primary_dx_code": str(row.get("primary_dx_code") or ""),
                "primary_dx_desc": str(row.get("primary_dx_desc") or "Not recorded"),
                "risk_score": round(score, 6),
                "risk_category": risk_tier_from_score(score),
                "n_discharge_medications": n_meds,
                "followup_scheduled": str(row.get("followup_scheduled")) if pd.notna(row.get("followup_scheduled")) else "Not recorded",
                "assigned_staff": assigned,
                "care_gaps": cg_info["care_gaps"],
                "missing_clinical_fields": cg_info["missing_clinical_fields"],
                "suggested_intervention": cg_info["primary_recommended_intervention"],
                "recommended_interventions": cg_info["recommended_interventions"],
                "call_status": "pending",
                "attempt_count": 0,
            })
        weekly_lists[str(week)] = items
    return weekly_lists
