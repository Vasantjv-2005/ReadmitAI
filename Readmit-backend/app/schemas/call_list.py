from pydantic import BaseModel


class CallListItem(BaseModel):
    patient_id: str
    discharge_date: str
    probability: float
    rank: int


class CallListResponse(BaseModel):
    total_records_scored: int
    list_limit: int
    synthetic_data: bool
    data_notice: str
    items: list[CallListItem]