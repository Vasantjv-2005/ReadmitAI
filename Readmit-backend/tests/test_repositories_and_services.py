from datetime import datetime, timezone

import pytest

from app.schemas.intervention import InterventionCreate, InterventionUpdate
from app.schemas.patient import PatientRecord
from app.services import intervention_service, prediction_storage_service


def test_patient_record_schema_requires_synthetic_flag():
    with pytest.raises(Exception):
        PatientRecord(
            patient_id="SYN-999999",
            discharge_date="2025-12-30",
            age=45,
            sex="female",
            payer="Medicare",
            prior_admissions_12m=1,
            ed_visits_12m=0,
            chronic_condition_count=2,
            length_of_stay_days=3,
            medication_count=4,
            discharge_disposition="home",
            follow_up_scheduled=1,
            readmitted_30d=0,
            synthetic_record=False,
        )


def test_save_prediction_result_logs_non_pii_audit(monkeypatch):
    audit_calls = []

    monkeypatch.setattr(
        prediction_storage_service,
        "insert_prediction_result",
        lambda probability, **kwargs: "mock-pred-id",
    )
    monkeypatch.setattr(
        prediction_storage_service,
        "log_audit_event",
        lambda **kwargs: audit_calls.append(kwargs) or "mock-audit-id",
    )

    result_id = prediction_storage_service.save_prediction_result(0.42)

    assert result_id == "mock-pred-id"
    assert len(audit_calls) == 1
    assert audit_calls[0]["event_type"] == "prediction_saved"
    assert audit_calls[0]["resource_type"] == "prediction_results"
    assert audit_calls[0]["resource_id"] == "mock-pred-id"
    assert audit_calls[0]["metadata"]["model_name"] == "readmission_model_calibrated"


def test_create_intervention_rejects_missing_patient(monkeypatch):
    monkeypatch.setattr(
        intervention_service,
        "get_patient_record",
        lambda patient_id, discharge_date=None: None,
    )

    payload = InterventionCreate(
        patient_id="SYN-MISSING",
        discharge_date="2025-12-30",
        intervention_type="phone_call",
    )

    with pytest.raises(ValueError, match="Synthetic patient record not found"):
        intervention_service.create_patient_intervention(payload)


def test_create_and_update_intervention_logs_audit(monkeypatch):
    now = datetime.now(timezone.utc)
    audit_calls = []

    monkeypatch.setattr(
        intervention_service,
        "get_patient_record",
        lambda patient_id, discharge_date=None: {"patient_id": patient_id},
    )
    monkeypatch.setattr(
        intervention_service,
        "create_intervention",
        lambda data: {
            "id": "int-1",
            **data,
            "created_at": now,
            "updated_at": now,
        },
    )
    monkeypatch.setattr(
        intervention_service,
        "get_intervention",
        lambda intervention_id: {
            "id": intervention_id,
            "patient_id": "SYN-000001",
            "discharge_date": "2024-05-03",
            "intervention_type": "phone_call",
            "status": "pending",
            "created_at": now,
            "updated_at": now,
        },
    )
    monkeypatch.setattr(
        intervention_service,
        "update_intervention",
        lambda intervention_id, updates: {
            "id": intervention_id,
            "patient_id": "SYN-000001",
            "discharge_date": "2024-05-03",
            "intervention_type": "phone_call",
            "status": updates["status"],
            "outcome": updates.get("outcome"),
            "completion_date": updates.get("completion_date"),
            "notes": updates["notes"],
            "created_at": now,
            "updated_at": now,
        },
    )
    monkeypatch.setattr(
        intervention_service,
        "log_audit_event",
        lambda **kwargs: audit_calls.append(kwargs) or "audit-1",
    )

    created = intervention_service.create_patient_intervention(
        InterventionCreate(
            patient_id="SYN-000001",
            discharge_date="2024-05-03",
            intervention_type="phone_call",
            notes="Initial outreach",
        )
    )
    assert created.id == "int-1"
    assert created.status == "pending"

    updated = intervention_service.update_patient_intervention(
        "int-1",
        InterventionUpdate(
            status="completed",
            outcome="follow_up_scheduled",
            completion_date="2026-12-02",
            notes="Reached synthetic patient",
        ),
    )
    assert updated is not None
    assert updated.status == "completed"
    assert [c["event_type"] for c in audit_calls] == [
        "intervention_created",
        "intervention_outcome_recorded",
    ]
