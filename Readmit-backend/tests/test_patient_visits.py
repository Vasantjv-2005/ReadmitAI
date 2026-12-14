import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from uuid import uuid4

from app.core.database import database, ensure_all_indexes
from app.core.security import reset_security_state
from app.repositories.patient_repository import delete_patient_record, get_patient_record
from app.repositories.user_repository import delete_user
from app.repositories.visit_repository import delete_visits_for_patient
from app.schemas.auth import UserCreateRequest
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
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, json.loads(raw) if raw else {}


def _start_server(port: int = 8011) -> tuple[subprocess.Popen, str]:
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base_url = f"http://127.0.0.1:{port}"
    for _ in range(30):
        try:
            if _http_call(f"{base_url}/health")[0] == 200:
                return proc, base_url
        except Exception:
            time.sleep(0.5)
    proc.terminate()
    raise RuntimeError("Uvicorn test server failed to start.")


def test_patient_visits_indexes_e2e_idempotency_predictions_and_rbac():
    ensure_all_indexes()
    assert "patient_visits" in database.list_collection_names()
    visit_indexes = database["patient_visits"].index_information()
    assert "uniq_visit_id" in visit_indexes
    assert "uniq_patient_visit_number" in visit_indexes
    assert "idx_patient_visit_date_desc" in visit_indexes
    assert "idx_visit_date_desc" in visit_indexes
    assert "uniq_patient_idempotency_key" in visit_indexes

    reset_security_state()
    suffix = uuid4().hex[:8]
    clinician_email = f"visit_clin_{suffix}@readmit.local"
    care_email = f"visit_care_{suffix}@readmit.local"
    password = f"VisitPass!{suffix}"
    patient_id = f"SYN-PT-{suffix.upper()}"
    created_users: list[str] = []

    proc, base_url = _start_server(8011)
    try:
        clinician = create_staff_account(
            UserCreateRequest(
                name="Visit Clinician",
                email=clinician_email,
                password=password,
                role="clinician",
            ),
            actor_id="pytest_visits",
        )
        care_user = create_staff_account(
            UserCreateRequest(
                name="Visit Care Team",
                email=care_email,
                password=password,
                role="care_team",
            ),
            actor_id="pytest_visits",
        )
        created_users.extend([clinician.id, care_user.id])

        st, clin_login = _http_call(
            f"{base_url}/api/auth/login",
            "POST",
            {"email": clinician_email, "password": password},
        )
        assert st == 200, clin_login
        st, care_login = _http_call(
            f"{base_url}/api/auth/login",
            "POST",
            {"email": care_email, "password": password},
        )
        assert st == 200, care_login

        clin_headers = {"Authorization": f"Bearer {clin_login['access_token']}"}
        care_headers = {"Authorization": f"Bearer {care_login['access_token']}"}

        # Unauthenticated access rejected
        assert _http_call(f"{base_url}/api/patients/{patient_id}/visits")[0] == 401

        # Create isolated synthetic patient
        st, create_pt = _http_call(
            f"{base_url}/api/patients",
            "POST",
            {
                "patient_id": patient_id,
                "patient_name": f"Synthetic Visit Test {suffix}",
                "disease_type": "Cardiovascular / Heart Failure",
                "status": "discharged",
                "discharge_date": "2026-10-01",
                "age": 64,
                "sex": "female",
                "payer": "Medicare",
                "prior_admissions_12m": 1,
                "ed_visits_12m": 1,
                "chronic_condition_count": 3,
                "length_of_stay_days": 4,
                "medication_count": 6,
                "discharge_disposition": "home",
                "follow_up_scheduled": 1,
            },
            clin_headers,
        )
        assert st == 201, create_pt

        # Initial count before visits is 0 (new customer)
        st, count_0 = _http_call(
            f"{base_url}/api/patients/{patient_id}/visits/count",
            "GET",
            headers=care_headers,
        )
        assert st == 200
        assert count_0["total_visits"] == 0
        assert count_0["customer_type"] == "new"

        # 1. Record Visit #1 (discharged 2026-10-05)
        idem_1 = f"idem-1-{suffix}"
        st, v1 = _http_call(
            f"{base_url}/api/patients/{patient_id}/visits",
            "POST",
            {
                "visit_date": "2026-10-01",
                "discharge_date": "2026-10-05",
                "department": "Cardiology",
                "reason_for_visit": "Shortness of breath evaluation",
                "disease_type": "Cardiovascular / Heart Failure",
                "admission_status": "discharged",
                "discharge_disposition": "home",
                "length_of_stay_days": 4,
                "idempotency_key": idem_1,
            },
            clin_headers,
        )
        assert st == 201, v1
        assert v1["patient_id"] == patient_id
        assert v1["visit_number"] == 1
        assert v1["is_30d_readmission"] is False
        assert v1["idempotent_replay"] is False

        # Duplicate submission with same idempotency_key returns existing visit #1
        st, v1_dup = _http_call(
            f"{base_url}/api/patients/{patient_id}/visits",
            "POST",
            {
                "visit_date": "2026-10-01",
                "discharge_date": "2026-10-05",
                "department": "Cardiology",
                "reason_for_visit": "Shortness of breath evaluation",
                "admission_status": "discharged",
                "discharge_disposition": "home",
                "idempotency_key": idem_1,
            },
            clin_headers,
        )
        assert st == 201
        assert v1_dup["visit_id"] == v1["visit_id"]
        assert v1_dup["visit_number"] == 1
        assert v1_dup["idempotent_replay"] is True

        # 2. Record Visit #2 within 30 days (2026-10-20 -> 15 days after 2026-10-05)
        st, v2 = _http_call(
            f"{base_url}/api/patients/{patient_id}/visits",
            "POST",
            {
                "visit_date": "2026-10-20",
                "discharge_date": "2026-10-24",
                "department": "Internal Medicine",
                "reason_for_visit": "Fluid overload follow-up admission",
                "disease_type": "Cardiovascular / Heart Failure",
                "admission_status": "discharged",
                "discharge_disposition": "home_health",
                "length_of_stay_days": 4,
            },
            {**clin_headers, "Idempotency-Key": f"idem-2-{suffix}"},
        )
        assert st == 201, v2
        assert v2["patient_id"] == patient_id
        assert v2["visit_number"] == 2
        assert v2["is_30d_readmission"] is True
        assert v2["days_since_last_visit"] == 15

        # 3. Record Visit #3 (> 30 days later: 2026-12-05 -> 42 days after 2026-10-24)
        st, v3 = _http_call(
            f"{base_url}/api/patients/{patient_id}/visits",
            "POST",
            {
                "visit_date": "2026-12-05",
                "department": "Cardiology",
                "reason_for_visit": "Routine cardiology observation",
                "admission_status": "admitted",
                "length_of_stay_days": 2,
            },
            clin_headers,
        )
        assert st == 201, v3
        assert v3["visit_number"] == 3
        assert v3["is_30d_readmission"] is False

        # Verify no duplicate patient_records were created
        assert database["patient_records"].count_documents({"patient_id": patient_id}) == 1
        patient_doc = get_patient_record(patient_id)
        assert patient_doc is not None
        assert patient_doc["visit_count"] == 3
        assert patient_doc["customer_type"] == "returning"
        assert patient_doc["last_visit_date"] == "2026-12-05"

        # 4. Care team cannot record a new visit (403)
        st, _ = _http_call(
            f"{base_url}/api/patients/{patient_id}/visits",
            "POST",
            {
                "visit_date": "2026-12-06",
                "reason_for_visit": "Unauthorized attempt",
                "admission_status": "outpatient",
            },
            care_headers,
        )
        assert st == 403

        # 5. Associate predictions with specific visits and ensure history preserved
        st, pred_v1 = _http_call(
            f"{base_url}/api/patients/{patient_id}/predict?visit_id={v1['visit_id']}",
            "POST",
            headers=clin_headers,
        )
        assert st == 201, pred_v1
        assert pred_v1["visit_id"] == v1["visit_id"]

        st, pred_v3 = _http_call(
            f"{base_url}/api/patients/{patient_id}/predict?visit_id={v3['visit_id']}",
            "POST",
            headers=clin_headers,
        )
        assert st == 201, pred_v3
        assert pred_v3["visit_id"] == v3["visit_id"]

        # 6. Restart FastAPI app to confirm MongoDB persistence across restarts
        proc.terminate()
        proc.wait(timeout=10)
        proc, base_url = _start_server(8011)

        st, care_login_2 = _http_call(
            f"{base_url}/api/auth/login",
            "POST",
            {"email": care_email, "password": password},
        )
        assert st == 200
        care_headers_2 = {"Authorization": f"Bearer {care_login_2['access_token']}"}

        # Verify visit count after restart
        st, count_3 = _http_call(
            f"{base_url}/api/patients/{patient_id}/visits/count",
            "GET",
            headers=care_headers_2,
        )
        assert st == 200
        assert count_3["total_visits"] == 3
        assert count_3["customer_type"] == "returning"
        assert count_3["readmission_30d_count"] == 1

        # Verify Patient 360° shows all 3 visits, visit summary, predictions per visit, and timeline
        st, p360 = _http_call(
            f"{base_url}/api/patients/{patient_id}",
            "GET",
            headers=care_headers_2,
        )
        assert st == 200, p360
        assert p360["visit_summary"]["total_visits"] == 3
        assert p360["visit_summary"]["customer_type"] == "returning"
        assert p360["visit_summary"]["readmission_30d_count"] == 1
        assert len(p360["visits"]) == 3
        assert [v["visit_number"] for v in p360["visits"]] == [3, 2, 1]
        assert len(p360["visits"][0]["predictions"]) == 1
        assert len(p360["visits"][2]["predictions"]) == 1
        assert len(p360["risk_overview"]["predictions"]) == 2
        assert any(ev["source_collection"] == "patient_visits" for ev in p360["timeline"])

        # Individual visit, recent visits, and dashboard summary endpoints
        st, single_visit = _http_call(
            f"{base_url}/api/visits/{v2['visit_id']}",
            "GET",
            headers=care_headers_2,
        )
        assert st == 200
        assert single_visit["visit_number"] == 2

        st, recent = _http_call(
            f"{base_url}/api/visits/recent?patient_id={patient_id}",
            "GET",
            headers=care_headers_2,
        )
        assert st == 200
        assert recent["total"] == 3

        st, summary = _http_call(
            f"{base_url}/api/visits/summary",
            "GET",
            headers=care_headers_2,
        )
        assert st == 200
        assert summary["total_unique_patients"] >= 1
        assert summary["total_hospital_visits"] >= 3
        assert summary["returning_patients"] >= 1
        assert summary["readmissions_30d"] >= 1

        # Audit events recorded for visit creation
        audit_count = database["audit_events"].count_documents(
            {
                "event_type": "patient_visit_recorded",
                "metadata.patient_id": patient_id,
            }
        )
        assert audit_count == 3
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        delete_visits_for_patient(patient_id)
        delete_patient_record(patient_id)
        database["prediction_results"].delete_many({"patient_id": patient_id})
        database["audit_events"].delete_many({"metadata.patient_id": patient_id})
        for uid in created_users:
            delete_user(uid)
        reset_security_state()
