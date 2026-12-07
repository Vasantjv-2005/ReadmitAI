# ReadmitAI

A role-aware, synthetic-data clinical workflow frontend built with Next.js App Router, TypeScript, and Tailwind CSS. The interface connects to the existing FastAPI service and does not store staff credentials or patient records in browser storage.

## Run locally

1. Install dependencies with `pnpm install`.
2. Copy `.env.example` to `.env.local` and set `NEXT_PUBLIC_API_BASE_URL` to your FastAPI origin (defaults to `http://localhost:8000`).
3. Start the frontend with `pnpm dev` and open `http://localhost:3000`.

The backend must be running separately and allow credentialed requests from the frontend origin. Sign-in is provisioned by an administrator; self-registration is intentionally unavailable.

## Production build

Run `pnpm build` to create the Next.js production build. Set `NEXT_PUBLIC_API_BASE_URL` to the deployed FastAPI origin and configure its CORS allowlist and credentialed cookie/CSRF behavior for the frontend origin.

## Safety

This is a synthetic prototype and is not for clinical use. Never enter real patient information. Model risk scores are estimates, not diagnoses, and intervention summaries are descriptive rather than causal.
