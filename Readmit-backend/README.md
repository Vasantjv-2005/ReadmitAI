# ReadmitAI Backend

FastAPI + MongoDB backend prototype for 30-day hospital readmission risk scoring, weekly follow-up prioritization, outreach intervention tracking, evaluation/fairness reporting, and staff RBAC.

> **Synthetic-Data & Prototype Notice**: This project uses simulated discharge records (`SYN-XXXXXX`) and a model trained on synthetic labels. It is **not** clinically validated, does not establish real-world clinical performance or fairness, and must **not** be used for patient-care decisions.

---

## 1. Requirements & Installation

- Python 3.13+
- MongoDB (Atlas or local `mongod`)

```bash
cd Readmit-backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## 2. Environment Variables & Safe Secret Generation

Copy `.env.example` to `.env` (never commit `.env` to source control):

```bash
cp .env.example .env
```

Generate a strong `JWT_SECRET_KEY` (at least 32 characters; required at startup):

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Key environment variables:
- `MONGODB_URI`: MongoDB connection string
- `MONGODB_DATABASE`: Database name (`readmit_ai`)
- `JWT_SECRET_KEY`: Signing secret for HS256 access tokens (no insecure default; startup fails if missing, placeholder, or `< 32` chars)
- `ACCESS_TOKEN_EXPIRE_MINUTES`: Short-lived access token lifetime (`15`)
- `LOGIN_RATE_LIMIT_ATTEMPTS` / `LOGIN_RATE_LIMIT_WINDOW_SECONDS`: Login rate limit (`5` attempts per `300` seconds)
- `APP_ENV`: `development` or `production` (`Secure` cookies enabled in `production`)

---

## 3. MongoDB Setup & Collections

The `readmit_ai` database uses eight collections:
1. `patient_records` — synthetic discharge records (runtime source of truth; seeded idempotently from `app/data/readmission_records.csv`)
2. `prediction_results` — non-clinical prediction probabilities and model metadata (omits submitted input features)
3. `interventions` — follow-up outreach actions linked by `(patient_id, discharge_date)`
4. `audit_events` — non-PII operational and security audit logs
5. `users` — staff accounts with Argon2id `password_hash`, `role`, and unique `email_normalized`
6. `model_versions` — registered model versions, lifecycle status, and single-active-per-model constraint
7. `prediction_feedback` — staff review feedback linked to `prediction_results` by `prediction_id`
8. `data_import_jobs` — ingestion job tracking (`pending` → `running` → `completed` / `failed`) for synthetic CSV imports

---

## 4. Starting the API & Creating the First Admin

Start the FastAPI server from `Readmit-backend`:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Create the initial `admin` account securely (public self-registration is disabled):

```bash
python -m app.cli.create_admin --name "Admin User" --email "admin@example.org"
```

---

## 5. Available Endpoints & RBAC

See [AUTH_SETUP.md](AUTH_SETUP.md) for full cookie/CSRF and Bearer authentication details.

- **Public**: `GET /health`, `POST /api/auth/login`, `POST /api/auth/logout`
- **Any authenticated staff (`admin`, `clinician`, `care_team`)**: `GET /api/auth/me`, `GET /api/prioritization/weekly-call-list`, `GET /api/interventions`, `GET /api/interventions/outcomes/summary`, `GET /api/interventions/history/{patient_id}`
- **`admin`, `clinician`**: `POST /api/predictions/predict`, `POST /api/explanations/predict`, `GET /api/data/patients`, `GET /api/reports/evaluation`, `GET /api/reports/fairness`, `GET /api/monitoring/summary`, `GET /api/model-versions`, `GET /api/model-versions/{version_id}`, `POST /api/prediction-feedback`, `GET /api/prediction-feedback`, `GET /api/prediction-feedback/{feedback_id}`, `GET /api/data-import-jobs`, `GET /api/data-import-jobs/{job_id}`
- **`admin`, `care_team`**: `POST /api/interventions`, `PATCH /api/interventions/{intervention_id}`
- **`admin` only**: `POST /api/auth/users`, `GET /api/auth/users`, `PATCH /api/auth/users/{user_id}/status`, `PATCH /api/auth/users/{user_id}/role`, `GET /api/audit/events`, `POST /api/data/seed`, `GET /api/monitoring/predictions`, `POST /api/model-versions`, `PATCH /api/model-versions/{version_id}/status`, `PATCH /api/prediction-feedback/{feedback_id}/status`, `POST /api/data-import-jobs`, `POST /api/data-import-jobs/run-synthetic-seed`, `PATCH /api/data-import-jobs/{job_id}`

---

## 6. Model Version Registry, Prediction Feedback & Data Import Jobs

### Model Version Registry (`model_versions`)
- **Statuses & Transitions**: `draft` → `active` / `archived`; `active` → `deprecated` / `archived`; `deprecated` → `active` / `archived`; `archived` is terminal.
- **Single-Active Constraint**: Partial unique index `uniq_active_model_per_name` (`model_name`, `partialFilterExpression={"status": "active"}`) ensures at most one `active` version per `model_name`. New predictions automatically record the active `model_version` from `model_versions` (or fallback `"1.0.0"` if none is registered).
- **Indexes**: `uniq_model_name_version`, `uniq_active_model_per_name`, `idx_model_status_created`.

### Prediction Feedback (`prediction_feedback`)
- **Categories**: `calibrated_appropriateness`, `overestimated_risk`, `underestimated_risk`, `data_quality_concern`, `other`.
- **Review Statuses & Transitions**: `submitted` → `acknowledged` / `resolved`; `acknowledged` → `resolved`; `resolved` is terminal.
- **Validation**: `prediction_id` must reference an existing `prediction_results` document (`404` otherwise).
- **Indexes**: `idx_feedback_prediction_created`, `idx_feedback_status_created`, `idx_feedback_reviewer_created`.

### Data Import Jobs (`data_import_jobs`)
- **Statuses & Transitions**: `pending` → `running` / `failed`; `running` → `completed` / `failed`; `completed` and `failed` are terminal. Failed jobs require a safe `error_summary`.
- **Workflow**: `POST /api/data-import-jobs/run-synthetic-seed` executes `seed_patient_records_from_csv()` synchronously and records `total_rows_read`, `inserted_count`, `existing_count`, and timestamps.
- **Indexes**: `uniq_import_job_id`, `idx_import_job_status_submitted`, `idx_import_job_submitted_desc`.

---

## 7. Model Monitoring & Intervention Outcome Tracking

### Model Monitoring
- **`GET /api/monitoring/summary`** (`admin`, `clinician`): Aggregates prediction counts, min/max/mean score summary, 5 score distribution bins (`0.0-0.2` through `0.8-1.0`), `model_name` / `model_version` (`1.0.0`, defined in `app/services/prediction_service.py`), daily counts, non-PII data-quality warning counts (`extreme_age`, `extended_length_of_stay`, `high_medication_count`, `high_prior_admissions`), and aggregate `prediction_failed` / `prediction_validation_failed` counts over `[start_date, end_date]`.
- **`GET /api/monitoring/predictions`** (`admin` only): Paginated list of non-PII prediction monitoring records from `prediction_results`.
- **Indexes**: `prediction_results` adds `idx_model_name_created_at` (`model_name`, `created_at` desc).
- **Interpretation**: Operational statistics on synthetic-data predictions only; score distribution shifts do not prove model drift or clinical degradation.

### Intervention Outcome Tracking
- **Statuses & Valid Transitions**:
  - `pending` → `in_progress`, `completed`, `unreachable`, `cancelled`
  - `in_progress` → `completed`, `unreachable`, `cancelled`
  - `unreachable` → `in_progress`, `completed`, `cancelled`
  - `completed` and `cancelled` are terminal.
- **Outcome Fields**:
  - `outcome`: `follow_up_scheduled`, `patient_reached_adherent`, `barriers_identified`, `declined_follow_up`, `unable_to_reach`, `cancelled_other`
  - `completion_date`: `YYYY-MM-DD` (required when `status == "completed"`, cannot be in the future, disallowed for non-completed statuses)
  - `notes`: short operational note (max 300 chars; do not enter patient-identifying or sensitive clinical details)
- **Endpoints**:
  - `GET /api/interventions/outcomes/summary` (`admin`, `clinician`, `care_team`) — aggregate counts by `status`, `outcome`, and `intervention_type` (descriptive only; does not establish causality).
  - `GET /api/interventions/history/{patient_id}` (`admin`, `clinician`, `care_team`) — chronological outreach/outcome history for a synthetic `patient_id`.
- **Indexes**: `interventions` adds `idx_intervention_outcome_completion` (`outcome`, `completion_date` desc).

---

## 7. Report Generation & Retrieval

Generate synthetic-data evaluation and fairness CSVs:

```bash
python -m app.reports.model_evaluation
python -m app.ml.fairness_audit
```

Retrieve them via authenticated endpoints (`admin` or `clinician`):
- `GET /api/reports/evaluation`
- `GET /api/reports/fairness`

---

## 8. Running Tests

```bash
pytest -v
```

To run only the monitoring and intervention outcome tests:

```bash
pytest -v tests/test_monitoring_and_outcomes.py
```

---

## 9. Known Limitations & Production Requirements

- **In-memory rate limiting & token revocation**: Suitable for single-instance development; multi-worker/multi-instance deployments require a shared store such as Redis.
- **No refresh tokens**: Short-lived access tokens require re-authentication after expiry.
- **HTTPS**: Deploy behind TLS with `APP_ENV=production` so `HttpOnly` auth cookies enforce `Secure`.
- **Synthetic data only**: Model outputs and reports are for demonstration/development and are not clinically validated.

## CareGap AI — Intelligent Discharge Follow-up Monitoring

### Collections & Indexes
- `discharge_followups`: `uniq_plan_id`, `uniq_patient_discharge_visit` `(patient_id, discharge_date, visit_id)`, `idx_plan_patient_discharge`, `idx_plan_status_due`, `idx_plan_staff`, `idx_plan_created`.
- `care_followup_tasks`: `uniq_task_id`, `uniq_plan_task_idempotency` (partial on string `idempotency_key`), `idx_task_patient_due`, `idx_task_plan_id`, `idx_task_staff_status`, `idx_task_status_due`, `idx_task_created`.
- `care_gaps`: `uniq_gap_id`, `uniq_open_care_gap` (partial on `status == "open"`), `idx_gap_patient_status`, `idx_gap_severity_status`, `idx_gap_staff`, `idx_gap_due_date`, `idx_gap_created`.
- `care_notifications`: `uniq_notification_id`, `uniq_unread_notification_dedup` (partial on `is_read == False`), `idx_notif_recipient_read`.

### API Endpoints
- **Discharge Follow-ups**: `POST /api/discharge-followups`, `GET /api/discharge-followups`, `GET /api/discharge-followups/{plan_id}`, `PATCH /api/discharge-followups/{plan_id}`
- **Follow-up Tasks**: `POST /api/care-followup-tasks`, `GET /api/care-followup-tasks`, `GET /api/care-followup-tasks/{task_id}`, `PATCH /api/care-followup-tasks/{task_id}`, `POST /api/care-followup-tasks/{task_id}/complete`
- **Care Gaps & Analytics**: `GET /api/care-gaps`, `GET /api/care-gaps/{gap_id}`, `GET /api/patients/{patient_id}/care-gaps`, `POST /api/care-gaps/detect`, `POST /api/care-gaps/{gap_id}/resolve`, `GET /api/analytics/care-gap-overview`, `GET /api/analytics/overdue-followups`, `GET /api/analytics/care-gap-trends`
- **Notifications**: `GET /api/notifications`, `POST /api/notifications/{notification_id}/read`, `POST /api/notifications/read-all`

### Detection, Priority & Scheduler Notes
- **Task statuses**: `pending`, `in_progress`, `completed`, `overdue` (computed when `due_date < today`), `cancelled`.
- **Gap categories**: `missing_appointment`, `overdue_followup_call`, `incomplete_medication_review`, `missing_discharge_acknowledgement`, `unresolved_followup_task`, `unassigned_followup_task`, `repeated_care_gap`.
- **Priority rules**: Deterministic rules combining overdue duration, task priority, latest `prediction_results` score, repeat `patient_visits` count, and pending `interventions`; every gap includes `priority_reason`.
- **Scheduler**: Single-instance FastAPI `lifespan` background loop (`CARE_GAP_SCHEDULER_ENABLED=true`, `CARE_GAP_SCHEDULER_INTERVAL_SECONDS=300`). In multi-worker deployments, disable the in-process loop on workers and run detection via a dedicated worker/cron to avoid duplicate work.


## Pharmacy & Medication Billing (Razorpay)

### Collections & Indexes
- `medication_catalog`: `uniq_medicine_id`, `uniq_medicine_identity`, `idx_med_active_name`
- `pharmacy_orders`: `uniq_order_number`, `uniq_order_idempotency`, `idx_order_patient_created`, `idx_order_visit`, `idx_order_payment_status`, `idx_order_pharmacist`
- `pharmacy_order_items`: `idx_item_order_id`, `idx_item_patient`
- `pharmacy_invoices`: `uniq_invoice_number`, `uniq_invoice_order_id`, `idx_invoice_patient`
- `pharmacy_payments`: `uniq_payment_reference`, `uniq_razorpay_order_id`, `uniq_razorpay_payment_id` (partial), `idx_payment_patient`, `idx_payment_order`
- `pharmacy_inventory` & `pharmacy_stock_movements`: `uniq_med_batch`, `idx_inv_med_stock`, `idx_mov_med_created`, `idx_mov_order`
- `pharmacy_webhook_events`: `uniq_webhook_event_key`

### Environment Variables (`.env`)
- `RAZORPAY_MODE=test` (`test` or `live`)
- `RAZORPAY_KEY_ID=` (public test/live key ID)
- `RAZORPAY_KEY_SECRET=` (server-only secret; never expose to frontend)
- `RAZORPAY_WEBHOOK_SECRET=` (server-only webhook signing secret)

### Key Endpoints
- Patient selection: `GET /api/pharmacy/patients/search`, `GET /api/pharmacy/patients/{patient_id}`
- Catalogue & inventory: `POST/GET /api/pharmacy/medicines`, `PATCH /api/pharmacy/medicines/{medicine_id}`, `POST /api/pharmacy/inventory/adjust`
- Orders & invoices: `POST/GET /api/pharmacy/orders`, `PATCH /api/pharmacy/orders/{order_id}/cancel`, `GET /api/pharmacy/orders/{order_id}/invoice`
- Razorpay: `POST /api/pharmacy/payments/create-order`, `POST /api/pharmacy/payments/verify`, `POST /api/pharmacy/payments/fail`, `POST /api/pharmacy/payments/webhook`, `POST /api/pharmacy/payments/{payment_id}/refund` (`admin` only)
- Patient 360° & reports: `GET /api/patients/{patient_id}/pharmacy`, `GET /api/pharmacy/reports`
