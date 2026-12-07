from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

ImportJobStatus = Literal["pending", "running", "completed", "failed"]

VALID_IMPORT_JOB_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"running", "failed"},
    "running": {"completed", "failed"},
    "completed": set(),
    "failed": set(),
}


class DataImportJobCreate(BaseModel):
    dataset_label: str = Field(min_length=1, max_length=120)
    source_type: Literal["synthetic_csv"] = "synthetic_csv"

    @field_validator("dataset_label")
    @classmethod
    def strip_label(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("dataset_label cannot be blank.")
        return stripped


class DataImportJobUpdate(BaseModel):
    status: ImportJobStatus
    total_rows_read: int | None = Field(default=None, ge=0)
    inserted_count: int | None = Field(default=None, ge=0)
    existing_count: int | None = Field(default=None, ge=0)
    deduplicated_count: int | None = Field(default=None, ge=0)
    error_summary: str | None = Field(
        default=None,
        max_length=300,
        description="Safe error summary without raw patient data or credentials.",
    )

    @model_validator(mode="after")
    def validate_error_summary_for_status(self) -> "DataImportJobUpdate":
        if self.status == "failed" and not (self.error_summary and self.error_summary.strip()):
            raise ValueError("Failed import jobs must include a safe error_summary.")
        return self


class DataImportJobResponse(BaseModel):
    id: str
    job_id: str
    dataset_label: str
    source_type: str
    status: ImportJobStatus
    submitted_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    total_rows_read: int = 0
    inserted_count: int = 0
    existing_count: int = 0
    deduplicated_count: int = 0
    error_summary: str | None = None
    triggered_by: str
    updated_at: datetime


class DataImportJobListResponse(BaseModel):
    total: int
    limit: int
    skip: int
    items: list[DataImportJobResponse]
