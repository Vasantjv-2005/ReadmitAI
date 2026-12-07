# ReadmitAI Staff Authentication & RBAC Guide

This document describes the staff authentication and role-based access control (RBAC) implementation for the ReadmitAI FastAPI backend.

> **Prototype Notice**: This system uses synthetic hospital discharge data (`SYN-XXXXXX`) for development and demonstration. Adding authentication does **not** make the model clinically validated or production-ready.

---

## 1. Environment Setup

Copy `.env.example` to `.env` and set a strong random `JWT_SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Required auth environment variables:
- `JWT_SECRET_KEY`: Signing secret for HS256 access tokens (never commit real secrets).
- `JWT_ALGORITHM`: `HS256` (default).
- `ACCESS_TOKEN_EXPIRE_MINUTES`: Short-lived access token lifetime in minutes (default `15`).
- `LOGIN_RATE_LIMIT_ATTEMPTS`: Max failed login attempts per `(ip, email)` window (default `5`).
- `LOGIN_RATE_LIMIT_WINDOW_SECONDS`: Rate-limit window in seconds (default `300`).
- `APP_ENV`: Set to `production` when deploying over HTTPS so `Secure` cookies are enabled.

---

## 2. Bootstrapping the First Admin Account

Public self-registration is disabled. Create the first `admin` account securely from the `Readmit-backend` directory using the CLI:

```bash
python -m app.cli.create_admin --name "Admin User" --email "admin@example.org"
```

The CLI prompts for the password interactively (hidden input), creates MongoDB indexes idempotently, hashes the password with Argon2id, and records a `staff_account_created` audit event.

---

## 3. Role & Permission Matrix

Access is **denied by default** unless a route explicitly authorizes the caller's role.

| Endpoint | Public | `admin` | `clinician` | `care_team` | Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `GET /health` | Yes | Yes | Yes | Yes | Database ping only |
| `POST /api/auth/login` | Yes | Yes | Yes | Yes | Rate-limited; generic 401 on failure |
| `POST /api/auth/logout` | Yes | Yes | Yes | Yes | Revokes token & clears cookies |
| `GET /api/auth/me` | No | Yes | Yes | Yes | Returns current staff profile |
| `POST /api/auth/users` | No | Yes | No | No | Create staff account |
| `GET /api/auth/users` | No | Yes | No | No | List staff accounts |
| `PATCH /api/auth/users/{user_id}/status` | No | Yes | No | No | Activate/deactivate staff account |
| `PATCH /api/auth/users/{user_id}/role` | No | Yes | No | No | Change staff role |
| `GET /api/audit/events` | No | Yes | No | No | View operational & security audit logs |
| `POST /api/data/seed` | No | Yes | No | No | Idempotent synthetic CSV seed |
| `GET /api/data/patients` | No | Yes | Yes | No | View synthetic patient records |
| `POST /api/predictions/predict` | No | Yes | Yes | No | Score synthetic readmission risk |
| `POST /api/explanations/predict` | No | Yes | Yes | No | Directional feature contributions |
| `GET /api/prioritization/weekly-call-list` | No | Yes | Yes | Yes | Ranked 7-day synthetic follow-up list |
| `GET /api/interventions` | No | Yes | Yes | Yes | View follow-up interventions |
| `POST /api/interventions` | No | Yes | No | Yes | Create follow-up intervention |
| `PATCH /api/interventions/{intervention_id}` | No | Yes | No | Yes | Update intervention status/notes |

---

## 4. Session, Cookie & CSRF Behavior

- **API / Bearer clients**: Send `Authorization: Bearer <access_token>`.
- **Browser / Next.js clients**: `POST /api/auth/login` sets:
  - `readmit_access_token` (`HttpOnly`, `SameSite=lax`, `Secure` when `APP_ENV=production`)
  - `readmit_csrf_token` (readable JS cookie)
  - State-changing cookie-authenticated requests (`POST`, `PATCH`, `PUT`, `DELETE`) must echo the `readmit_csrf_token` cookie value in the `X-CSRF-Token` request header.
- **Logout**: `POST /api/auth/logout` revokes the token `jti` in memory and clears both cookies.

---

## 5. Remaining Security Limitations

- **In-memory rate limiting & token revocation**: Suitable for a single-instance deployment; multi-worker or multi-instance deployments should move rate-limit counters and revoked `jti` entries to Redis or a shared store.
- **No refresh tokens**: Access tokens expire after `ACCESS_TOKEN_EXPIRE_MINUTES` (15 min default), requiring re-authentication after expiry.
- **Password complexity**: Currently enforces minimum length (8 characters); add complexity/breach-list checks before any production rollout.
