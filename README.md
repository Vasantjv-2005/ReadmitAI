# ReadmitAI — Complete A–Z Platform Guide & Architecture Reference

ReadmitAI is a full-stack hospital readmission risk prediction, care-team outreach prioritization, and clinical operations prototype built with **Next.js 16 (React 19 + TypeScript)**, **FastAPI + MongoDB**, and an **H3 30-Day Readmission Risk ML pipeline**.

> **Synthetic-Data & Prototype Notice**: ReadmitAI uses synthetic/de-identified records (`SYN-*`, `IPD-*`) and models trained on synthetic labels. Predicted readmission probabilities are statistical estimates—not clinical diagnoses or emergency triage scores—and must **not** be used for real patient-care decisions.

---

## Table of Contents
1. [Repository Structure](#1-repository-structure)
2. [User Roles & RBAC Matrix](#2-user-roles--rbac-matrix)
3. [Risk Bands, Color Coding & Outreach Capacity Policy](#3-risk-bands-color-coding--outreach-capacity-policy)
4. [Complete Feature Breakdown](#4-complete-feature-breakdown)
5. [Frontend Analysis (`Readmit-frontend/`)](#5-frontend-analysis-readmit-frontend)
6. [Backend Analysis (`Readmit-backend/`)](#6-backend-analysis-readmit-backend)
7. [Competition ML Pipeline Analysis (`competition/`)](#7-competition-ml-pipeline-analysis-competition)
8. [MongoDB Collections & Private File Storage](#8-mongodb-collections--private-file-storage)
9. [Security & Audit Controls](#9-security--audit-controls)
10. [Environment Variables Reference](#10-environment-variables-reference)
11. [Local Setup, Admin CLI & Seeding](#11-local-setup-admin-cli--seeding)
12. [Testing & Verification Guide](#12-testing--verification-guide)

---

## 1. Repository Structure

```text
Readmit-AI/
├── README.md                                  # This A-Z documentation
├── Readmit-frontend/                          # Next.js 16 App Router + TypeScript UI
│   ├── app/                                   # App Router pages, layout, globals.css
│   ├── components/                            # Feature views & UI components
│   ├── lib/                                   # Frontend utilities
│   ├── public/                                # Static assets (logo.png, icons)
│   └── package.json                           # Frontend dependencies & scripts
├── Readmit-backend/                           # FastAPI + MongoDB + ML API
│   ├── app/
│   │   ├── api/                               # Auth dependencies & 21 route modules
│   │   ├── cli/                               # Admin creation CLI (create_admin.py)
│   │   ├── core/                              # Config, MongoDB client/indexes, security
│   │   ├── data/                              # Synthetic CSV datasets
│   │   ├── ml/                                # Training, calibration, fairness audit
│   │   ├── reports/                           # Evaluation & fairness report scripts/CSVs
│   │   ├── repositories/                      # 17 MongoDB repository modules
│   │   ├── schemas/                           # 16 Pydantic v2 schema modules
│   │   ├── services/                          # 22 business logic service modules
│   │   └── main.py                            # FastAPI entrypoint & router registration
│   ├── models/                                # Serialized joblib models
│   ├── storage/medical_documents/             # Private uploaded medical files
│   ├── tests/                                 # 16 pytest test suites
│   ├── .env.example                           # Complete environment template
│   └── requirements.txt                       # Python dependencies
└── competition/
    └── H3_30Day_Readmission_Risk/
        ├── implementation/                    # End-to-end H3 ML & prioritization pipeline
        ├── H3_30Day_Readmission_Risk/         # Challenge dataset & reference files
        └── score.json                         # Evaluation summary
```

---

## 2. User Roles & RBAC Matrix

ReadmitAI enforces role-based access control on both frontend navigation and every FastAPI endpoint:

| Role | Primary Access |
|---|---|
| `admin` | Full access: Overview, Emergency Queue, AI Risk & Priority, Risk & Explainability, Patients & 360°, Repeat-Visit Intelligence, CareGap AI, Pharmacy & Tablets, Weekly Call List, Interventions, Monitoring & Reports, H3 Competition, Admin Console (Users, Models, Imports, Audit Logs). |
| `clinician` | Overview, Emergency Queue, AI Risk & Priority, Risk & Explainability, Patients & 360° (create/edit/visit/predict/notes/documents), Repeat-Visit Intelligence, CareGap AI, Pharmacy (view), Weekly Call List, Interventions, Monitoring & Reports, H3 Competition. *(Clinician registration blocks personal email domains like `@gmail.com` and requires a hospital/clinic name.)* |
| `care_team` | Overview, Emergency Queue, AI Risk & Priority, Patients & 360° (view/notes/documents), CareGap AI, Weekly Call List, Interventions (create/update), H3 Competition. |
| `nurse` | Overview, Emergency Queue, AI Risk & Priority, Patients (view/documents), CareGap AI, Weekly Call List, Interventions, Alert Notifications. |
| `pharmacist` | Overview, Patients, Pharmacy & Tablets (catalog, inventory, orders, Razorpay checkout, receipts), Alert Notifications. *(Denied sensitive contact/emergency details.)* |
| `patient` | Patient Self-Service Portal (`/my-reports`): sign in with Patient ID or email; view **only their own** visit count, admissions, allergies, ongoing treatments, medical history, and **published** medical reports/prescriptions. |

---

## 3. Risk Bands, Color Coding & Outreach Capacity Policy

### Risk Percentage Color Coding
Applied consistently across **AI Risk & Priority**, **Risk & Explainability**, **Patient Directory**, **Patient 360°**, **Weekly Call List**, **Repeat-Visit Intelligence**, **H3 Competition**, and **Dashboard**:

| Risk Score | Band | UI Color | Accessible Label |
|---:|---|---|---|
| `≥ 80%` | **Critical** | Crimson (`#991b1b`) | `Critical` |
| `60% – 79%` | **High** | Red (`#dc2626`) | `High` |
| `30% – 59%` | **Moderate** | Amber (`#d97706`) | `Moderate` |
| `< 30%` | **Low** | **Green** (`#16a34a`) | `Low` |

### Team Capacity & Week 1 / Week 2 Division
Outreach capacity is modeled at **50 calls/week** (**2 Nurses [20 each] + 1 Pharmacist [10]**):
- **Week 1 (Within 1 week · Max 50)**: Top 50 active patients ranked by risk & policy priority (`CALL_FIRST` for `≥ 60%` risk, `CALL_NEXT` for `30–59%`).
- **Week 2 (Within 2 weeks · Next 50)**: Ranks 51–100 (`CALL_NEXT` · `Call within 2 weeks`).
- **Week 3+ / Routine**: Patients beyond 100 or `< 30%` low-risk / completed (`CALL_LATER`).

---

## 4. Complete Feature Breakdown

1. **AI Patient Risk Prediction & Prioritization (`/ai-prioritization`)**
   - Unified ranked queue combining MongoDB `patient_records` and **all H3 patients** (`competition_h3_prioritization` + `competition_h3_predictions`), sorted by risk rate.
   - Five sections: **1. Overview**, **2. Patient Risk Analysis**, **3. Smart Call Priority**, **4. Patient History**, **5. Follow-up Tracking**.
   - Filters: Priority (`CALL_FIRST`, `CALL_NEXT`, `CALL_LATER`), Call Window (`Week 1`, `Week 2`, `Week 3+`, `Routine`), Risk Band (`Critical`, `High`, `Moderate`, `Low`), Follow-up Status, Discharge Date Range, and Search.
   - Priority Explanation Drawer: SHAP contributing factors, operational/clinical policy reasons, scheduled call date, `PatientContactCard` (with inline **Add/Edit Phone Number** persisted via `PATCH /api/patients/{patient_id}/contact` for both `SYN-*` and `IPD-*` records), contact history, and **Record Contact Attempt** form (unsuccessful calls keep the patient in the queue and increment attempt count).
   - Consistent `CALL_FIRST` classification for `>= 60%` rounded risk (`High` / `Critical`) in Week 1.
2. **Risk & Explainability (`/predict`)**
   - Load an existing patient or enter a new profile (including **Mobile number** and **Alternate phone number**).
   - Generates calibrated 30-day readmission probability + directional feature contributions.
   - Displays **Patient Contact Details** (`PatientContactCard`) with **Call Patient**, **Copy Phone Number**, **Email Patient**, and **Book Follow-up Appointment** buttons (all audit-logged).
3. **Patients & Patient 360° (`/patients`, `/patients/[id]`)**
   - **Risk-Tier Directory Sorting**: Hospital Patients are sorted automatically by risk tier (`Critical > High > Moderate > Low`) and risk score descending.
   - Create/edit patients with contact info (`primary_phone`, `alternate_phone`, `email`, `emergency_contact_*`, `current_address`), photo, and clinical fields.
   - **Visit Statistics**: Total Visits, Total Admissions, Previous Readmissions, Confirmed 30-Day Readmissions, Most Recent Visit, Most Recent Discharge.
   - **Medical History Tab**: Chronological records with date and authoritative source (`patient_records`, `patient_visits`, `pharmacy_orders`, `appointments`, `medical_documents`), plus allergies and ongoing treatments.
   - Record visits, score predictions, manage clinician notes, and view CareGap/Pharmacy/Reports/Timeline tabs.
4. **Patient Self-Service (`/my-reports`)**
   - Strict ownership check (`current_user.patient_id` only).
   - Displays patient's own total visits, admissions, allergies, ongoing treatments, chronological medical history, notifications, and inline preview/download of **published** medical reports.
5. **CareGap AI & Post-Discharge Diet Plans (`/caregap`)**
   - Detects post-discharge care gaps, tracks overdue follow-up tasks, runs periodic background checks (`care_gap_scheduler.py`), and dispatches in-app notifications (with 15-second live polling and click-to-navigate alert bell).
   - **Disease-Based Post-Discharge Diet Plans**: Creating a discharge follow-up plan or running a CareGap scan automatically generates a tailored recovery diet plan (recommended foods, foods to avoid, and meal/hydration tips) based on the patient's primary condition (Cardiovascular/Heart Failure, Diabetes/Endocrine, Renal/Kidney, Respiratory/COPD, Post-Surgical, Infectious/Sepsis, or general discharge).
6. **Weekly Call List (`/call-list`)**
   - Refreshes automatically on the latest 7-day discharge window.
   - **Page 1** prioritizes **Critical & High** risk patients (`>= 60%`) only; **Page 2** displays the secondary High/Moderate follow-up list; Low-risk records (`< 30%`) are separated into the Normal Records section.
7. **Emergency Overflow Queue (`/emergencies`)**
   - Independent from the Weekly Top-50 routine cap so acute cases are never rejected. Supports new/existing patient registration, clinical triage assessment, workload-aware staff assignment, escalation, resolution, and live multi-field filtering (search, priority, status, department, staff, date range).
8. **Pharmacy & Tablets (`/pharmacy`)**
   - MongoDB-backed medicine catalog (`medication_catalog`), batch inventory adjustments, patient cart & automatic INR billing, Razorpay checkout/webhook verification, manual payment completion, and printable receipts.
9. **H3 Competition (`/competition-h3`)**
   - Sync H3 pipeline outputs to MongoDB, inspect **Monday Morning Call List (Max 50 / Week)**, jump directly to **AI Risk & Priority** (full list or per-patient), inspect SHAP drivers, fairness audits, and export weekly CSV reports.
10. **Monitoring, Feedback & Admin (`/monitoring`, `/admin`)**
    - Personalized `Good Morning, Dr. {name}` dashboard greeting, score histograms, daily prediction trends, evaluation & fairness reports, model version lifecycle (`draft` → `active` → `deprecated` → `archived`), prediction feedback workflow, data import jobs, staff user management, and audit log viewer.

---

## 5. Frontend Analysis (`Readmit-frontend/`)

- **Stack**: Next.js `16.4.6` (App Router, Turbopack), React `19`, TypeScript `5.7.3`, SWR `2.5.1`, Lucide icons, Tailwind CSS v4 + custom design tokens in [app/globals.css](file:///f:/Vasant/Readmit-AI/Readmit-frontend/app/globals.css).
- **Scripts** (`package.json`): `dev`, `build`, `start`, `lint`, `typecheck` (`tsc --noEmit`).
- **Component & Utility Files**:
  - [components/readmit-app.tsx](file:///f:/Vasant/Readmit-AI/Readmit-frontend/components/readmit-app.tsx)
  - [components/ai-prioritization-view.tsx](file:///f:/Vasant/Readmit-AI/Readmit-frontend/components/ai-prioritization-view.tsx)
  - [components/emergency-queue-view.tsx](file:///f:/Vasant/Readmit-AI/Readmit-frontend/components/emergency-queue-view.tsx)
  - [components/patient-contact-card.tsx](file:///f:/Vasant/Readmit-AI/Readmit-frontend/components/patient-contact-card.tsx)
  - [components/competition-h3-view.tsx](file:///f:/Vasant/Readmit-AI/Readmit-frontend/components/competition-h3-view.tsx)
  - [components/medical-reports-view.tsx](file:///f:/Vasant/Readmit-AI/Readmit-frontend/components/medical-reports-view.tsx)
  - [components/ui/risk-meter.tsx](file:///f:/Vasant/Readmit-AI/Readmit-frontend/components/ui/risk-meter.tsx)
  - [components/ui/button.tsx](file:///f:/Vasant/Readmit-AI/Readmit-frontend/components/ui/button.tsx)
  - [lib/clinical-formatters.ts](file:///f:/Vasant/Readmit-AI/Readmit-frontend/lib/clinical-formatters.ts)

---

## 6. Backend Analysis (`Readmit-backend/`)

### API Routers (Registered in `app/main.py`)
| Router | Prefix | Purpose |
|---|---|---|
| `health` | `/` | Health & DB connectivity checks |
| `auth` | `/api/auth` | Login, Patient ID login, Register, Logout, Me, Staff user management |
| `audit` | `/api/audit` | Audit log querying |
| `predictions` | `/api/predictions` | Calibrated 30-day risk prediction + optional patient persistence |
| `explanations` | `/api/explanations` | Directional feature contributions |
| `prioritization` | `/api/prioritization` | Weekly call list, normal records, AI priority queue, detail & contact attempts |
| `patients` | `/api/patients` | Patient CRUD, Patient 360°, `/me/history`, `/contact`, `/contact-actions`, visits, notes, timeline |
| `visits` | `/api/visits` | Hospital visit dashboard summary & recent visits |
| `repeat_visit_intelligence` | `/api/repeat-visits` | Cohort & patient-level repeat-visit analytics |
| `discharge_followups` | `/api/discharge-followups`, `/api/care-followup-tasks` | Discharge plans & follow-up task lifecycle |
| `care_gaps` | `/api/care-gaps`, `/api/analytics`, `/api/notifications` | CareGap detection, resolution, trends, notifications |
| `interventions` | `/api/interventions` | Care-team intervention CRUD & outcome summary |
| `pharmacy` | `/api/pharmacy` | Medicine catalog, inventory, orders, Razorpay checkout & webhooks |
| `appointments` | `/api/appointments` | Cal.com booking & webhook sync |
| `medical_documents` | `/api/medical-documents` | Staff upload/publish/archive, patient `/my-reports`, secure download |
| `competition_h3` | `/api/v1/competition/h3` | H3 sync, weekly call list, SHAP explain, fairness, CSV export |
| `monitoring` | `/api/monitoring` | Prediction summary, histogram, daily trend, logs |
| `reports` | `/api/reports` | Evaluation & fairness reports |
| `model_versions` | `/api/model-versions` | Model registry & lifecycle transitions |
| `prediction_feedback` | `/api/prediction-feedback` | Clinician feedback submission & review |
| `data_import_jobs` | `/api/data-import-jobs` | Synthetic data seeding & import job tracking |

### ML & Reporting (`app/ml/`, `app/reports/`)
- `ml/train.py`, `ml/calibrate.py`, `ml/fairness_audit.py`
- `models/readmission_model.joblib`, `models/readmission_model_calibrated.joblib`
- `reports/model_evaluation.py`, `reports/model_evaluation.csv`, `reports/fairness_audit.csv`

---

## 7. Competition ML Pipeline Analysis (`competition/`)

Located in `competition/H3_30Day_Readmission_Risk/implementation/`:
- `config/settings.py` — pipeline configuration & thresholds.
- `data/audit.py` & `audit_report.json` — schema & missingness audit.
- `preprocessing/cleaner.py` — deterministic cleaning & imputation.
- `features/engineer.py` — clinical/utilization feature engineering.
- `validation/splits.py` — leak-free temporal/patient-grouped splits.
- `models/train_and_evaluate.py` — model training, calibration & OOF predictions (`models/artifacts/h3_best_model.joblib`, `train_oof_predictions.csv`).
- `explainability/shap_explainer.py` & `shap_summary.json` — global & local SHAP attributions.
- `fairness/fairness_audit.py` & `fairness_report.json` — demographic subgroup fairness metrics.
- `evaluation/scorer.py` & `evaluation_report.json` — AUROC/PR-AUC/Brier/calibration evaluation.
- `prioritization/weekly_top50.py` — Monday Morning Call List (Max 50 / Week) generator.
- `interventions/care_gap_and_interventions.py` — care-gap flags & suggested interventions.
- `submission/H3_predictions.csv` & `submission/validator.py` — submission file & format validator.

---

## 8. MongoDB Collections & Private File Storage

- **MongoDB Collections**:
  - `users`, `audit_logs`
  - `patient_records`, `patient_visits`, `patient_notes`
  - `prediction_results`, `prediction_feedback`, `model_versions`, `data_import_jobs`
  - `interventions`, `discharge_followups`, `care_followup_tasks`, `care_gaps`, `care_notifications`
  - `medication_catalog`, `pharmacy_inventory`, `pharmacy_orders`
  - `appointments`, `medical_documents`
  - `competition_h3_evaluations`, `competition_h3_predictions`, `competition_h3_prioritization`, `competition_h3_fairness_audits`, `competition_h3_interventions`
- **Private Storage**:
  - Uploaded medical documents (`.pdf`, `.jpg`, `.jpeg`, `.png`, max 10 MB) are stored in `Readmit-backend/storage/medical_documents/` (never exposed via public static URLs; served only after RBAC/ownership + magic-byte checks).

---

## 9. Security & Audit Controls

- **Authentication**: HS256 JWT in `HttpOnly` cookies (`SameSite=Lax`, `Secure` in production) + CSRF token validation + login rate limiting (`5` attempts / `300s`).
- **Strict Ownership**: Patient self-service endpoints (`/api/patients/me/history`, `/api/medical-documents/my-reports`, `/api/medical-documents/{id}/download`) resolve identity from `current_user.patient_id` and never trust URL/query overrides.
- **File Upload Hardening**: Extension allowlist, MIME check, 10 MB size limit, and magic-byte signature verification (`%PDF-`, JPEG `\xff\xd8\xff`, PNG `\x89PNG`).
- **Audit Trail**: Sensitive contact views, call/copy/email/appointment actions, outreach attempts, document uploads/publishes/downloads, patient edits, and auth events are logged to `audit_logs` without leaking PII in log metadata.

---

## 10. Environment Variables Reference

From [Readmit-backend/.env.example](file:///f:/Vasant/Readmit-AI/Readmit-backend/.env.example):

| Variable | Description | Default / Example |
|---|---|---|
| `APP_NAME`, `APP_ENV`, `DEBUG`, `API_PREFIX` | App metadata & environment | `ReadmitAI`, `development`, `false`, `/api` |
| `HOST`, `PORT`, `CORS_ORIGINS` | Server bind & allowed frontend origin | `0.0.0.0`, `8000`, `http://localhost:3000` |
| `WEEKLY_CALL_LIMIT` | Weekly outreach cap | `50` |
| `DATA_DIR`, `MODEL_DIR` | Synthetic CSV & joblib model paths | `app/data`, `models` |
| `MONGODB_URI`, `MONGODB_DATABASE` | MongoDB connection string & DB name | `readmit_ai` |
| `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES` | Token signing (`≥ 32` chars required) | `HS256`, `15` |
| `LOGIN_RATE_LIMIT_ATTEMPTS`, `LOGIN_RATE_LIMIT_WINDOW_SECONDS` | Brute-force protection | `5`, `300` |
| `CARE_GAP_SCHEDULER_ENABLED`, `CARE_GAP_SCHEDULER_INTERVAL_SECONDS`, `CARE_GAP_APPROACHING_DAYS` | Background CareGap monitor | `true`, `300`, `2` |
| `RAZORPAY_MODE`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `RAZORPAY_PAYMENT_PAGE_URL` | Razorpay pharmacy billing | `test` |
| `FRONTEND_BASE_URL` | Base URL for redirects/links | `http://localhost:3000` |
| `CALCOM_BOOKING_URL`, `CALCOM_API_KEY`, `CALCOM_WEBHOOK_SECRET`, `CALCOM_API_BASE_URL` | Cal.com appointment integration | `https://api.cal.com/v2` |

Frontend (`Readmit-frontend/.env.local`):
- `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`

---

## 11. Local Setup, Admin CLI & Seeding

### Backend Setup
```powershell
cd Readmit-backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Set MONGODB_URI and a 32+ char JWT_SECRET_KEY in .env
python -m app.cli.create_admin   # Create initial admin account (if needed)
uvicorn app.main:app --reload --port 8000
```

### Frontend Setup
```powershell
cd Readmit-frontend
pnpm install
pnpm dev
```
Open `http://localhost:3000`.

---

## 12. Testing & Verification Guide

### Backend Test Suites (`Readmit-backend/tests/`)
16 pytest modules covering every subsystem:
- `test_auth_and_rbac.py`
- `test_calcom_appointments.py`
- `test_caregap_ai.py`
- `test_competition_h3.py`
- `test_medical_documents.py`
- `test_mongodb_integration.py`
- `test_monitoring_and_outcomes.py`
- `test_patient_360.py`
- `test_patient_contact_priority_history.py`
- `test_patient_visits.py`
- `test_pharmacy_and_razorpay.py`
- `test_prioritization_service.py`
- `test_registry_feedback_and_import_jobs.py`
- `test_repeat_visit_intelligence.py`
- `test_reports_data_and_security.py`
- `test_repositories_and_services.py`

Run all backend tests (with MongoDB reachable):
```powershell
cd Readmit-backend
.\.venv\Scripts\python.exe -m pytest -q
```
Run offline unit tests (no Atlas DNS required):
```powershell
cd Readmit-backend
$env:MONGODB_URI='mongodb://localhost:27017'
.\.venv\Scripts\python.exe -m pytest -q tests/test_patient_contact_priority_history.py tests/test_prioritization_service.py
```

### Frontend Verification
```powershell
cd Readmit-frontend
npx tsc --noEmit
npm run build
```
