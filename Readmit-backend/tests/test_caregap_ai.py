import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from uuid import uuid4

from app.core.database import database, ensure_all_indexes
from app.core.security import reset_security_state
from app.repositories.care_gap_repository import (
    delete_patient_care_gaps_and_notifications,
)
from app.repositories.discharge_followup_repository import (
    delete_patient_followup_records,
)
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


def _start_server(port: int = 8013) -> tuple[subprocess.Popen, str]:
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


def test_caregap_ai_full_e2e():
    ensure_all_indexes()
    for col_name in (
        "discharge_followups",
        "care_followup_tasks",
        "care_gaps",
        "care_notifications",
    ):
        assert col_name in database.list_collection_names()

    reset_security_state()
    suffix = uuid4().hex[:8]
    clin_email = f"cg_clin_{suffix}@readmit.local"
    care_email = f"cg_care_{suffix}@readmit.local"
    pw = f"CareGap!{suffix}"
    pt_id = f"SYN-CG-{suffix.upper()}"
    created_users: list[str] = []

    proc, base_url = _start_server(8013)
    try:
        clin = create_staff_account(
            UserCreateRequest(
                name="CareGap Clinician",
                email=clin_email,
                password=pw,
                role="clinician",
            ),
            actor_id="pytest_caregap",
        )
        care = create_staff_account(
            UserCreateRequest(
                name="CareGap Coordinator",
                email=care_email,
                password=pw,
                role="care_team",
            ),
            actor_id="pytest_caregap",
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

        # 1. Auth & RBAC checks
        assert _http_call(f"{base_url}/api/care-gaps")[0] == 401
        assert (
            _http_call(f"{base_url}/api/care-gaps/detect", "POST", headers=care_h)[0]
            == 403
        )

        # 2. Create synthetic patient + discharged visit + non-discharged visit
        st, _ = _http_call(
            f"{base_url}/api/patients",
            "POST",
            {
                "patient_id": pt_id,
                "patient_name": f"CareGap Patient {suffix}",
                "disease_type": "Cardiovascular / Heart Failure",
                "status": "discharged",
                "discharge_date": "2026-11-01",
                "age": 72,
                "sex": "female",
                "payer": "Medicare",
                "prior_admissions_12m": 3,
                "ed_visits_12m": 2,
                "chronic_condition_count": 4,
                "length_of_stay_days": 6,
                "medication_count": 10,
                "discharge_disposition": "home_health",
                "follow_up_scheduled": 0,
            },
            clin_h,
        )
        assert st == 201

        st, v_admitted = _http_call(
            f"{base_url}/api/patients/{pt_id}/visits",
            "POST",
            {
                "visit_date": "2026-11-10",
                "department": "Cardiology",
                "reason_for_visit": "Ongoing admission",
                "admission_status": "admitted",
            },
            clin_h,
        )
        assert st == 201

        # Reject discharge plan for non-discharged visit
        st, _ = _http_call(
            f"{base_url}/api/discharge-followups",
            "POST",
            {
                "patient_id": pt_id,
                "visit_id": v_admitted["visit_id"],
                "discharge_date": "2026-11-10",
                "followup_due_date": "2026-11-15",
            },
            clin_h,
        )
        assert st == 400

        # Record a real discharged visit
        st, v_discharged = _http_call(
            f"{base_url}/api/patients/{pt_id}/visits",
            "POST",
            {
                "visit_date": "2026-11-01",
                "discharge_date": "2026-11-05",
                "department": "Cardiology",
                "reason_for_visit": "Heart failure stabilization",
                "admission_status": "discharged",
                "discharge_disposition": "home_health",
                "length_of_stay_days": 4,
            },
            clin_h,
        )
        assert st == 201

        # 3. Create Discharge Follow-up Plan (and reject duplicate)
        st, plan = _http_call(
            f"{base_url}/api/discharge-followups",
            "POST",
            {
                "patient_id": pt_id,
                "visit_id": v_discharged["visit_id"],
                "discharge_date": "2026-11-05",
                "discharge_summary_ref": f"SUM-{suffix}",
                "assigned_staff_id": clin.id,
                "followup_due_date": "2026-11-10",
                "required_activities": [
                    "followup_appointment_scheduling",
                    "post_discharge_phone_call",
                    "medication_reconciliation_review",
                    "discharge_instruction_acknowledgement",
                ],
            },
            clin_h,
        )
        assert st == 201, plan
        plan_id = plan["plan_id"]

        st, dup_plan = _http_call(
            f"{base_url}/api/discharge-followups",
            "POST",
            {
                "patient_id": pt_id,
                "visit_id": v_discharged["visit_id"],
                "discharge_date": "2026-11-05",
                "followup_due_date": "2026-11-10",
            },
            clin_h,
        )
        assert st == 409

        # 4. Create tasks:
        # - Overdue follow-up phone call (assigned to clin.id, due 2020-01-01)
        # - Incomplete medication reconciliation (unassigned, due 2020-01-02)
        # - Missing appointment & discharge acknowledgement (intentionally omitted from tasks!)
        idem_task = f"tsk-idem-{suffix}"
        st, t_call = _http_call(
            f"{base_url}/api/care-followup-tasks",
            "POST",
            {
                "discharge_plan_id": plan_id,
                "patient_id": pt_id,
                "task_category": "post_discharge_phone_call",
                "description": "48-hour post-discharge phone call",
                "assigned_staff_id": clin.id,
                "due_date": "2020-01-01",
                "priority": "high",
                "idempotency_key": idem_task,
            },
            clin_h,
        )
        assert st == 201, t_call
        assert t_call["is_overdue"] is True

        # Idempotent replay prevents duplicate task
        st, t_call_dup = _http_call(
            f"{base_url}/api/care-followup-tasks",
            "POST",
            {
                "discharge_plan_id": plan_id,
                "patient_id": pt_id,
                "task_category": "post_discharge_phone_call",
                "description": "48-hour post-discharge phone call",
                "assigned_staff_id": clin.id,
                "due_date": "2020-01-01",
                "priority": "high",
                "idempotency_key": idem_task,
            },
            clin_h,
        )
        assert st == 201
        assert t_call_dup["task_id"] == t_call["task_id"]
        assert t_call_dup["idempotent_replay"] is True

        st, t_med = _http_call(
            f"{base_url}/api/care-followup-tasks",
            "POST",
            {
                "discharge_plan_id": plan_id,
                "patient_id": pt_id,
                "task_category": "medication_reconciliation_review",
                "description": "Review discharge medication list",
                "due_date": "2020-01-02",
                "priority": "high",
            },
            clin_h,
        )
        assert st == 201, t_med

        # 5. Run CareGap detection (twice to verify no duplicate gaps/notifications!)
        st, det1 = _http_call(
            f"{base_url}/api/care-gaps/detect?patient_id={pt_id}",
            "POST",
            headers=clin_h,
        )
        assert st == 200, det1
        assert det1["newly_overdue_tasks"] >= 2
        assert det1["gaps_created"] >= 4
        categories_found = {g["gap_category"] for g in det1["gaps"]}
        assert "overdue_followup_call" in categories_found
        assert "incomplete_medication_review" in categories_found
        assert "unassigned_followup_task" in categories_found
        assert "missing_appointment" in categories_found
        assert "missing_discharge_acknowledgement" in categories_found
        assert all(g["priority_reason"] for g in det1["gaps"])

        st, det2 = _http_call(
            f"{base_url}/api/care-gaps/detect?patient_id={pt_id}",
            "POST",
            headers=clin_h,
        )
        assert st == 200
        assert det2["gaps_created"] == 0
        assert det2["notifications_created"] == 0

        # 6. Complete task -> automatically resolves its linked open care gap(s)
        st, completed = _http_call(
            f"{base_url}/api/care-followup-tasks/{t_call['task_id']}/complete",
            "POST",
            {"completion_notes": "Spoke with patient; follow-up confirmed."},
            care_h,
        )
        assert st == 200, completed
        assert completed["status"] == "completed"
        assert completed["completed_by"] == care.id

        # Manually resolve one remaining gap
        open_med_gap = next(
            g
            for g in det1["gaps"]
            if g["gap_category"] == "missing_discharge_acknowledgement"
        )
        st, resolved = _http_call(
            f"{base_url}/api/care-gaps/{open_med_gap['gap_id']}/resolve",
            "POST",
            {"resolution_notes": "Signed discharge sheet uploaded."},
            clin_h,
        )
        assert st == 200
        assert resolved["status"] == "resolved"

        # 7. Restart FastAPI to verify MongoDB persistence
        proc.terminate()
        proc.wait(timeout=10)
        proc, base_url = _start_server(8013)

        st, clin_login2 = _http_call(
            f"{base_url}/api/auth/login",
            "POST",
            {"email": clin_email, "password": pw},
        )
        assert st == 200
        clin_h2 = {"Authorization": f"Bearer {clin_login2['access_token']}"}

        # Verify Patient 360 CareGap endpoint
        st, p_cg = _http_call(
            f"{base_url}/api/patients/{pt_id}/care-gaps",
            headers=clin_h2,
        )
        assert st == 200, p_cg
        assert p_cg["task_progress"]["completed"] >= 1
        assert len(p_cg["coordination_timeline"]) >= 4

        # Verify Dashboard Analytics & Notifications
        st, ov = _http_call(
            f"{base_url}/api/analytics/care-gap-overview?patient_id={pt_id}",
            headers=clin_h2,
        )
        assert st == 200
        assert ov["total_active_gaps"] >= 2
        assert ov["resolved_gaps"] >= 2
        assert ov["completed_tasks"] >= 1

        st, overdue_ep = _http_call(
            f"{base_url}/api/analytics/overdue-followups",
            headers=clin_h2,
        )
        assert st == 200
        assert "overdue_tasks" in overdue_ep

        st, trends_ep = _http_call(
            f"{base_url}/api/analytics/care-gap-trends",
            headers=clin_h2,
        )
        assert st == 200
        assert "care_gap_trends" in trends_ep

        st, notifs = _http_call(f"{base_url}/api/notifications", headers=clin_h2)
        assert st == 200
        assert len(notifs) >= 1
        st, read_res = _http_call(
            f"{base_url}/api/notifications/{notifs[0]['notification_id']}/read",
            "POST",
            headers=clin_h2,
        )
        assert st == 200
        assert read_res["is_read"] is True

        # Audit events recorded
        assert (
            database["audit_events"].count_documents(
                {
                    "event_type": {
                        "$in": [
                            "discharge_plan_created",
                            "followup_task_created",
                            "followup_task_completed",
                            "care_gap_detected",
                            "care_gap_resolved",
                        ]
                    }
                }
            )
            >= 5
        )
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        delete_patient_care_gaps_and_notifications(pt_id)
        delete_patient_followup_records(pt_id)
        delete_visits_for_patient(pt_id)
        delete_patient_record(pt_id)
        for uid in created_users:
            delete_user(uid)
        reset_security_state()
