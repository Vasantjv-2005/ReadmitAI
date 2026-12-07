from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_roles
from app.schemas.auth import UserResponse
from app.schemas.report import FairnessAuditReport, ModelEvaluationReport
from app.services.evaluation_service import get_model_evaluation_report
from app.services.fairness_service import get_fairness_audit_report

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get("/evaluation", response_model=ModelEvaluationReport)
def read_model_evaluation_report(
    _: UserResponse = Depends(require_roles("admin", "clinician")),
) -> ModelEvaluationReport:
    try:
        return get_model_evaluation_report()
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail="Model evaluation report is unavailable.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=500,
            detail="Model evaluation report is malformed.",
        ) from exc


@router.get("/fairness", response_model=FairnessAuditReport)
def read_fairness_audit_report(
    _: UserResponse = Depends(require_roles("admin", "clinician")),
) -> FairnessAuditReport:
    try:
        return get_fairness_audit_report()
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail="Fairness audit report is unavailable.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=500,
            detail="Fairness audit report is malformed.",
        ) from exc
