from datetime import datetime, timezone
from fastapi import HTTPException
import pytest

from app.schemas.auth import UserResponse
from app.schemas.call_list import PriorityContactAttemptRequest
from app.schemas.patient import ContactActionRequest
from app.services import patient_360_service, prioritization_service


def _user(role: str, user_id: str = "u-1", patient_id: str | None = None) -> UserResponse:
    now = datetime.now(timezone.utc)
    return UserResponse(
        id=user_id,
        email=f"{role}@clinic.org",
        email_normalized=f"{role}@clinic.org",
        name=f"Test {role}",
        role=role,  # type: ignore[arg-type]
        is_active=True,
        patient_id=patient_id,
        created_at=now,
        updated_at=now,
    )


def _sample_patient(pid: str = "SYN-TEST-001") -> dict:
    return {
        "patient_id": pid,
        "patient_name": "Archana Naik",
        "disease_type": "Heart Failure",
        "status": "discharged",
        "discharge_date": "2026-12-13",
        "age": 68,
        "sex": "female",
        "payer": "Medicare",
        "prior_admissions_12m": 2,
        "ed_visits_12m": 2,
        "chronic_condition_count": 3,
        "length_of_stay_days": 6,
        "medication_count": 9,
        "discharge_disposition": "home",
        "follow_up_scheduled": 0,
        "readmitted_30d": 0,
        "primary_phone": "+91-9876543210",
        "alternate_phone": "+91-9123456789",
        "email": "archana@example.com",
        "emergency_contact_name": "Ramesh Naik",
        "emergency_contact_phone": "+91-9000011111",
        "emergency_contact_relation": "Spouse",
        "current_address": "12 MG Road, Bengaluru",
        "allergies": ["Penicillin"],
        "ongoing_treatments": ["Beta-blocker therapy"],
        "surgical_history": ["Appendectomy (2015)"],
    }


def test_contact_details_rbac_and_audit(monkeypatch):
    pt = _sample_patient()
    audit_events: list[dict] = []

    monkeypatch.setattr(patient_360_service, "get_patient_record", lambda pid: pt if pid == pt["patient_id"] else None)
    monkeypatch.setattr(patient_360_service, "log_audit_event", lambda **kwargs: audit_events.append(kwargs))

    # Authorized clinician gets full contact details
    res = patient_360_service.get_patient_contact_details(pt["patient_id"], _user("clinician"))
    assert res.primary_phone == "+91-9876543210"
    assert res.emergency_contact is not None
    assert res.emergency_contact.name == "Ramesh Naik"
    assert res.current_address == "12 MG Road, Bengaluru"
    assert audit_events[-1]["event_type"] == "patient_contact_viewed"

    # Pharmacist is denied
    with pytest.raises(HTTPException) as exc:
        patient_360_service.get_patient_contact_details(pt["patient_id"], _user("pharmacist"))
    assert exc.value.status_code == 403

    # Patient can view own contact, denied for another patient
    own = patient_360_service.get_patient_contact_details(pt["patient_id"], _user("patient", patient_id=pt["patient_id"]))
    assert own.primary_phone == "+91-9876543210"
    with pytest.raises(HTTPException) as exc2:
        patient_360_service.get_patient_contact_details(pt["patient_id"], _user("patient", patient_id="SYN-OTHER"))
    assert exc2.value.status_code == 403

    # Contact action logs audit event
    act = patient_360_service.record_patient_contact_action(
        pt["patient_id"],
        ContactActionRequest(action="phone_copied", channel="phone"),
        _user("care_team"),
    )
    assert act["recorded"] is True
    assert audit_events[-1]["event_type"] == "patient_contact_phone_copied"


def test_ai_priority_scoring_and_contact_keeps_queue():
    pt_high = _sample_patient("SYN-HIGH")
    score, cat, action, reasons, factors, status, attempts, _, _ = prioritization_service._score_patient_priority(
        patient=pt_high,
        probability=0.78,
        prediction_date="2026-12-18",
        interventions=[],
        open_high_gaps=1,
        overdue_tasks=1,
    )
    assert cat == "CALL_FIRST"
    assert action == "Call first"
    assert score >= 65.0
    assert any("78%" in r for r in reasons)

    pt_low = _sample_patient("SYN-LOW")
    pt_low.update({"prior_admissions_12m": 0, "ed_visits_12m": 0, "chronic_condition_count": 0, "medication_count": 2, "follow_up_scheduled": 1, "discharge_date": "2026-11-01"})
    score_l, cat_l, action_l, _, _, _, _, _, _ = prioritization_service._score_patient_priority(
        patient=pt_low,
        probability=0.18,
        prediction_date="2026-12-18",
        interventions=[],
        open_high_gaps=0,
        overdue_tasks=0,
    )
    assert cat_l == "CALL_LATER"
    assert action_l == "Routine follow-up"
    assert score_l < 40.0

    # Unsuccessful attempt keeps patient in CALL_FIRST
    _, cat_after_no_ans, _, reasons_na, _, status_na, attempts_na, _, _ = prioritization_service._score_patient_priority(
        patient=pt_high,
        probability=0.78,
        prediction_date="2026-12-18",
        interventions=[{"outcome": "no_answer", "status": "in_progress", "unsuccessful_attempts": 1, "created_at": datetime.now(timezone.utc)}],
        open_high_gaps=0,
        overdue_tasks=0,
    )
    assert cat_after_no_ans == "CALL_FIRST"
    assert status_na == "no_answer"
    assert attempts_na == 1
    assert any("unsuccessful contact attempt" in r for r in reasons_na)


def test_patient_self_history_ownership_and_published_only(monkeypatch):
    pt = _sample_patient()

    class DummyVisitResp:
        total_visits = 2
        customer_type = "returning"
        latest_visit_date = "2026-12-13"
        current_admission_status = "discharged"
        readmission_30d_count = 1
        items = []

    class DummyCursor:
        def __init__(self, docs):
            self._docs = docs
        def sort(self, *args, **kwargs):
            return self
        def limit(self, *args, **kwargs):
            return self
        def __iter__(self):
            return iter(self._docs)

    class DummyCollection:
        def __init__(self, docs):
            self._docs = docs
        def find(self, query, *args, **kwargs):
            if query.get("visibility_status") == "published":
                return DummyCursor([d for d in self._docs if d.get("visibility_status") == "published"])
            return DummyCursor(self._docs)

    dummy_db = {
        "pharmacy_orders": DummyCollection([]),
        "appointments": DummyCollection([]),
        "medical_documents": DummyCollection([
            {"document_id": "doc-pub", "patient_id": pt["patient_id"], "title": "Published Blood Test", "category": "Blood Test Reports", "visibility_status": "published", "verification_status": "verified", "report_date": "2026-12-14"},
            {"document_id": "doc-draft", "patient_id": pt["patient_id"], "title": "Internal Draft", "category": "Blood Test Reports", "visibility_status": "draft", "verification_status": "pending_review", "report_date": "2026-12-15"},
        ]),
    }

    monkeypatch.setattr(patient_360_service, "get_patient_record", lambda pid: pt if pid == pt["patient_id"] else None)
    monkeypatch.setattr(patient_360_service, "get_patient_visits", lambda pid, order="desc": DummyVisitResp())
    monkeypatch.setattr(patient_360_service, "database", dummy_db)
    monkeypatch.setattr(patient_360_service, "log_audit_event", lambda **kwargs: None)

    # Non-patient or unlinked patient is rejected
    with pytest.raises(HTTPException) as exc:
        patient_360_service.get_patient_self_history(_user("clinician"))
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc2:
        patient_360_service.get_patient_self_history(_user("patient", patient_id=None))
    assert exc2.value.status_code == 403

    # Linked patient gets own visit count and ONLY published reports
    res = patient_360_service.get_patient_self_history(_user("patient", patient_id=pt["patient_id"]))
    assert res.visit_summary.total_visits == 2
    assert res.medical_history.allergies == ["Penicillin"]
    doc_titles = [r.title for r in res.medical_history.reports_and_prescriptions]
    assert "Published Blood Test" in doc_titles
    assert "Internal Draft" not in doc_titles
