import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes.appointments import router as appointments_router
from app.api.routes.audit import router as audit_router
from app.api.routes.auth import router as auth_router
from app.api.routes.care_gaps import router as care_gaps_router
from app.api.routes.competition_h3 import router as competition_h3_router
from app.api.routes.data import router as data_router
from app.api.routes.data_import_jobs import router as data_import_jobs_router
from app.api.routes.discharge_followups import (
    router as discharge_followups_router,
)
from app.api.routes.emergencies import router as emergencies_router
from app.api.routes.explanations import router as explanations_router
from app.api.routes.health import router as health_router
from app.api.routes.interventions import router as interventions_router
from app.api.routes.medical_documents import router as medical_documents_router
from app.api.routes.model_versions import router as model_versions_router
from app.api.routes.monitoring import router as monitoring_router
from app.api.routes.patients import router as patients_router
from app.api.routes.pharmacy import router as pharmacy_router
from app.api.routes.prediction_feedback import router as prediction_feedback_router
from app.api.routes.predictions import router as predictions_router
from app.api.routes.prioritization import router as prioritization_router
from app.api.routes.repeat_visit_intelligence import (
    router as repeat_visit_intelligence_router,
)
from app.api.routes.reports import router as reports_router
from app.api.routes.visits import router as visits_router
from app.core.config import settings
from app.repositories.appointment_repository import ensure_appointment_indexes
from app.repositories.audit_repository import log_audit_event
from app.repositories.competition_h3_repository import ensure_competition_h3_indexes
from app.repositories.emergency_repository import ensure_emergency_indexes
from app.repositories.medical_document_repository import ensure_medical_document_indexes
from app.services.care_gap_scheduler import care_gap_monitor_loop


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        ensure_competition_h3_indexes()
        ensure_appointment_indexes()
        ensure_medical_document_indexes()
        ensure_emergency_indexes()
    except Exception:
        pass
    scheduler_task = None
    if settings.care_gap_scheduler_enabled:
        scheduler_task = asyncio.create_task(care_gap_monitor_loop())
    try:
        yield
    finally:
        if scheduler_task is not None:
            scheduler_task.cancel()
            try:
                await scheduler_task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    if request.url.path in {
        f"{settings.api_prefix}/predictions/predict",
        f"{settings.api_prefix}/explanations/predict",
    }:
        error_fields = sorted(
            {
                ".".join(str(part) for part in err.get("loc", ()) if part != "body")
                for err in exc.errors()
            }
        )
        try:
            log_audit_event(
                event_type="prediction_validation_failed",
                resource_type="prediction_results",
                status="failure",
                metadata={"path": request.url.path, "fields": error_fields},
            )
        except Exception:
            pass
    return await request_validation_exception_handler(request, exc)


app.include_router(health_router)
app.include_router(auth_router, prefix=settings.api_prefix)
app.include_router(audit_router, prefix=settings.api_prefix)
app.include_router(predictions_router, prefix=settings.api_prefix)
app.include_router(prioritization_router, prefix=settings.api_prefix)
app.include_router(explanations_router, prefix=settings.api_prefix)
app.include_router(data_router, prefix=settings.api_prefix)
app.include_router(interventions_router, prefix=settings.api_prefix)
app.include_router(reports_router, prefix=settings.api_prefix)
app.include_router(monitoring_router, prefix=settings.api_prefix)
app.include_router(model_versions_router, prefix=settings.api_prefix)
app.include_router(prediction_feedback_router, prefix=settings.api_prefix)
app.include_router(data_import_jobs_router, prefix=settings.api_prefix)
app.include_router(patients_router, prefix=settings.api_prefix)
app.include_router(visits_router, prefix=settings.api_prefix)
app.include_router(repeat_visit_intelligence_router, prefix=settings.api_prefix)
app.include_router(discharge_followups_router, prefix=settings.api_prefix)
app.include_router(care_gaps_router, prefix=settings.api_prefix)
app.include_router(pharmacy_router, prefix=settings.api_prefix)
app.include_router(appointments_router, prefix=settings.api_prefix)
app.include_router(competition_h3_router, prefix=settings.api_prefix)
app.include_router(medical_documents_router, prefix=settings.api_prefix)
app.include_router(emergencies_router, prefix=settings.api_prefix)