from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from uuid import uuid4

from fastapi import HTTPException

from app.core.database import database, ensure_all_indexes
from app.core.security import reset_security_state
from app.repositories.data_import_job_repository import delete_data_import_job
from app.repositories.model_version_repository import (
    delete_model_version,
    get_active_model_version,
)
from app.repositories.patient_repository import count_patient_records
from app.repositories.prediction_feedback_repository import delete_prediction_feedback
from app.repositories.prediction_repository import get_prediction_result_by_id
from app.repositories.user_repository import delete_user
from app.schemas.auth import UserCreateRequest
from app.schemas.model_version import ModelVersionCreate, ModelVersionStatusUpdate
from app.services import data_import_job_service
from app.services.auth_service import create_staff_account
from app.services.model_version_service import (
    change_model_version_status,
    register_model_version,
)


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
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, json.loads(raw) if raw else {}


def test_new_collection_indexes_exist():
    ensure_all_indexes()
    mv_idx = database["model_versions"].index_information()
    assert "uniq_model_name_version" in mv_idx
    assert mv_idx["uniq_model_name_version"]["unique"] is True
    assert "uniq_active_model_per_name" in mv_idx
    assert mv_idx["uniq_active_model_per_name"]["unique"] is True

    fb_idx = database["prediction_feedback"].index_information()
    assert "idx_feedback_prediction_created" in fb_idx
    assert "idx_feedback_status_created" in fb_idx

    job_idx = database["data_import_jobs"].index_information()
    assert "uniq_import_job_id" in job_idx
    assert job_idx["uniq_import_job_id"]["unique"] is True
    assert "idx_import_job_status_submitted" in job_idx


def test_registry_feedback_and_import_jobs_e2e():
    suffix = uuid4().hex[:8]
    admin_email = f"feat_admin_{suffix}@synthetic.local"
    clin_email = f"feat_clin_{suffix}@synthetic.local"
    care_email = f"feat_care_{suffix}@synthetic.local"
    pw = "FeaturePass!2026"
    created_users: list[str] = []
    created_versions: list[str] = []
    created_feedback: list[str] = []
    created_jobs: list[str] = []
    reset_security_state()

    for name, email, role in [
        ("Feat Admin", admin_email, "admin"),
        ("Feat Clinician", clin_email, "clinician"),
        ("Feat Care", care_email, "care_team"),
    ]:
        u = create_staff_account(
            UserCreateRequest(name=name, email=email, password=pw, role=role),
            actor_id="pytest_setup",
        )
        created_users.append(u.id)

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8006"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base_url = "http://127.0.0.1:8006"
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

        # --- FEATURE 1: Model Version Registry ---
        assert _http_call(f"{base_url}/api/model-versions")[0] == 401
        assert _http_call(f"{base_url}/api/model-versions", headers=care_h)[0] == 403
        assert (
            _http_call(
                f"{base_url}/api/model-versions",
                "POST",
                {"model_name": "readmission_model_calibrated", "version": f"1.0.{suffix}"},
                headers=clin_h,
            )[0]
            == 403
        )

        # Register v1 active, then v2 draft -> activate v2 (auto-deprecates v1)
        v1_ver = f"1.0.{suffix}"
        v2_ver = f"2.0.{suffix}"
        c1, mv1 = _http_call(
            f"{base_url}/api/model-versions",
            "POST",
            {
                "model_name": "readmission_model_calibrated",
                "version": v1_ver,
                "status": "active",
                "notes": "Initial test version",
            },
            headers=admin_h,
        )
        assert c1 == 201
        created_versions.append(mv1["id"])

        # Duplicate version rejected (409)
        c_dup, _ = _http_call(
            f"{base_url}/api/model-versions",
            "POST",
            {"model_name": "readmission_model_calibrated", "version": v1_ver},
            headers=admin_h,
        )
        assert c_dup == 409

        c2, mv2 = _http_call(
            f"{base_url}/api/model-versions",
            "POST",
            {
                "model_name": "readmission_model_calibrated",
                "version": v2_ver,
                "status": "draft",
            },
            headers=admin_h,
        )
        assert c2 == 201
        created_versions.append(mv2["id"])

        act_code, mv2_active = _http_call(
            f"{base_url}/api/model-versions/{mv2['id']}/status",
            "PATCH",
            {"status": "active"},
            headers=admin_h,
        )
        assert act_code == 200
        assert mv2_active["status"] == "active"

        # v1 must now be deprecated
        _, mv1_after = _http_call(f"{base_url}/api/model-versions/{mv1['id']}", headers=clin_h)
        assert mv1_after["status"] == "deprecated"

        # Archive v1, then invalid transition archived -> active must fail (400)
        arch_code, _ = _http_call(
            f"{base_url}/api/model-versions/{mv1['id']}/status",
            "PATCH",
            {"status": "archived"},
            headers=admin_h,
        )
        assert arch_code == 200
        bad_mv_trans, _ = _http_call(
            f"{base_url}/api/model-versions/{mv1['id']}/status",
            "PATCH",
            {"status": "active"},
            headers=admin_h,
        )
        assert bad_mv_trans == 400

        # Prediction traceability: new prediction records active version v2_ver
        p_code, _ = _http_call(
            f"{base_url}/api/predictions/predict",
            "POST",
            {
                "age": 48,
                "sex": "female",
                "payer": "Medicare",
                "prior_admissions_12m": 1,
                "ed_visits_12m": 0,
                "chronic_condition_count": 2,
                "length_of_stay_days": 3,
                "medication_count": 5,
                "discharge_disposition": "home",
                "follow_up_scheduled": 1,
            },
            headers=clin_h,
        )
        assert p_code == 200

        _, mon_page = _http_call(f"{base_url}/api/monitoring/predictions?limit=1", headers=admin_h)
        latest_pred = mon_page["items"][0]
        assert latest_pred["model_version"] == v2_ver

        # --- FEATURE 2: Prediction Feedback ---
        assert _http_call(f"{base_url}/api/prediction-feedback")[0] == 401
        assert _http_call(f"{base_url}/api/prediction-feedback", headers=care_h)[0] == 403

        # Nonexistent prediction rejected (404)
        missing_fb_code, _ = _http_call(
            f"{base_url}/api/prediction-feedback",
            "POST",
            {
                "prediction_id": "507f1f77bcf86cd799439011",
                "category": "overestimated_risk",
            },
            headers=clin_h,
        )
        assert missing_fb_code == 404

        fb_code, fb = _http_call(
            f"{base_url}/api/prediction-feedback",
            "POST",
            {
                "prediction_id": latest_pred["id"],
                "category": "calibrated_appropriateness",
                "comments": "Synthetic review note",
            },
            headers=clin_h,
        )
        assert fb_code == 201
        created_feedback.append(fb["id"])
        assert fb["review_status"] == "submitted"
        assert fb["prediction_id"] == latest_pred["id"]

        # List & get by ID
        list_fb_code, fb_list = _http_call(
            f"{base_url}/api/prediction-feedback?prediction_id={latest_pred['id']}",
            headers=clin_h,
        )
        assert list_fb_code == 200
        assert any(item["id"] == fb["id"] for item in fb_list["items"])

        # Status transition: clinician denied (403), admin allowed (200), invalid resolved -> submitted (400)
        assert (
            _http_call(
                f"{base_url}/api/prediction-feedback/{fb['id']}/status",
                "PATCH",
                {"review_status": "acknowledged"},
                headers=clin_h,
            )[0]
            == 403
        )
        ack_code, fb_ack = _http_call(
            f"{base_url}/api/prediction-feedback/{fb['id']}/status",
            "PATCH",
            {"review_status": "acknowledged"},
            headers=admin_h,
        )
        assert ack_code == 200
        assert fb_ack["review_status"] == "acknowledged"

        res_code, fb_res = _http_call(
            f"{base_url}/api/prediction-feedback/{fb['id']}/status",
            "PATCH",
            {"review_status": "resolved"},
            headers=admin_h,
        )
        assert res_code == 200
        assert fb_res["review_status"] == "resolved"

        bad_fb_trans, _ = _http_call(
            f"{base_url}/api/prediction-feedback/{fb['id']}/status",
            "PATCH",
            {"review_status": "submitted"},
            headers=admin_h,
        )
        assert bad_fb_trans == 400

        # --- FEATURE 3: Data Import Jobs ---
        assert _http_call(f"{base_url}/api/data-import-jobs")[0] == 401
        assert _http_call(f"{base_url}/api/data-import-jobs", headers=care_h)[0] == 403
        assert (
            _http_call(
                f"{base_url}/api/data-import-jobs",
                "POST",
                {"dataset_label": "test_ds"},
                headers=clin_h,
            )[0]
            == 403
        )

        # Create job -> running -> failed (requires error_summary)
        j_code, job = _http_call(
            f"{base_url}/api/data-import-jobs",
            "POST",
            {"dataset_label": f"synthetic_batch_{suffix}"},
            headers=admin_h,
        )
        assert j_code == 201
        created_jobs.append(job["job_id"])
        assert job["status"] == "pending"

        # Failed without error_summary -> 422
        assert (
            _http_call(
                f"{base_url}/api/data-import-jobs/{job['job_id']}",
                "PATCH",
                {"status": "failed"},
                headers=admin_h,
            )[0]
            == 422
        )

        run_code, job_run = _http_call(
            f"{base_url}/api/data-import-jobs/{job['job_id']}",
            "PATCH",
            {"status": "running"},
            headers=admin_h,
        )
        assert run_code == 200
        assert job_run["status"] == "running"
        assert job_run["started_at"] is not None

        fail_code, job_fail = _http_call(
            f"{base_url}/api/data-import-jobs/{job['job_id']}",
            "PATCH",
            {"status": "failed", "error_summary": "Simulated validation failure"},
            headers=admin_h,
        )
        assert fail_code == 200
        assert job_fail["status"] == "failed"
        assert job_fail["error_summary"] == "Simulated validation failure"

        # Invalid transition failed -> completed -> 400
        assert (
            _http_call(
                f"{base_url}/api/data-import-jobs/{job['job_id']}",
                "PATCH",
                {"status": "completed"},
                headers=admin_h,
            )[0]
            == 400
        )

        # Integrated synthetic seed job (limit=10 for fast E2E verification)
        seed_job_code, seed_job = _http_call(
            f"{base_url}/api/data-import-jobs/run-synthetic-seed?dataset_label=e2e_seed_{suffix}&limit=10",
            "POST",
            headers=admin_h,
        )
        assert seed_job_code == 201
        created_jobs.append(seed_job["job_id"])
        assert seed_job["status"] == "completed"
        assert seed_job["total_rows_read"] == 10
        assert seed_job["existing_count"] == 10

        # List & get job
        get_j_code, get_j = _http_call(
            f"{base_url}/api/data-import-jobs/{seed_job['job_id']}",
            headers=clin_h,
        )
        assert get_j_code == 200
        assert get_j["job_id"] == seed_job["job_id"]
    finally:
        proc.terminate()
        proc.wait(timeout=5)
        for jid in created_jobs:
            delete_data_import_job(jid)
        for fid in created_feedback:
            delete_prediction_feedback(fid)
        for vid in created_versions:
            delete_model_version(vid)
        for uid in created_users:
            delete_user(uid)


def test_concurrent_activation_historical_traceability_and_import_failures(monkeypatch):
    suffix = uuid4().hex[:8]
    model_name = f"concurrent_model_{suffix}"
    created_versions: list[str] = []
    created_jobs: list[str] = []

    try:
        # 1. Concurrent activation of two versions for the same model_name
        v_a = register_model_version(
            ModelVersionCreate(model_name=model_name, version="1.0.0", status="draft"),
            actor_id="pytest_conc",
        )
        v_b = register_model_version(
            ModelVersionCreate(model_name=model_name, version="2.0.0", status="draft"),
            actor_id="pytest_conc",
        )
        created_versions.extend([v_a.id, v_b.id])

        def _activate(vid: str) -> str:
            try:
                res = change_model_version_status(
                    vid,
                    ModelVersionStatusUpdate(status="active"),
                    actor_id="pytest_conc",
                )
                return f"ok:{res.status}"
            except HTTPException as exc:
                return f"err:{exc.status_code}"

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(_activate, [v_a.id, v_b.id]))

        assert all(o.startswith("ok:") or o == "err:409" for o in outcomes)
        active_count = database["model_versions"].count_documents(
            {"model_name": model_name, "status": "active"}
        )
        assert active_count <= 1
        assert get_active_model_version(model_name) is not None

        # 2. Failed synthetic seed job records 'failed' and never stays 'running'
        before_count = count_patient_records()
        monkeypatch.setattr(
            data_import_job_service,
            "seed_patient_records_from_csv",
            lambda limit=None: (_ for _ in ()).throw(ValueError("bad column")),
        )
        failed_job = data_import_job_service.run_synthetic_seed_job(
            dataset_label=f"fail_test_{suffix}",
            actor_id="pytest_fail",
        )
        created_jobs.append(failed_job.job_id)
        assert failed_job.status == "failed"
        assert failed_job.completed_at is not None
        assert "Dataset validation failed" in (failed_job.error_summary or "")

        # 3. Patient records count remains unchanged
        assert count_patient_records() == before_count
    finally:
        for jid in created_jobs:
            delete_data_import_job(jid)
        for vid in created_versions:
            delete_model_version(vid)


def test_historical_prediction_traceability_unchanged_after_deprecation():
    suffix = uuid4().hex[:8]
    admin_email = f"hist_admin_{suffix}@synthetic.local"
    pw = "HistPass!2026"
    created_users: list[str] = []
    created_versions: list[str] = []
    reset_security_state()

    admin = create_staff_account(
        UserCreateRequest(name="Hist Admin", email=admin_email, password=pw, role="admin"),
        actor_id="pytest_hist",
    )
    created_users.append(admin.id)

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8007"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base_url = "http://127.0.0.1:8007"
    sample_payload = {
        "age": 50,
        "sex": "male",
        "payer": "Medicare",
        "prior_admissions_12m": 1,
        "ed_visits_12m": 1,
        "chronic_condition_count": 2,
        "length_of_stay_days": 3,
        "medication_count": 5,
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

        _, login = _http_call(f"{base_url}/api/auth/login", "POST", {"email": admin_email, "password": pw})
        headers = {"Authorization": f"Bearer {login['access_token']}"}

        # Register v1 active, make prediction P1
        _, mv1 = _http_call(
            f"{base_url}/api/model-versions",
            "POST",
            {"model_name": "readmission_model_calibrated", "version": f"h1.{suffix}", "status": "active"},
            headers=headers,
        )
        created_versions.append(mv1["id"])
        assert _http_call(f"{base_url}/api/predictions/predict", "POST", sample_payload, headers=headers)[0] == 200
        _, page1 = _http_call(f"{base_url}/api/monitoring/predictions?limit=1", headers=headers)
        p1_id = page1["items"][0]["id"]
        assert page1["items"][0]["model_version"] == f"h1.{suffix}"

        # Register v2 active (deprecating v1), make prediction P2
        _, mv2 = _http_call(
            f"{base_url}/api/model-versions",
            "POST",
            {"model_name": "readmission_model_calibrated", "version": f"h2.{suffix}", "status": "active"},
            headers=headers,
        )
        created_versions.append(mv2["id"])
        assert _http_call(f"{base_url}/api/predictions/predict", "POST", sample_payload, headers=headers)[0] == 200

        # Verify P1 in MongoDB still has h1.{suffix} unchanged
        p1_doc = get_prediction_result_by_id(p1_id)
        assert p1_doc is not None
        assert p1_doc["model_version"] == f"h1.{suffix}"
    finally:
        proc.terminate()
        proc.wait(timeout=5)
        for vid in created_versions:
            delete_model_version(vid)
        for uid in created_users:
            delete_user(uid)
