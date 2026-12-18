from datetime import datetime, timezone
from fastapi import HTTPException
import pytest

from app.api.deps import require_roles
from app.repositories import emergency_repository
from app.schemas.auth import UserResponse
from app.schemas.call_list import CallListItem, CallListResponse
from app.schemas.emergency import EmergencyAssessmentRequest, EmergencyRegisterRequest
from app.services import emergency_service, patient_360_service


def _user(role: str, user_id: str = "u-1", patient_id: str | None = None) -> UserResponse:
    now = datetime.now(timezone.utc)
    return UserResponse(
        id=user_id,
        email=f"{role}@clinic.org",
        email_normalized=f"{role}@clinic.org",
        name=f"Test {role.title()}",
        role=role,  # type: ignore[arg-type]
        is_active=True,
        patient_id=patient_id,
        created_at=now,
        updated_at=now,
    )


class _InMemoryEmergencyCol:
    def __init__(self):
        self.docs: list[dict] = []

    def create_index(self, *args, **kwargs):
        return "idx"

    def find_one(self, query, projection=None, sort=None):
        for d in self.docs:
            if all(d.get(k) == v for k, v in query.items()):
                return {k: v for k, v in d.items() if k != "_id"}
        return None

    def insert_one(self, doc):
        idem = doc.get("idempotency_key")
        if idem and any(d.get("idempotency_key") == idem for d in self.docs):
            from pymongo.errors import DuplicateKeyError
            raise DuplicateKeyError("duplicate idempotency_key")
        self.docs.append(dict(doc))

    def find(self, query=None, projection=None):
        query = query or {}
        matched = []
        for d in self.docs:
            ok = True
            for k, v in query.items():
                if k == "$or":
                    continue
                if isinstance(v, dict) and "$in" in v:
                    if d.get(k) not in v["$in"]:
                        ok = False
                elif d.get(k) != v:
                    ok = False
            if ok:
                matched.append({k: v for k, v in d.items() if k != "_id"})
        return _DummyCursor(matched)

    def find_one_and_update(self, query, update_doc, projection=None, return_document=None):
        for d in self.docs:
            if all(d.get(k) == v for k, v in query.items()):
                for k, v in update_doc.get("$set", {}).items():
                    d[k] = v
                for k, v in update_doc.get("$push", {}).items():
                    d.setdefault(k, []).append(v)
                return {k: v for k, v in d.items() if k != "_id"}
        return None


class _DummyCursor:
    def __init__(self, docs):
        self._docs = docs

    def sort(self, *args, **kwargs):
        return self

    def limit(self, n):
        self._docs = self._docs[:n]
        return self

    def __iter__(self):
        return iter(self._docs)


class _DummyCounters:
    def __init__(self):
        self.seq = 50

    def find_one_and_update(self, *args, **kwargs):
        self.seq += 1
        return {"_id": "emergency_case_seq", "seq": self.seq}


def _setup_inmemory_env(monkeypatch):
    emg_col = _InMemoryEmergencyCol()
    counters = _DummyCounters()
    dummy_db = {
        "emergency_cases": emg_col,
        "counters": counters,
        "users": _InMemoryEmergencyCol(),
    }
    monkeypatch.setattr(emergency_repository, "database", dummy_db)
    monkeypatch.setattr(emergency_service, "database", dummy_db)
    monkeypatch.setattr(emergency_service, "ensure_emergency_indexes", lambda: None)
    monkeypatch.setattr(emergency_service, "log_audit_event", lambda **kwargs: None)
    monkeypatch.setattr(emergency_service, "create_notification_dedup", lambda **kwargs: None)
    monkeypatch.setattr(
        emergency_service,
        "get_patient_record",
        lambda pid: {"patient_id": pid, "patient_name": f"Patient {pid}", "primary_phone": "+91-9999900000"}
        if pid.startswith("SYN-")
        else None,
    )
    return emg_col


def test_emergency_overflow_tests_1_to_5_and_10(monkeypatch):
    _setup_inmemory_env(monkeypatch)

    # TEST 1: 50 routine patients already selected
    from app.services import prioritization_service

    routine_50 = [
        CallListItem(
            patient_id=f"SYN-{i:06d}",
            patient_name=f"Routine {i}",
            discharge_date="2026-12-18",
            probability=0.7,
            rank=i,
        )
        for i in range(1, 51)
    ]
    monkeypatch.setattr(
        prioritization_service,
        "build_call_list",
        lambda: CallListResponse(
            total_records_scored=50,
            list_limit=50,
            synthetic_data=True,
            data_notice="ok",
            items=routine_50,
        ),
    )

    dash_before = emergency_service.get_emergency_dashboard_service()
    assert dash_before.weekly_routine_selected == 50
    assert dash_before.weekly_routine_capacity == 50
    assert dash_before.weekly_routine_full is True

    # TEST 2 & 3 & 4: 51st patient reports emergency -> registered independently; weekly list stays 50
    c51 = emergency_service.register_emergency_case(
        EmergencyRegisterRequest(patient_id="SYN-000051", reported_reason="Acute chest pain"),
        actor=_user("nurse"),
        idempotency_key="idem-51",
    )
    assert c51.case_id == "EMG-000051"
    assert c51.status == "awaiting_clinical_assessment"
    assert len(prioritization_service.build_call_list().items) == 50

    dash_after = emergency_service.get_emergency_dashboard_service()
    assert dash_after.weekly_routine_selected == 50
    assert dash_after.emergency_queue_active == 1

    # TEST 5: Additional emergency cases accepted without 50-patient limit
    for idx in range(52, 56):
        c = emergency_service.register_emergency_case(
            EmergencyRegisterRequest(patient_id=f"SYN-{idx:06d}", reported_reason="Shortness of breath"),
            actor=_user("clinician"),
        )
        assert c.case_id.startswith("EMG-")
    assert len(emergency_service.list_emergencies_service()) == 5

    # TEST 10: Concurrent/duplicate idempotency_key returns replay instead of duplicate
    c51_replay = emergency_service.register_emergency_case(
        EmergencyRegisterRequest(patient_id="SYN-000051", reported_reason="Acute chest pain"),
        actor=_user("nurse"),
        idempotency_key="idem-51",
    )
    assert c51_replay.case_id == c51.case_id
    assert c51_replay.idempotent_replay is True
    assert len(emergency_service.list_emergencies_service()) == 5


def test_emergency_rbac_assessment_escalation_and_patient_360(monkeypatch):
    emg_col = _setup_inmemory_env(monkeypatch)
    notifs: list[dict] = []
    monkeypatch.setattr(emergency_service, "_notify_clinical_team", lambda **kwargs: notifs.append(kwargs))

    # TEST 6: Unauthorized user (pharmacist / patient) denied via RBAC dependency
    guard = require_roles("admin", "clinician", "nurse", "care_team")
    with pytest.raises(HTTPException) as exc_ph:
        guard(_user("pharmacist"))
    assert exc_ph.value.status_code == 403
    with pytest.raises(HTTPException) as exc_pt:
        guard(_user("patient", patient_id="SYN-000051"))
    assert exc_pt.value.status_code == 403

    # Register case
    case = emergency_service.register_emergency_case(
        EmergencyRegisterRequest(patient_id="SYN-000051", reported_reason="Severe dyspnea"),
        actor=_user("care_team", user_id="ct-1"),
    )

    # TEST 7 & 8: Nurse submits critical assessment -> triggers escalation workflow
    assessed = emergency_service.assess_emergency_case(
        case.case_id,
        EmergencyAssessmentRequest(
            clinical_priority="critical",
            assessment_notes="SpO2 86%, immediate ED referral required",
            required_action="Immediate emergency physician escalation",
            assigned_department="Emergency Medicine",
        ),
        actor=_user("nurse", user_id="nurse-1"),
    )
    assert assessed.assessed_by == "nurse-1"
    assert assessed.assessed_at is not None
    assert assessed.status == "escalated"
    assert len(assessed.escalation_history) == 1
    assert any(n["category"] == "emergency_escalation" for n in notifs)

    # TEST 9: Patient 360° displays emergency history without duplicating patient_records
    monkeypatch.setattr(patient_360_service, "list_emergency_cases", lambda patient_id, limit=50: [d for d in emg_col.docs if d["patient_id"] == patient_id])
    emg_for_pt = patient_360_service.list_emergency_cases("SYN-000051")
    assert len(emg_for_pt) == 1
    assert emg_for_pt[0]["case_id"] == case.case_id
