from datetime import date, datetime, timedelta, timezone
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from uuid import uuid4

import pytest

from app.core.security import reset_security_state
from app.repositories.intervention_repository import delete_intervention
from app.repositories.user_repository import delete_user
from app.schemas.auth import UserCreateRequest
from app.schemas.intervention import InterventionCreate, InterventionUpdate
from app.services import intervention_service, monitoring_service
from app.services.auth_service import create_staff_account


def _http_call(
    url: str,
    method: str = "GET",
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict | list]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, json.loads(raw) if raw else {}


def test_monitoring_summary_handles_bins_malformed_and_empty_sets(monkeypatch):
    now = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    fake_docs = [
        {
            "id": "p1",
            "probability": 0.15,
            "model_name": "readmission_model_calibrated",
            "model_version": "1.0.0",
            "data_quality_warnings": ["extreme_age"],
            "created_at": now,
        },
        {
            "id": "p2",
            "probability": 0.85,
            "model_name": "readmission_model_calibrated",
            # Missing model_version to test safe fallback
            "created_at": now,
        },
        {
            "id": "p_bad",
            "probability": "not-a-number",
            "model_name": "readmission_model_calibrated",
            "created_at": now,
        },
    ]
    audit_calls = []

    monkeypatch.setattr(
        monitoring_service,
        "query_prediction_results",
        lambda start_dt, end_dt, model_name=None, limit=None, skip=0: fake_docs,
    )
    monkeypatch.setattr(
        monitoring_service,
        "count_monitoring_audit_events",
        lambda start_dt, end_dt: (1, 2),
    )
    monkeypatch.setattr(
        monitoring_service,
        "log_audit_event",
        lambda **kwargs: audit_calls.append(kwargs) or "a1",
    )

    summary = monitoring_service.get_monitoring_summary(
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 2),
        actor_id="actor-1",
    )
    assert summary.total_predictions == 2
    assert summary.prediction_failures == 1
    assert summary.validation_failures == 2
    assert summary.data_quality_warning_counts == {"extreme_age": 1}
    assert summary.score_summary.min_probability == pytest.approx(0.15)
    assert summary.score_summary.max_probability == pytest.approx(0.85)
    assert summary.score_summary.mean_probability == pytest.approx(0.50)
    bins_by_label = {b.label: b.count for b in summary.score_bins}
    assert bins_by_label["0.0-0.2"] == 1
    assert bins_by_label["0.8-1.0"] == 1
    assert any(m.model_version == "unversioned" for m in summary.models)
    assert len(audit_calls) == 1

    # Empty result set
    monkeypatch.setattr(
        monitoring_service,
        "query_prediction_results",
        lambda start_dt, end_dt, model_name=None, limit=None, skip=0: [],
    )
    monkeypatch.setattr(
        monitoring_service,
        "count_monitoring_audit_events",
        lambda start_dt, end_dt: (0, 0),
    )
    empty = monitoring_service.get_monitoring_summary(
        start_date=date(2020, 1, 1),
        end_date=date(2020, 1, 2),
    )
    assert empty.total_predictions == 0
    assert empty.score_summary.mean_probability is None


def test_intervention_schema_and_transition_validation(monkeypatch):
    future_date = (datetime.now(timezone.utc).date() + timedelta(days=5)).isoformat()
    with pytest.raises(ValueError, match="future"):
        InterventionCreate(
            patient_id="SYN-000001",
            discharge_date="2024-05-03",
            intervention_type="phone_call",
            status="completed",
            outcome="follow_up_scheduled",
            completion_date=future_date,
        )

    with pytest.raises(ValueError, match="completion_date and outcome"):
        InterventionCreate(
            patient_id="SYN-000001",
            discharge_date="2024-05-03",
            intervention_type="phone_call",
            status="completed",
        )

    with pytest.raises(ValueError, match="only allowed when status is 'completed'"):
        InterventionCreate(
            patient_id="SYN-000001",
            discharge_date="2024-05-03",
            intervention_type="phone_call",
            status="pending",
            completion_date="2024-05-04",
        )

    # Invalid status transition from completed -> pending
    monkeypatch.setattr(
        intervention_service,
        "get_intervention",
        lambda _: {
            "id": "int-1",
            "patient_id": "SYN-000001",
            "discharge_date": "2024-05-03",
            "intervention_type": "phone_call",
            "status": "completed",
            "outcome": "follow_up_scheduled",
            "completion_date": "2024-05-04",
        },
    )
    with pytest.raises(ValueError, match="Invalid status transition"):
        intervention_service.update_patient_intervention(
            "int-1",
            InterventionUpdate(status="pending"),
        )


def test_monitoring_and_intervention_outcomes_e2e():
    suffix = uuid4().hex[:8]
    admin_email = f"mon_admin_{suffix}@synthetic.local"
    clin_email = f"mon_clin_{suffix}@synthetic.local"
    care_email = f"mon_care_{suffix}@synthetic.local"
    pw = "MonitorPass!2026"
    created_users: list[str] = []
    created_interventions: list[str] = []
    reset_security_state()

    for name, email, role in [
        ("Mon Admin", admin_email, "admin"),
        ("Mon Clinician", clin_email, "clinician"),
        ("Mon Care", care_email, "care_team"),
    ]:
        u = create_staff_account(
            UserCreateRequest(name=name, email=email, password=pw, role=role),
            actor_id="pytest_setup",
        )
        created_users.append(u.id)

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8005"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base_url = "http://127.0.0.1:8005"
    try:
        for _ in range(30):
            try:
                if _http_call(f"{base_url}/health")[0] == 200:
                    break
            except Exception:
                time.sleep(0.5)

        _, admin_login = _http_call(f"{base_url}/api/auth/login", "POST", {"email": admin_email, "password": pw})
        _, clin_login = _http_call(f"{base_url}/api/auth/login", "POST", {"email": clin_email, "password": pw})
        _, care_login = _http_call(f"{base_url}/api/auth/login", "POST", {"email": care_email, "password": pw})
        admin_h = {"Authorization": f"Bearer {admin_login['access_token']}"}
        clin_h = {"Authorization": f"Bearer {clin_login['access_token']}"}
        care_h = {"Authorization": f"Bearer {care_login['access_token']}"}

        # 1. Trigger a prediction with a data-quality warning (medication_count >= 25) + a validation failure
        p_code, _ = _http_call(
            f"{base_url}/api/predictions/predict",
            "POST",
            {
                "age": 102,
                "sex": "female",
                "payer": "Medicare",
                "prior_admissions_12m": 1,
                "ed_visits_12m": 0,
                "chronic_condition_count": 2,
                "length_of_stay_days": 3,
                "medication_count": 26,
                "discharge_disposition": "home",
                "follow_up_scheduled": 1,
            },
            headers=clin_h,
        )
        assert p_code == 200

        v_code, _ = _http_call(
            f"{base_url}/api/predictions/predict",
            "POST",
            {"age": -1},
            headers=clin_h,
        )
        assert v_code == 422

        # 2. Monitoring RBAC & endpoints
        assert _http_call(f"{base_url}/api/monitoring/summary")[0] == 401
        assert _http_call(f"{base_url}/api/monitoring/summary", headers=care_h)[0] == 403
        assert _http_call(f"{base_url}/api/monitoring/predictions", headers=clin_h)[0] == 403

        # Invalid date range -> 422
        assert (
            _http_call(
                f"{base_url}/api/monitoring/summary?start_date=2026-12-05&end_date=2026-12-01",
                headers=clin_h,
            )[0]
            == 422
        )

        sum_code, sum_body = _http_call(f"{base_url}/api/monitoring/summary", headers=clin_h)
        assert sum_code == 200
        assert sum_body["total_predictions"] >= 1
        assert sum_body["validation_failures"] >= 1
        assert sum_body["data_quality_warning_counts"].get("extreme_age", 0) >= 1
        assert sum_body["data_quality_warning_counts"].get("high_medication_count", 0) >= 1
        assert any(
            m["model_name"] == "readmission_model_calibrated" and m["model_version"] == "1.0.0"
            for m in sum_body["models"]
        )

        page_code, page_body = _http_call(f"{base_url}/api/monitoring/predictions?limit=5", headers=admin_h)
        assert page_code == 200
        assert page_body["total"] >= 1
        assert len(page_body["items"]) >= 1

        # 3. Intervention outcome tracking workflow (pending -> in_progress -> completed)
        _, call_list = _http_call(f"{base_url}/api/prioritization/weekly-call-list", headers=care_h)
        target = call_list["items"][0]

        c_code, created = _http_call(
            f"{base_url}/api/interventions",
            "POST",
            {
                "patient_id": target["patient_id"],
                "discharge_date": target["discharge_date"],
                "intervention_type": "phone_call",
                "status": "pending",
                "notes": "Synthetic outreach planned",
            },
            headers=care_h,
        )
        assert c_code == 201
        created_interventions.append(created["id"])

        ip_code, in_prog = _http_call(
            f"{base_url}/api/interventions/{created['id']}",
            "PATCH",
            {"status": "in_progress"},
            headers=care_h,
        )
        assert ip_code == 200
        assert in_prog["status"] == "in_progress"

        today_str = datetime.now(timezone.utc).date().isoformat()
        comp_code, completed = _http_call(
            f"{base_url}/api/interventions/{created['id']}",
            "PATCH",
            {
                "status": "completed",
                "outcome": "follow_up_scheduled",
                "completion_date": today_str,
                "notes": "Synthetic follow-up confirmed",
            },
            headers=care_h,
        )
        assert comp_code == 200
        assert completed["status"] == "completed"
        assert completed["outcome"] == "follow_up_scheduled"
        assert completed["completion_date"] == today_str

        # Invalid transition after completion -> 400
        bad_trans, _ = _http_call(
            f"{base_url}/api/interventions/{created['id']}",
            "PATCH",
            {"status": "pending"},
            headers=care_h,
        )
        assert bad_trans == 400

        # History & outcome summary (accessible to clinician, care_team, admin; denied unauth)
        assert _http_call(f"{base_url}/api/interventions/outcomes/summary")[0] == 401
        hist_code, hist_body = _http_call(
            f"{base_url}/api/interventions/history/{target['patient_id']}",
            headers=clin_h,
        )
        assert hist_code == 200
        assert any(item["id"] == created["id"] for item in hist_body)

        out_sum_code, out_sum_body = _http_call(
            f"{base_url}/api/interventions/outcomes/summary",
            headers=clin_h,
        )
        assert out_sum_code == 200
        assert out_sum_body["by_status"].get("completed", 0) >= 1
        assert out_sum_body["by_outcome"].get("follow_up_scheduled", 0) >= 1
        assert "causality" in out_sum_body["notice"].lower()

        # Verify audit event recorded for outcome
        _, audit_events = _http_call(
            f"{base_url}/api/audit/events?event_type=intervention_outcome_recorded&limit=10",
            headers=admin_h,
        )
        assert any(e["resource_id"] == created["id"] for e in audit_events)
    finally:
        proc.terminate()
        proc.wait(timeout=5)
        for iid in created_interventions:
            delete_intervention(iid)
        for uid in created_users:
            delete_user(uid)
