from datetime import datetime, timezone
from uuid import uuid4

from app.core.database import database, ensure_all_indexes
from app.repositories.audit_repository import list_audit_events
from app.repositories.intervention_repository import delete_intervention
from app.repositories.patient_repository import (
    count_patient_records,
    create_patient_record,
    get_patient_record,
)
from app.schemas.intervention import InterventionCreate, InterventionUpdate
from app.services.intervention_service import (
    create_patient_intervention,
    get_patient_interventions,
    update_patient_intervention,
)
from app.services.prioritization_service import build_call_list


def test_collections_and_indexes_exist_idempotently():
    ensure_all_indexes()
    collections = set(database.list_collection_names())
    assert {
        "prediction_results",
        "patient_records",
        "interventions",
        "audit_events",
    }.issubset(collections)

    assert "idx_created_at_desc" in database["prediction_results"].index_information()
    patient_indexes = database["patient_records"].index_information()
    assert "uniq_patient_discharge" in patient_indexes
    assert patient_indexes["uniq_patient_discharge"]["unique"] is True
    assert "idx_discharge_date_desc" in patient_indexes
    assert (
        "idx_intervention_patient_discharge"
        in database["interventions"].index_information()
    )
    assert "idx_audit_created_at_desc" in database["audit_events"].index_information()


def test_patient_records_seeded_and_used_by_call_list():
    test_pt_id = f"SYN-TEST-{uuid4().hex[:6].upper()}"
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    create_patient_record(
        {
            "patient_id": test_pt_id,
            "patient_name": "Pytest Isolated Patient",
            "discharge_date": today_str,
            "age": 68,
            "sex": "Female",
            "payer": "Medicare",
            "prior_admissions_12m": 2,
            "ed_visits_12m": 3,
            "chronic_condition_count": 4,
            "length_of_stay_days": 6,
            "medication_count": 8,
            "discharge_disposition": "Home",
            "follow_up_scheduled": 0,
            "readmitted_30d": 0,
            "synthetic_record": True,
        }
    )
    try:
        total = count_patient_records()
        assert total >= 1

        sample = get_patient_record(test_pt_id)
        assert sample is not None
        assert sample["synthetic_record"] is True

        call_list = build_call_list()
        assert call_list.synthetic_data is True
        assert call_list.total_records_scored > 0
        assert len(call_list.items) > 0
    finally:
        database["patient_records"].delete_one({"patient_id": test_pt_id})


def test_intervention_crud_and_audit_events_in_mongodb():
    sample = get_patient_record("SYN-000001")
    assert sample is not None

    created = create_patient_intervention(
        InterventionCreate(
            patient_id=sample["patient_id"],
            discharge_date=sample["discharge_date"],
            intervention_type="phone_call",
            status="pending",
            notes="Automated integration test",
        )
    )
    try:
        fetched = get_patient_interventions(patient_id=sample["patient_id"])
        assert any(item.id == created.id for item in fetched)

        updated = update_patient_intervention(
            created.id,
            InterventionUpdate(
                status="completed",
                outcome="follow_up_scheduled",
                completion_date="2026-12-02",
                notes="Verified update",
            ),
        )
        assert updated is not None
        assert updated.status == "completed"
        assert updated.notes == "Verified update"

        events = list_audit_events(event_type="intervention_outcome_recorded", limit=5)
        assert any(event["resource_id"] == created.id for event in events)
    finally:
        assert delete_intervention(created.id) is True
