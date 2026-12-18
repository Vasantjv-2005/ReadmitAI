"""Comprehensive tests for Zenith '26 H3 Competition pipeline, MongoDB collections, and services."""
from __future__ import annotations

import sys
from pathlib import Path
from uuid import uuid4

import pandas as pd
import pytest

COMP_ROOT = Path(__file__).resolve().parents[2] / "competition" / "H3_30Day_Readmission_Risk"
if str(COMP_ROOT) not in sys.path:
    sys.path.insert(0, str(COMP_ROOT))


def test_h3_leakage_icd10_and_submission_validation():
    from implementation.config.settings import SUBMISSION_CSV_PATH, TEST_CSV
    from implementation.features.engineer import assert_no_leakage
    from implementation.preprocessing.cleaner import normalize_icd_code
    from implementation.submission.validator import validate_submission_csv

    assert normalize_icd_code(" i50.9 ") == "I50.9"
    with pytest.raises(ValueError):
        assert_no_leakage(["age", "unplanned_30d"])
    with pytest.raises(ValueError):
        assert_no_leakage(["age", "encounter_id"])

    val = validate_submission_csv(SUBMISSION_CSV_PATH)
    assert val["valid"] is True
    assert val["rows"] == 5486
    assert val["expected_rows"] == 5486
    assert val["order_matches_sample_submission"] is True
    assert 0.0 <= val["score_min"] <= val["score_max"] <= 1.0

    test_df = pd.read_csv(TEST_CSV)
    assert len(test_df) == 5486


def test_h3_mongodb_collections_sync_weekly_and_interventions():
    from app.core.database import database
    from app.repositories.competition_h3_repository import (
        H3_EVALUATIONS_COL,
        H3_FAIRNESS_COL,
        H3_INTERVENTIONS_COL,
        H3_PREDICTIONS_COL,
        H3_PRIORITIZATION_COL,
        ensure_competition_h3_indexes,
    )
    from app.repositories.patient_repository import count_patient_records
    from app.schemas.competition_h3 import (
        H3InterventionCreateRequest,
        H3InterventionUpdateRequest,
        H3PrioritizationUpdateRequest,
    )
    from app.services.competition_h3_service import (
        create_h3_intervention_service,
        export_h3_weekly_report_csv,
        get_h3_encounter_explanation_service,
        get_h3_weekly_prioritization_service,
        get_h3_weekly_report_service,
        sync_h3_competition_data,
        update_h3_intervention_service,
        update_h3_prioritization_service,
    )

    operational_patient_count_before = count_patient_records()

    # Idempotent index creation (running twice must not raise)
    ensure_competition_h3_indexes()
    ensure_competition_h3_indexes()

    sync_res = sync_h3_competition_data(actor_id="pytest_h3")
    assert sync_res.submission_valid is True
    assert sync_res.predictions_synced == 5486
    assert sync_res.prioritization_rows_synced > 0

    # Verify all 5 approved collections exist and are populated
    cols = set(database.list_collection_names())
    for c in [
        H3_EVALUATIONS_COL,
        H3_PREDICTIONS_COL,
        H3_PRIORITIZATION_COL,
        H3_FAIRNESS_COL,
        H3_INTERVENTIONS_COL,
    ]:
        assert c in cols

    assert database[H3_PREDICTIONS_COL].count_documents({"split": "test"}) == 5486

    # Weekly Top-50 prioritization & Monday report (26 H3 weeks + any live hospital weeks)
    wk_data = get_h3_weekly_prioritization_service()
    assert len(wk_data["weeks"]) >= 26
    assert 1 <= len(wk_data["items"]) <= 50
    first_item = wk_data["items"][0]
    assert "scheduled_call_date" in first_item
    assert "call_schedule_label" in first_item

    # Verify call-schedule rules (next-day for critical/high, +2d moderate, +7d next week for low)
    from app.services.competition_h3_service import compute_call_schedule
    d_high, lbl_high, wk_high = compute_call_schedule("2026-12-15", "high")
    d_mod, lbl_mod, wk_mod = compute_call_schedule("2026-12-15", "moderate")
    d_low, lbl_low, wk_low = compute_call_schedule("2026-12-15", "low")
    assert d_high == "2026-12-16" and "Next-day" in lbl_high
    assert d_mod == "2026-12-17" and "48-hour" in lbl_mod
    assert d_low == "2026-12-22" and "Next-week" in lbl_low and wk_low != wk_high

    # SHAP explanation on-the-fly for top encounter
    exp_res = get_h3_encounter_explanation_service(first_item["encounter_id"])
    assert exp_res["explanation"]["encounter_id"] == first_item["encounter_id"]
    assert "plain_language_summary" in exp_res["explanation"]

    # Update weekly call row (re-assign & status update)
    upd_call = update_h3_prioritization_service(
        first_item["week_start"],
        first_item["encounter_id"],
        H3PrioritizationUpdateRequest(call_status="contacted", increment_attempt=True, notes="Pytest call"),
        actor_id="pytest_h3",
    )
    assert upd_call["call_status"] == "contacted"

    # Weekly Monday report & CSV export
    rep = get_h3_weekly_report_service(first_item["week_start"])
    assert rep.selected_count <= 50
    wk_str, csv_text = export_h3_weekly_report_csv(first_item["week_start"])
    assert wk_str == first_item["week_start"]
    assert "encounter_id,patient_id" in csv_text

    # Create and complete an H3 intervention, then clean up that synthetic test doc
    created_iv = create_h3_intervention_service(
        H3InterventionCreateRequest(
            encounter_id=first_item["encounter_id"],
            week_start=first_item["week_start"],
            assigned_staff="Nurse 1",
            intervention_type=f"Pytest Call {uuid4().hex[:6]}",
            priority="high",
        ),
        actor_id="pytest_h3",
    )
    updated_iv = update_h3_intervention_service(
        created_iv["intervention_id"],
        H3InterventionUpdateRequest(status="completed", attempt_count_delta=1, outcome="Reached patient"),
        actor_id="pytest_h3",
    )
    assert updated_iv["status"] == "completed"
    database[H3_INTERVENTIONS_COL].delete_one({"intervention_id": created_iv["intervention_id"]})

    # Operational patient_records MUST remain completely untouched
    assert count_patient_records() == operational_patient_count_before
