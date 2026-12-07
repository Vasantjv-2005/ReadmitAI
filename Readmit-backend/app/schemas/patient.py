from typing import Literal

from pydantic import BaseModel, Field


class PatientRecord(BaseModel):
    patient_id: str = Field(min_length=1)
    discharge_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    age: int = Field(ge=0, le=120)
    sex: Literal["female", "male"]
    payer: Literal["Medicaid", "Medicare", "Other", "Private", "Self-pay"]
    prior_admissions_12m: int = Field(ge=0)
    ed_visits_12m: int = Field(ge=0)
    chronic_condition_count: int = Field(ge=0)
    length_of_stay_days: int = Field(ge=1)
    medication_count: int = Field(ge=0)
    discharge_disposition: Literal[
        "home",
        "home_health",
        "other",
        "rehab",
        "skilled_nursing",
    ]
    follow_up_scheduled: int = Field(ge=0, le=1)
    readmitted_30d: int = Field(ge=0, le=1)
    synthetic_record: Literal[True] = True


class PatientRecordListResponse(BaseModel):
    total: int
    synthetic_data: bool = True
    items: list[PatientRecord]


class SeedResponse(BaseModel):
    inserted: int
    existing: int
    total_in_collection: int
    synthetic_data: bool = True
