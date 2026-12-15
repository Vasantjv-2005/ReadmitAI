from datetime import timedelta
import http.cookiejar
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from uuid import uuid4

import jwt
import pytest

from app.core.database import database, ensure_all_indexes
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    reset_security_state,
    verify_password,
)
from app.repositories.audit_repository import list_audit_events
from app.repositories.intervention_repository import delete_intervention
from app.repositories.user_repository import (
    delete_user,
    get_user_by_email,
)
from app.schemas.auth import UserCreateRequest
from app.services.auth_service import create_staff_account


def _request(
    url: str,
    method: str = "GET",
    body: dict | None = None,
    headers: dict[str, str] | None = None,
    opener: urllib.request.OpenerDirector | None = None,
) -> tuple[int, dict | list | str]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    open_fn = opener.open if opener is not None else urllib.request.urlopen
    try:
        with open_fn(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, json.loads(raw) if raw else {}


def test_password_hashing_and_token_expiration():
    pw = "SyntheticStaffPass!2026"
    hashed = hash_password(pw)
    assert hashed != pw
    assert hashed.startswith("$argon2")
    assert verify_password(pw, hashed) is True
    assert verify_password("wrong-password", hashed) is False

    expired_token, _, _ = create_access_token(
        user_id="507f1f77bcf86cd799439011",
        role="clinician",
        expires_delta=timedelta(seconds=-5),
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(expired_token)


def test_users_index_and_full_auth_rbac_e2e():
    ensure_all_indexes()
    user_indexes = database["users"].index_information()
    assert "uniq_user_email_normalized" in user_indexes
    assert user_indexes["uniq_user_email_normalized"]["unique"] is True

    suffix = uuid4().hex[:8]
    admin_email = f"auth_test_admin_{suffix}@synthetic.local"
    clinician_email = f"auth_test_clinician_{suffix}@synthetic.local"
    care_email = f"auth_test_care_{suffix}@synthetic.local"
    admin_pw = "AdminPass!2026"
    staff_pw = "StaffPass!2026"

    created_user_ids: list[str] = []
    created_intervention_ids: list[str] = []
    reset_security_state()

    admin_user = create_staff_account(
        UserCreateRequest(
            name="Test Admin",
            email=f"  {admin_email.upper()}  ",
            password=admin_pw,
            role="admin",
        ),
        actor_id="pytest_setup",
    )
    created_user_ids.append(admin_user.id)

    # Confirm plaintext password is never stored in MongoDB
    stored_admin = get_user_by_email(admin_email)
    assert stored_admin is not None
    assert "password" not in stored_admin
    assert stored_admin["password_hash"] != admin_pw
    assert stored_admin["password_hash"].startswith("$argon2")

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8003"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base_url = "http://127.0.0.1:8003"
    try:
        for _ in range(30):
            try:
                status_code, _ = _request(f"{base_url}/health")
                if status_code == 200:
                    break
            except Exception:
                time.sleep(0.5)

        # 1. Unauthenticated access is denied (401)
        for method, path, payload in [
            ("GET", "/api/auth/me", None),
            ("GET", "/api/auth/users", None),
            ("GET", "/api/data/patients", None),
            ("GET", "/api/prioritization/weekly-call-list", None),
            ("GET", "/api/interventions", None),
            ("GET", "/api/audit/events", None),
            (
                "POST",
                "/api/predictions/predict",
                {
                    "age": 24,
                    "sex": "male",
                    "payer": "Medicare",
                    "prior_admissions_12m": 2,
                    "ed_visits_12m": 1,
                    "chronic_condition_count": 1,
                    "length_of_stay_days": 2,
                    "medication_count": 6,
                    "discharge_disposition": "home",
                    "follow_up_scheduled": 1,
                },
            ),
        ]:
            code, _ = _request(f"{base_url}{path}", method=method, body=payload)
            assert code == 401, f"Expected 401 for {method} {path}, got {code}"

        # 2. Invalid credentials & rate limiting
        code, body = _request(
            f"{base_url}/api/auth/login",
            method="POST",
            body={"email": admin_email, "password": "wrong"},
        )
        assert code == 401
        assert body["detail"] == "Invalid email or password."

        code_unknown, body_unknown = _request(
            f"{base_url}/api/auth/login",
            method="POST",
            body={"email": f"unknown_{suffix}@synthetic.local", "password": "wrong"},
        )
        assert code_unknown == 401
        assert body_unknown["detail"] == "Invalid email or password."

        # Trigger rate limit on unknown account
        for _ in range(4):
            _request(
                f"{base_url}/api/auth/login",
                method="POST",
                body={"email": f"unknown_{suffix}@synthetic.local", "password": "wrong"},
            )
        code_rl, _ = _request(
            f"{base_url}/api/auth/login",
            method="POST",
            body={"email": f"unknown_{suffix}@synthetic.local", "password": "wrong"},
        )
        assert code_rl == 429

        # 3. Successful admin login (also test cookie + CSRF)
        jar = http.cookiejar.CookieJar()
        cookie_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        code, login_data = _request(
            f"{base_url}/api/auth/login",
            method="POST",
            body={"email": admin_email, "password": admin_pw},
            opener=cookie_opener,
        )
        assert code == 200
        admin_token = login_data["access_token"]
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        csrf_cookie = next(
            (c.value for c in jar if c.name == "readmit_csrf_token"), None
        )
        assert csrf_cookie is not None

        # Cookie-authenticated POST without X-CSRF-Token must fail with 403
        code_no_csrf, _ = _request(
            f"{base_url}/api/auth/users",
            method="POST",
            body={
                "name": "CSRF Fail",
                "email": f"csrf_{suffix}@synthetic.local",
                "password": staff_pw,
                "role": "clinician",
            },
            opener=cookie_opener,
        )
        assert code_no_csrf == 403

        # 4. Admin creates clinician & care_team accounts, duplicate email rejected (409)
        code, clin_user = _request(
            f"{base_url}/api/auth/users",
            method="POST",
            body={
                "name": "Test Clinician",
                "email": clinician_email,
                "password": staff_pw,
                "role": "clinician",
            },
            headers=admin_headers,
        )
        assert code == 201
        created_user_ids.append(clin_user["id"])

        code_dup, _ = _request(
            f"{base_url}/api/auth/users",
            method="POST",
            body={
                "name": "Dup Clinician",
                "email": f"  {clinician_email.upper()} ",
                "password": staff_pw,
                "role": "clinician",
            },
            headers=admin_headers,
        )
        assert code_dup == 409

        code, care_user = _request(
            f"{base_url}/api/auth/users",
            method="POST",
            body={
                "name": "Test Care Team",
                "email": care_email,
                "password": staff_pw,
                "role": "care_team",
            },
            headers=admin_headers,
        )
        assert code == 201
        created_user_ids.append(care_user["id"])

        # Login clinician and care_team
        _, clin_login = _request(
            f"{base_url}/api/auth/login",
            method="POST",
            body={"email": clinician_email, "password": staff_pw},
        )
        clin_headers = {"Authorization": f"Bearer {clin_login['access_token']}"}

        _, care_login = _request(
            f"{base_url}/api/auth/login",
            method="POST",
            body={"email": care_email, "password": staff_pw},
        )
        care_headers = {"Authorization": f"Bearer {care_login['access_token']}"}

        # 5. RBAC allow/deny checks + existing functionality
        # Clinician: allowed on /auth/me, /data/patients, /predictions/predict, /prioritization/weekly-call-list, GET /interventions
        # Clinician: denied (403) on /auth/users, /audit/events, POST /data/seed, POST /interventions
        assert _request(f"{base_url}/api/auth/me", headers=clin_headers)[0] == 200
        assert _request(f"{base_url}/api/data/patients?limit=2", headers=clin_headers)[0] == 200
        pred_code, pred_body = _request(
            f"{base_url}/api/predictions/predict",
            method="POST",
            body={
                "age": 24,
                "sex": "male",
                "payer": "Medicare",
                "prior_admissions_12m": 2,
                "ed_visits_12m": 1,
                "chronic_condition_count": 1,
                "length_of_stay_days": 2,
                "medication_count": 6,
                "discharge_disposition": "home",
                "follow_up_scheduled": 1,
            },
            headers=clin_headers,
        )
        assert pred_code == 200
        assert "probability" in pred_body

        call_code, call_body = _request(
            f"{base_url}/api/prioritization/weekly-call-list",
            headers=clin_headers,
        )
        assert call_code == 200
        assert len(call_body["items"]) > 0

        assert _request(f"{base_url}/api/auth/users", headers=clin_headers)[0] == 403
        assert _request(f"{base_url}/api/audit/events", headers=clin_headers)[0] == 403
        assert _request(f"{base_url}/api/data/seed", method="POST", headers=clin_headers)[0] == 403
        assert (
            _request(
                f"{base_url}/api/interventions",
                method="POST",
                body={
                    "patient_id": call_body["items"][0]["patient_id"],
                    "discharge_date": call_body["items"][0]["discharge_date"],
                    "intervention_type": "phone_call",
                },
                headers=clin_headers,
            )[0]
            == 403
        )

        # Care team: allowed on weekly-call-list, GET/POST/PATCH /interventions; denied (403) on /data/patients, /predictions/predict, /auth/users
        assert _request(f"{base_url}/api/prioritization/weekly-call-list", headers=care_headers)[0] == 200
        assert _request(f"{base_url}/api/data/patients?limit=2", headers=care_headers)[0] == 403
        assert (
            _request(
                f"{base_url}/api/predictions/predict",
                method="POST",
                body={
                    "age": 24,
                    "sex": "male",
                    "payer": "Medicare",
                    "prior_admissions_12m": 2,
                    "ed_visits_12m": 1,
                    "chronic_condition_count": 1,
                    "length_of_stay_days": 2,
                    "medication_count": 6,
                    "discharge_disposition": "home",
                    "follow_up_scheduled": 1,
                },
                headers=care_headers,
            )[0]
            == 403
        )

        int_code, int_body = _request(
            f"{base_url}/api/interventions",
            method="POST",
            body={
                "patient_id": call_body["items"][0]["patient_id"],
                "discharge_date": call_body["items"][0]["discharge_date"],
                "intervention_type": "phone_call",
                "notes": "Care team auth test",
            },
            headers=care_headers,
        )
        assert int_code == 201
        created_intervention_ids.append(int_body["id"])

        patch_code, patch_body = _request(
            f"{base_url}/api/interventions/{int_body['id']}",
            method="PATCH",
            body={
                "status": "completed",
                "outcome": "follow_up_scheduled",
                "completion_date": "2026-12-02",
            },
            headers=care_headers,
        )
        assert patch_code == 200
        assert patch_body["status"] == "completed"

        # 6. Admin role change & deactivation, plus inactive user rejection
        role_code, role_body = _request(
            f"{base_url}/api/auth/users/{care_user['id']}/role",
            method="PATCH",
            body={"role": "clinician"},
            headers=admin_headers,
        )
        assert role_code == 200
        assert role_body["role"] == "clinician"

        deact_code, deact_body = _request(
            f"{base_url}/api/auth/users/{care_user['id']}/status",
            method="PATCH",
            body={"is_active": False},
            headers=admin_headers,
        )
        assert deact_code == 200
        assert deact_body["is_active"] is False

        # Deactivated user token is immediately rejected, and login is rejected
        assert _request(f"{base_url}/api/auth/me", headers=care_headers)[0] == 401
        inact_code, inact_body = _request(
            f"{base_url}/api/auth/login",
            method="POST",
            body={"email": care_email, "password": staff_pw},
        )
        assert inact_code == 401
        assert inact_body["detail"] == "Invalid email or password."

        # 7. Logout revokes Bearer token immediately
        logout_code, _ = _request(
            f"{base_url}/api/auth/logout",
            method="POST",
            headers=clin_headers,
        )
        assert logout_code == 200
        assert _request(f"{base_url}/api/auth/me", headers=clin_headers)[0] == 401

        # 8. Audit events verified (and contain no passwords or tokens)
        audit_code, events = _request(
            f"{base_url}/api/audit/events?limit=25",
            headers=admin_headers,
        )
        assert audit_code == 200
        event_types = {e["event_type"] for e in events}
        assert {
            "login_success",
            "login_failed",
            "staff_account_created",
            "staff_role_changed",
            "staff_status_changed",
            "logout",
        }.issubset(event_types)
        serialized_events = json.dumps(events)
        assert admin_pw not in serialized_events
        assert staff_pw not in serialized_events
        assert admin_token not in serialized_events

        # 9. Self-registration (/api/auth/register) requires hospital_name and official email for clinician
        assert (
            _request(
                f"{base_url}/api/auth/register",
                method="POST",
                body={
                    "name": "Missing Hospital",
                    "email": f"no_hosp_{suffix}@synthetic.local",
                    "password": staff_pw,
                    "role": "clinician",
                },
            )[0]
            == 422
        )
        assert (
            _request(
                f"{base_url}/api/auth/register",
                method="POST",
                body={
                    "name": "Personal Gmail",
                    "email": f"personal_{suffix}@gmail.com",
                    "password": staff_pw,
                    "role": "clinician",
                    "hospital_name": "City Clinic",
                },
            )[0]
            == 422
        )

        reg_email = f"auth_test_reg_{suffix}@synthetic.local"
        reg_jar = http.cookiejar.CookieJar()
        reg_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(reg_jar))
        reg_code, reg_data = _request(
            f"{base_url}/api/auth/register",
            method="POST",
            body={
                "name": "Self Registered",
                "email": reg_email,
                "password": staff_pw,
                "role": "clinician",
                "hospital_name": "Synthetic Heart Clinic",
            },
            opener=reg_opener,
        )
        assert reg_code == 201
        created_user_ids.append(reg_data["user"]["id"])
        assert reg_data["user"]["email_normalized"] == reg_email
        assert reg_data["user"]["hospital_name"] == "Synthetic Heart Clinic"
        assert _request(f"{base_url}/api/auth/me", opener=reg_opener)[0] == 200
        # Login requires matching hospital_name
        assert (
            _request(
                f"{base_url}/api/auth/login",
                method="POST",
                body={
                    "email": reg_email,
                    "password": staff_pw,
                    "hospital_name": "Wrong Clinic",
                },
            )[0]
            == 401
        )
        assert (
            _request(
                f"{base_url}/api/auth/login",
                method="POST",
                body={
                    "email": reg_email,
                    "password": staff_pw,
                    "hospital_name": "synthetic heart clinic",
                },
            )[0]
            == 200
        )
        assert (
            _request(
                f"{base_url}/api/auth/register",
                method="POST",
                body={
                    "name": "Duplicate",
                    "email": reg_email,
                    "password": staff_pw,
                    "role": "clinician",
                    "hospital_name": "Synthetic Heart Clinic",
                },
            )[0]
            == 409
        )
    finally:
        proc.terminate()
        proc.wait(timeout=5)
        for iid in created_intervention_ids:
            delete_intervention(iid)
        for uid in created_user_ids:
            delete_user(uid)
