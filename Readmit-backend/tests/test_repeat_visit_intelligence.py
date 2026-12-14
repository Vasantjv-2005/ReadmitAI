import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from uuid import uuid4

from app.core.database import database, ensure_all_indexes
from app.core.security import reset_security_state
from app.repositories.intervention_repository import delete_intervention
from app.repositories.patient_repository import delete_patient_record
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


def _start_server(port: int = 8012) -> tuple[subprocess.Popen, str]:
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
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


def test_repeat_visit_intelligence_full_e2e():
    ensure_all_indexes()
    reset_security_state()

    suffix = uuid4().hex[:8]
    clin_email = f"rvi_clin_{suffix}@readmit.local"
    care_email = f"rvi_care_{suffix}@readmit.local"
    pw = f"RviPass!{suffix}"
    pt_multi = f"SYN-RVI-M-{suffix.upper()}"
    pt_single = f"SYN-RVI-S-{suffix.upper()}"
    created_users: list[str] = []
    created_interventions: list[str] = []

    proc, base_url = _start_server(8012)
    try:
        clin = create_staff_account(
            UserCreateRequest(
                name="RVI Clinician",
                email=clin_email,
                password=pw,
                role="clinician",
            ),
            actor_id="pytest_rvi",
        )
        care = create_staff_account(
            UserCreateRequest(
                name="RVI Care Team",
                email=care_email,
                password=pw,
                role="care_team",
            ),
            actor_id="pytest_rvi",
        )
        created_users.extend([clin.id, care.id])

        st, clin_login = _http_call(
            f"{base_url}/api/auth/login",
            "POST",
            {"email": clin_email, "password": pw},
        )
        assert st == 200, clin_login
        st, care_login = _http_call(
            f"{base_url}/api/auth/login",
            "POST",
            {"email": care_email, "password": pw},
        )
        assert st == 200, care_login

        clin_h = {"Authorization": f"Bearer {clin_login['access_token']}"}
        care_h = {"Authorization": f"Bearer {care_login['access_token']}"}

        # 1. Unauthorized & missing patient checks
        assert (
            _http_call(f"{base_url}/api/patients/{pt_multi}/repeat-visit-intelligence")[0]
            == 401
        )
        assert (
            _http_call(
                f"{base_url}/api/patients/{pt_multi}/repeat-visit-intelligence",
                headers=care_h,
            )[0]
            == 403
        )
        assert (
            _http_call(
                f"{base_url}/api/patients/SYN-DOES-NOT-EXIST/repeat-visit-intelligence",
                headers=clin_h,
            )[0]
            == 404
        )

        # 2. Create single-visit patient & multi-visit patient
        for pid, name in [
            (pt_single, f"Single Visit {suffix}"),
            (pt_multi, f"Multi Visit {suffix}"),
        ]:
            st, res = _http_call(
                f"{base_url}/api/patients",
                "POST",
                {
                    "patient_id": pid,
                    "patient_name": name,
                    "disease_type": "Cardiovascular / Heart Failure",
                    "status": "discharged",
                    "discharge_date": "2026-09-01",
                    "age": 68,
                    "sex": "male",
                    "payer": "Medicare",
                    "prior_admissions_12m": 1,
                    "ed_visits_12m": 0,
                    "chronic_condition_count": 3,
                    "length_of_stay_days": 4,
                    "medication_count": 7,
                    "discharge_disposition": "home",
                    "follow_up_scheduled": 1,
                },
                clin_h,
            )
            assert st == 201, res

        # Single visit patient: 1 outpatient visit
        st, _ = _http_call(
            f"{base_url}/api/patients/{pt_single}/visits",
            "POST",
            {
                "visit_date": "2026-10-01",
                "department": "Outpatient Clinic",
                "reason_for_visit": "Routine check",
                "disease_type": "Diabetes / Endocrine",
                "admission_status": "normal_visit",
            },
            clin_h,
        )
        assert st == 201

        st, single_rvi = _http_call(
            f"{base_url}/api/patients/{pt_single}/repeat-visit-intelligence",
            headers=clin_h,
        )
        assert st == 200
        assert single_rvi["statistics"]["total_hospital_visits"] == 1
        assert single_rvi["statistics"]["subsequent_visits"] == 0
        assert single_rvi["statistics"]["average_visit_interval_days"] is None
        assert single_rvi["statistics"]["recorded_readmissions"] == 0

        # Multi-visit patient:
        # Visit 1: inpatient discharged 2026-09-05 (Heart Failure)
        st, v1 = _http_call(
            f"{base_url}/api/patients/{pt_multi}/visits",
            "POST",
            {
                "visit_date": "2026-09-01",
                "discharge_date": "2026-09-05",
                "department": "Cardiology",
                "reason_for_visit": "Initial inpatient stay",
                "disease_type": "Cardiovascular / Heart Failure",
                "admission_status": "discharged",
                "discharge_disposition": "home",
                "length_of_stay_days": 4,
            },
            clin_h,
        )
        assert st == 201

        # Visit 2: outpatient normal_visit on 2026-09-12 (must be excluded from readmissions!)
        st, v2 = _http_call(
            f"{base_url}/api/patients/{pt_multi}/visits",
            "POST",
            {
                "visit_date": "2026-09-12",
                "department": "Primary Care",
                "reason_for_visit": "Routine follow-up",
                "disease_type": "Diabetes / Endocrine",
                "admission_status": "outpatient",
            },
            clin_h,
        )
        assert st == 201

        # Visit 3: qualifying inpatient admission on 2026-09-20 (15 days after 2026-09-05 -> 30d readmission!)
        # Intentionally leave discharge_date missing on Visit 3
        st, v3 = _http_call(
            f"{base_url}/api/patients/{pt_multi}/visits",
            "POST",
            {
                "visit_date": "2026-09-20",
                "department": "Cardiology",
                "reason_for_visit": "Recurrent fluid overload",
                "disease_type": "Cardiovascular / Heart Failure",
                "admission_status": "admitted",
                "length_of_stay_days": 6,
            },
            clin_h,
        )
        assert st == 201

        # Visit 4: qualifying inpatient admission on 2026-10-10; prior inpatient (v3) lacks discharge_date -> undetermined!
        st, v4 = _http_call(
            f"{base_url}/api/patients/{pt_multi}/visits",
            "POST",
            {
                "visit_date": "2026-10-10",
                "discharge_date": "2026-10-14",
                "department": "Cardiology",
                "reason_for_visit": "Follow-up inpatient observation",
                "disease_type": "Cardiovascular / Heart Failure",
                "admission_status": "discharged",
                "discharge_disposition": "home_health",
                "length_of_stay_days": 4,
            },
            clin_h,
        )
        assert st == 201

        # Create 2 interventions:
        # 1) Pending intervention created before subsequent visits (simulated created_at via DB update after creation)
        st, i1 = _http_call(
            f"{base_url}/api/interventions",
            "POST",
            {
                "patient_id": pt_multi,
                "discharge_date": "2026-09-01",
                "intervention_type": "phone_call",
                "status": "pending",
                "notes": "Synthetic pending call",
            },
            care_h,
        )
        assert st == 201, i1
        created_interventions.append(i1["id"])
        # Backdate created_at so it precedes 2026-09-20
        from bson import ObjectId
        from datetime import datetime, timezone

        database["interventions"].update_one(
            {"_id": ObjectId(i1["id"])},
            {"$set": {"created_at": datetime(2026, 9, 6, 10, 0, tzinfo=timezone.utc)}},
        )

        # 2) Completed intervention without outcome? Schema requires outcome when completed via API,
        #    so create completed with outcome, plus an in_progress one with missing outcome.
        st, i2 = _http_call(
            f"{base_url}/api/interventions",
            "POST",
            {
                "patient_id": pt_multi,
                "discharge_date": "2026-09-01",
                "intervention_type": "medication_reconciliation",
                "status": "completed",
                "outcome": "patient_reached_adherent",
                "completion_date": "2026-09-08",
            },
            care_h,
        )
        assert st == 201, i2
        created_interventions.append(i2["id"])
        database["interventions"].update_one(
            {"_id": ObjectId(i2["id"])},
            {"$set": {"created_at": datetime(2026, 9, 6, 12, 0, tzinfo=timezone.utc)}},
        )

        # Generate 2 predictions for pt_multi
        st, _ = _http_call(
            f"{base_url}/api/patients/{pt_multi}/predict?visit_id={v1['visit_id']}",
            "POST",
            headers=clin_h,
        )
        assert st == 201
        st, _ = _http_call(
            f"{base_url}/api/patients/{pt_multi}/predict?visit_id={v4['visit_id']}",
            "POST",
            headers=clin_h,
        )
        assert st == 201

        # Restart uvicorn to verify MongoDB persistence
        proc.terminate()
        proc.wait(timeout=10)
        proc, base_url = _start_server(8012)

        st, clin_login_2 = _http_call(
            f"{base_url}/api/auth/login",
            "POST",
            {"email": clin_email, "password": pw},
        )
        assert st == 200
        clin_h2 = {"Authorization": f"Bearer {clin_login_2['access_token']}"}

        # Verify full Repeat-Visit Intelligence endpoint
        st, rvi = _http_call(
            f"{base_url}/api/patients/{pt_multi}/repeat-visit-intelligence",
            headers=clin_h2,
        )
        assert st == 200, rvi
        stats = rvi["statistics"]
        assert stats["total_hospital_visits"] == 4
        assert stats["total_admissions"] == 3
        assert stats["subsequent_visits"] == 3
        assert stats["recorded_readmissions"] == 1
        assert stats["undetermined_readmissions"] == 1
        assert stats["distinct_recorded_conditions"] == 2
        assert stats["average_visit_interval_days"] is not None
        assert stats["completed_interventions"] == 1
        assert stats["pending_interventions"] == 1
        assert stats["total_predictions"] == 2

        classifications = [
            c["readmission_classification"] for c in rvi["visit_classifications"]
        ]
        assert classifications == [
            "index_visit",
            "not_qualifying_encounter",
            "readmission_30d",
            "undetermined_missing_dates",
        ]

        # Conditions: Heart Failure (3, recurring), Diabetes (1, non-recurring)
        conds = rvi["condition_patterns"]["conditions"]
        assert conds[0]["condition"] == "Cardiovascular / Heart Failure"
        assert conds[0]["visit_count"] == 3
        assert conds[0]["is_recurring"] is True
        assert conds[1]["is_recurring"] is False

        # Intervention gaps
        gaps = rvi["intervention_gaps"]
        assert gaps["pending_before_subsequent_visit_count"] == 1
        assert gaps["completed_before_subsequent_visit_count"] == 1
        assert gaps["missing_outcome_count"] == 1

        # Timeline chronological ordering
        ts_list = [ev["timestamp"] for ev in rvi["journey_timeline"]]
        assert ts_list == sorted(ts_list)

        # Sub-endpoints
        for sub in [
            "visit-patterns",
            "condition-patterns",
            "intervention-gaps",
            "prediction-history",
            "journey-timeline",
        ]:
            st, _ = _http_call(
                f"{base_url}/api/patients/{pt_multi}/{sub}", headers=clin_h2
            )
            assert st == 200

        # Global Analytics Overview endpoint with filters
        st, overview = _http_call(
            f"{base_url}/api/analytics/repeat-visit-overview?min_visits=2&condition=Cardiovascular",
            headers=clin_h2,
        )
        assert st == 200, overview
        assert overview["patients_with_multiple_visits"] >= 1
        assert overview["confirmed_qualifying_readmissions"] >= 1
        assert any(p["patient_id"] == pt_multi for p in overview["patients"])

        # Audit events recorded
        assert (
            database["audit_events"].count_documents(
                {
                    "event_type": "repeat_visit_intelligence_viewed",
                    "resource_id": pt_multi,
                }
            )
            >= 1
        )
        assert (
            database["audit_events"].count_documents(
                {"event_type": "repeat_visit_overview_viewed"}
            )
            >= 1
        )
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        for pid in (pt_multi, pt_single):
            delete_visits_for_patient(pid)
            delete_patient_record(pid)
            database["prediction_results"].delete_many({"patient_id": pid})
            database["audit_events"].delete_many({"resource_id": pid})
        for iid in created_interventions:
            delete_intervention(iid)
        for uid in created_users:
            delete_user(uid)
        reset_security_state()
