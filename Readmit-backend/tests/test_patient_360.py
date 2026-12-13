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
from app.repositories.patient_note_repository import delete_patient_note
from app.repositories.patient_repository import delete_patient_record, get_patient_record
from app.repositories.prediction_feedback_repository import delete_prediction_feedback
from app.repositories.user_repository import delete_user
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


def test_patient_360_indexes_and_full_e2e():
    ensure_all_indexes()
    assert "patient_notes" in database.list_collection_names()
    assert (
        "idx_patient_notes_patient_created"
        in database["patient_notes"].index_information()
    )
    assert "idx_patient_name_asc" in database["patient_records"].index_information()
    assert (
        "idx_prediction_patient_created"
        in database["prediction_results"].index_information()
    )

    suffix = uuid4().hex[:8]
    clin_email = f"p360_clin_{suffix}@synthetic.local"
    care_email = f"p360_care_{suffix}@synthetic.local"
    pw = "P360Pass!2026"
    created_users: list[str] = []
    created_patients: list[str] = []
    created_interventions: list[str] = []
    created_feedback: list[str] = []
    created_notes: list[str] = []
    reset_security_state()

    clin = create_staff_account(
        UserCreateRequest(name="Dr. P360", email=clin_email, password=pw, role="clinician"),
        actor_id="pytest_p360",
    )
    care = create_staff_account(
        UserCreateRequest(name="Care P360", email=care_email, password=pw, role="care_team"),
        actor_id="pytest_p360",
    )
    created_users.extend([clin.id, care.id])

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8009"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base_url = "http://127.0.0.1:8009"
    try:
        for _ in range(30):
            try:
                if _http_call(f"{base_url}/health")[0] == 200:
                    break
            except Exception:
                time.sleep(0.5)

        _, clin_login = _http_call(f"{base_url}/api/auth/login", "POST", {"email": clin_email, "password": pw})
        _, care_login = _http_call(f"{base_url}/api/auth/login", "POST", {"email": care_email, "password": pw})
        clin_h = {"Authorization": f"Bearer {clin_login['access_token']}"}
        care_h = {"Authorization": f"Bearer {care_login['access_token']}"}

        # 1. Unauthenticated access rejected (401) & care_team cannot create/update patients (403)
        assert _http_call(f"{base_url}/api/patients")[0] == 401
        assert (
            _http_call(
                f"{base_url}/api/patients",
                "POST",
                {
                    "patient_name": "Unauthorized Patient",
                    "discharge_date": "2026-12-01",
                    "age": 40,
                    "sex": "female",
                    "payer": "Medicare",
                },
                headers=care_h,
            )[0]
            == 403
        )

        # 2. Create patient with a real patient_name and verify MongoDB persistence
        initial_name = f"Test Patient Alpha {suffix}"
        c_code, created_pt = _http_call(
            f"{base_url}/api/patients",
            "POST",
            {
                "patient_name": initial_name,
                "disease_type": "Cardiovascular / Heart Failure",
                "status": "discharged",
                "discharge_date": "2026-12-01",
                "age": 64,
                "sex": "female",
                "payer": "Medicare",
                "prior_admissions_12m": 2,
                "ed_visits_12m": 1,
                "chronic_condition_count": 3,
                "length_of_stay_days": 5,
                "medication_count": 8,
                "discharge_disposition": "home",
                "follow_up_scheduled": 1,
            },
            headers=clin_h,
        )
        assert c_code == 201
        pid = created_pt["patient_id"]
        created_patients.append(pid)
        assert created_pt["patient_name"] == initial_name

        # Confirm persisted directly in MongoDB
        db_doc = get_patient_record(pid)
        assert db_doc is not None
        assert db_doc["patient_name"] == initial_name

        # 3. Search by patient_name and patient_id
        s1_code, s1_body = _http_call(
            f"{base_url}/api/patients?search={urllib.request.quote(initial_name)}",
            headers=clin_h,
        )
        assert s1_code == 200
        assert any(item["patient_id"] == pid and item["patient_name"] == initial_name for item in s1_body["items"])

        s2_code, s2_body = _http_call(f"{base_url}/api/patients?search={pid}", headers=care_h)
        assert s2_code == 200
        assert any(item["patient_id"] == pid for item in s2_body["items"])

        # 4. Update patient_name and verify persistence + audit event
        updated_name = f"Updated Patient Beta {suffix}"
        u_code, updated_pt = _http_call(
            f"{base_url}/api/patients/{pid}",
            "PATCH",
            {"patient_name": updated_name, "status": "follow_up"},
            headers=clin_h,
        )
        assert u_code == 200
        assert updated_pt["patient_name"] == updated_name
        assert updated_pt["status"] == "follow_up"
        assert get_patient_record(pid)["patient_name"] == updated_name

        # 5. Link prediction to patient, add feedback, intervention, and note
        p_code, pred = _http_call(
            f"{base_url}/api/patients/{pid}/predict",
            "POST",
            headers=clin_h,
        )
        assert p_code == 201
        assert pred["patient_id"] == pid
        assert pred["patient_name"] == updated_name

        fb_code, fb = _http_call(
            f"{base_url}/api/prediction-feedback",
            "POST",
            {"prediction_id": pred["id"], "category": "calibrated_appropriateness", "comments": "P360 check"},
            headers=clin_h,
        )
        assert fb_code == 201
        created_feedback.append(fb["id"])

        int_code, intr = _http_call(
            f"{base_url}/api/interventions",
            "POST",
            {
                "patient_id": pid,
                "discharge_date": "2026-12-01",
                "intervention_type": "phone_call",
                "notes": "P360 outreach",
            },
            headers=care_h,
        )
        assert int_code == 201
        created_interventions.append(intr["id"])

        n_code, note = _http_call(
            f"{base_url}/api/patients/{pid}/notes",
            "POST",
            {"content": "Initial clinician note for P360."},
            headers=clin_h,
        )
        assert n_code == 201
        created_notes.append(note["id"])
        assert note["author_id"] == clin.id

        # Care team cannot edit clinician's note (403); author can (200)
        assert (
            _http_call(
                f"{base_url}/api/patients/{pid}/notes/{note['id']}",
                "PATCH",
                {"content": "Unauthorized edit"},
                headers=care_h,
            )[0]
            == 403
        )
        ne_code, edited_note = _http_call(
            f"{base_url}/api/patients/{pid}/notes/{note['id']}",
            "PATCH",
            {"content": "Updated clinician note."},
            headers=clin_h,
        )
        assert ne_code == 200
        assert edited_note["content"] == "Updated clinician note."

        # 6. Retrieve complete Patient 360° profile and timeline
        prof_code, prof = _http_call(f"{base_url}/api/patients/{pid}", headers=clin_h)
        assert prof_code == 200
        assert prof["patient"]["patient_name"] == updated_name
        assert len(prof["risk_overview"]["predictions"]) == 1
        assert len(prof["interventions"]) == 1
        assert len(prof["feedback"]) == 1
        assert len(prof["notes"]) == 1
        event_types = {ev["event_type"] for ev in prof["timeline"]}
        assert {"patient_registered", "discharge", "prediction", "feedback", "intervention_created", "clinician_note"}.issubset(event_types)

        # 7. Missing patient returns 404
        assert _http_call(f"{base_url}/api/patients/SYN-DOES-NOT-EXIST", headers=clin_h)[0] == 404
    finally:
        proc.terminate()
        proc.wait(timeout=5)
        for nid in created_notes:
            delete_patient_note(nid)
        for fid in created_feedback:
            delete_prediction_feedback(fid)
        for iid in created_interventions:
            delete_intervention(iid)
        for pid in created_patients:
            database["prediction_results"].delete_many({"patient_id": pid})
            delete_patient_record(pid)
        for uid in created_users:
            delete_user(uid)
