from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

ModelVersionStatus = Literal["draft", "active", "deprecated", "archived"]

VALID_MODEL_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"active", "archived"},
    "active": {"deprecated", "archived"},
    "deprecated": {"active", "archived"},
    "archived": set(),
}


class ModelVersionCreate(BaseModel):
    model_name: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1, max_length=50)
    status: ModelVersionStatus = "draft"
    model_type: str = Field(
        default="LogisticRegression+CalibratedClassifierCV",
        min_length=1,
        max_length=120,
    )
    artifact_path: str = Field(
        default="models/readmission_model_calibrated.joblib",
        min_length=1,
        max_length=255,
    )
    notes: str | None = Field(default=None, max_length=500)
    is_synthetic_only: Literal[True] = True

    @field_validator("model_name", "version")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Value cannot be blank.")
        return stripped


class ModelVersionStatusUpdate(BaseModel):
    status: ModelVersionStatus
    notes: str | None = Field(default=None, max_length=500)


class ModelVersionResponse(BaseModel):
    id: str
    model_name: str
    version: str
    status: ModelVersionStatus
    model_type: str
    artifact_path: str
    notes: str | None = None
    is_synthetic_only: bool = True
    created_at: datetime
    updated_at: datetime
    activated_at: datetime | None = None


class ModelVersionListResponse(BaseModel):
    total: int
    limit: int
    skip: int
    items: list[ModelVersionResponse]
