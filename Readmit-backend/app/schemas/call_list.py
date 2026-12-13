from pydantic import BaseModel


class CallListItem(BaseModel):
    patient_id: str
    patient_name: str | None = None
    disease_type: str | None = None
    discharge_date: str
    probability: float
    rank: int


class CallListResponse(BaseModel):
    total_records_scored: int
    list_limit: int
    synthetic_data: bool
    data_notice: str
    items: list[CallListItem]


class NormalRecordItem(BaseModel):
    patient_id: str
    patient_name: str
    disease_type: str | None = None
    discharge_date: str
    probability: float
    source: str


class NormalRecordsResponse(BaseModel):
    threshold: float = 0.30
    total_normal_records: int
    synthetic_data: bool = True
    data_notice: str
    items: list[NormalRecordItem]