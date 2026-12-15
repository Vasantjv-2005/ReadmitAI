"""Transparent CareGap AI and Intervention Recommendation Engine for H3."""
from __future__ import annotations

from typing import Any
import math


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and math.isnan(val):
        return True
    return str(val).strip() == ""


def evaluate_encounter_care_gaps_and_interventions(row: dict[str, Any]) -> dict[str, Any]:
    care_gaps: list[str] = []
    interventions: list[str] = []
    missing_fields: list[str] = []

    followup = str(row.get("followup_scheduled") or "").strip().upper()
    if _is_missing(row.get("followup_scheduled")):
        missing_fields.append("followup_scheduled")
        care_gaps.append("Follow-up appointment status not recorded")
        interventions.append("Appointment confirmation & scheduling assistance")
    elif followup == "N":
        care_gaps.append("Follow-up appointment not scheduled at discharge")
        interventions.append("Follow-up scheduling assistance")

    disp = str(row.get("discharge_disposition") or "")
    if "LAMA" in disp.upper() or "DAMA" in disp.upper():
        care_gaps.append("Discharged LAMA/DAMA — high coordination need")
        interventions.append("Urgent nurse follow-up call & clinician escalation review")

    n_meds = int(row.get("n_discharge_medications") or 0)
    if n_meds >= 5:
        care_gaps.append(f"Polypharmacy ({n_meds} discharge medications)")
        interventions.append("Pharmacist medication reconciliation review")

    prior_adm = int(row.get("prior_admissions_12m") or 0)
    prior_ed = int(row.get("prior_ed_visits_12m") or 0)
    if prior_adm >= 2 or prior_ed >= 2:
        care_gaps.append(f"High 12m utilization ({prior_adm} admissions, {prior_ed} ED visits)")
        interventions.append("Care coordinator escalation & discharge instruction clarification")

    for lab in ["hb_g_dl", "creatinine_mg_dl", "sodium_mmol_l", "potassium_mmol_l", "albumin_g_dl", "hba1c_pct", "wbc_10e9_l"]:
        if _is_missing(row.get(lab)):
            missing_fields.append(lab)

    if len(missing_fields) >= 4:
        care_gaps.append(f"Multiple discharge lab values not recorded ({len(missing_fields)})")

    if not interventions:
        interventions.append("Standard 48-hour nurse follow-up phone call")

    return {
        "care_gaps": care_gaps,
        "missing_clinical_fields": missing_fields,
        "recommended_interventions": interventions,
        "primary_recommended_intervention": interventions[0],
        "human_review_required": True,
    }
