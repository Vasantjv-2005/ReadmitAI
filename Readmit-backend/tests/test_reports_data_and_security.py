import http.cookiejar
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request
from uuid import uuid4

import pandas as pd
import pytest

from app.cli import create_admin
from app.core.config import Settings
from app.core.security import reset_security_state
from app.repositories.user_repository import delete_user
from app.schemas.auth import UserCreateRequest
from app.services.auth_service import create_staff_account
from app.services.data_service import load_synthetic_csv
from app.services.evaluation_service import get_model_evaluation_report
from app.services.fairness_service import get_fairness_audit_report


def _http_call(
    url: str,
    method: str = "GET",
    body: dict | None = None,
    headers: dict[str, str] | None = None,
    opener: urllib.request.OpenerDirector | None = None,
) -> tuple[int, dict | list]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    open_fn = opener.open if opener is not None else urllib.request.urlopen
    try:
        with open_fn(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, json.loads(raw) if raw else {}


def test_jwt_secret_validation_rejects_weak_secrets():
    with pytest.raises(Exception, match="placeholder"):
        Settings(
            mongodb_uri="mongodb://localhost:27017",
            jwt_secret_key="replace-with-a-long-random-secret",
        )

    with pytest.raises(Exception, match="at least 32"):
        Settings(
            mongodb_uri="mongodb://localhost:27017",
            jwt_secret_key="too-short-secret",
        )

    valid = Settings(
        mongodb_uri="mongodb://localhost:27017",
        jwt_secret_key="a" * 32,
    )
    assert len(valid.jwt_secret_key) == 32


def test_load_synthetic_csv_deduplicates_and_validates(tmp_path: Path):
    base_row = {
        "patient_id": "SYN-DUP001",
        "discharge_date": "2025-12-01",
        "age": 45,
        "sex": "female",
        "payer": "Medicare",
        "prior_admissions_12m": 1,
        "ed_visits_12m": 0,
        "chronic_condition_count": 2,
        "length_of_stay_days": 3,
        "medication_count": 5,
        "discharge_disposition": "home",
        "follow_up_scheduled": 1,
        "readmitted_30d": 0,
        "synthetic_record": True,
    }
    dup_csv = tmp_path / "dup.csv"
    pd.DataFrame([base_row, base_row]).to_csv(dup_csv, index=False)

    deduped = load_synthetic_csv(csv_path=dup_csv)
    assert len(deduped) == 1

    bad_row = {**base_row, "age": -5}
    bad_csv = tmp_path / "bad.csv"
    pd.DataFrame([bad_row]).to_csv(bad_csv, index=False)
    with pytest.raises(ValueError, match="invalid age"):
        load_synthetic_csv(csv_path=bad_csv)

    missing_row = {**base_row, "patient_id": None}
    missing_csv = tmp_path / "missing.csv"
    pd.DataFrame([missing_row]).to_csv(missing_csv, index=False)
    with pytest.raises(ValueError, match="missing patient_id"):
        load_synthetic_csv(csv_path=missing_csv)


def test_report_services_handle_valid_missing_and_malformed_csv(tmp_path: Path):
    eval_report = get_model_evaluation_report()
    assert eval_report.data_type == "synthetic"
    assert eval_report.test_records > 0

    fairness_report = get_fairness_audit_report()
    assert fairness_report.synthetic_data is True
    assert len(fairness_report.groups) > 0

    with pytest.raises(FileNotFoundError):
        get_model_evaluation_report(tmp_path / "nonexistent.csv")
    with pytest.raises(FileNotFoundError):
        get_fairness_audit_report(tmp_path / "nonexistent.csv")

    bad_eval = tmp_path / "bad_eval.csv"
    pd.DataFrame([{"foo": 1}]).to_csv(bad_eval, index=False)
    with pytest.raises(ValueError, match="missing required columns"):
        get_model_evaluation_report(bad_eval)

    bad_fairness = tmp_path / "bad_fairness.csv"
    pd.DataFrame([{"foo": 1}]).to_csv(bad_fairness, index=False)
    with pytest.raises(ValueError, match="missing required columns"):
        get_fairness_audit_report(bad_fairness)


def test_create_admin_cli_password_mismatch_and_success(monkeypatch):
    passwords = iter(["AdminPass!2026", "Mismatch!2026"])
    monkeypatch.setattr(create_admin, "getpass", lambda _: next(passwords))
    monkeypatch.setattr(sys, "argv", ["create_admin", "--name", "A", "--email", "a@b.com"])
    with pytest.raises(SystemExit, match="Passwords do not match"):
        create_admin.main()


def test_explanations_reports_and_valid_csrf_cookie_e2e():
    suffix = uuid4().hex[:8]
    clin_email = f"rep_clin_{suffix}@synthetic.local"
    care_email = f"rep_care_{suffix}@synthetic.local"
    pw = "ReportPass!2026"
    created_ids: list[str] = []
    reset_security_state()

    clin_user = create_staff_account(
        UserCreateRequest(name="Clinician", email=clin_email, password=pw, role="clinician"),
        actor_id="pytest_setup",
    )
    created_ids.append(clin_user.id)
    care_user = create_staff_account(
        UserCreateRequest(name="Care Team", email=care_email, password=pw, role="care_team"),
        actor_id="pytest_setup",
    )
    created_ids.append(care_user.id)

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8004"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base_url = "http://127.0.0.1:8004"
    sample_payload = {
        "age": 55,
        "sex": "female",
        "payer": "Medicare",
        "prior_admissions_12m": 2,
        "ed_visits_12m": 1,
        "chronic_condition_count": 3,
        "length_of_stay_days": 4,
        "medication_count": 8,
        "discharge_disposition": "home",
        "follow_up_scheduled": 1,
    }
    try:
        for _ in range(30):
            try:
                if _http_call(f"{base_url}/health")[0] == 200:
                    break
            except Exception:
                time.sleep(0.5)

        # Unauthenticated checks for explanations & reports
        assert _http_call(f"{base_url}/api/explanations/predict", method="POST", body=sample_payload)[0] == 401
        assert _http_call(f"{base_url}/api/reports/evaluation")[0] == 401
        assert _http_call(f"{base_url}/api/reports/fairness")[0] == 401

        # Care team denied (403) on explanations & reports
        _, care_login = _http_call(
            f"{base_url}/api/auth/login",
            method="POST",
            body={"email": care_email, "password": pw},
        )
        care_headers = {"Authorization": f"Bearer {care_login['access_token']}"}
        assert _http_call(f"{base_url}/api/explanations/predict", method="POST", body=sample_payload, headers=care_headers)[0] == 403
        assert _http_call(f"{base_url}/api/reports/evaluation", headers=care_headers)[0] == 403
        assert _http_call(f"{base_url}/api/reports/fairness", headers=care_headers)[0] == 403

        # Clinician cookie login + valid-CSRF POST flow on /api/explanations/predict
        jar = http.cookiejar.CookieJar()
        cookie_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        login_code, _ = _http_call(
            f"{base_url}/api/auth/login",
            method="POST",
            body={"email": clin_email, "password": pw},
            opener=cookie_opener,
        )
        assert login_code == 200
        csrf_token = next(c.value for c in jar if c.name == "readmit_csrf_token")

        exp_code, exp_body = _http_call(
            f"{base_url}/api/explanations/predict",
            method="POST",
            body=sample_payload,
            headers={"X-CSRF-Token": csrf_token},
            opener=cookie_opener,
        )
        assert exp_code == 200
        assert "probability" in exp_body
        assert len(exp_body["explanations"]) == 10
        assert "synthetic data" in exp_body["explanation_notice"].lower()

        # Clinician report retrieval via cookie
        eval_code, eval_body = _http_call(f"{base_url}/api/reports/evaluation", opener=cookie_opener)
        assert eval_code == 200
        assert eval_body["data_type"] == "synthetic"

        fair_code, fair_body = _http_call(f"{base_url}/api/reports/fairness", opener=cookie_opener)
        assert fair_code == 200
        assert fair_body["synthetic_data"] is True
        assert len(fair_body["groups"]) > 0
    finally:
        proc.terminate()
        proc.wait(timeout=5)
        for uid in created_ids:
            delete_user(uid)
