"""MongoDB repository for staff-uploaded medical reports (medical_documents)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING

from app.core.database import database

MEDICAL_DOCUMENTS_COL = "medical_documents"


def ensure_medical_document_indexes() -> None:
    col = database[MEDICAL_DOCUMENTS_COL]
    col.create_index([("document_id", ASCENDING)], unique=True, name="uniq_medical_doc_id")
    col.create_index(
        [("patient_id", ASCENDING), ("visibility_status", ASCENDING), ("report_date", DESCENDING)],
        name="idx_meddoc_patient_vis_date",
    )
    col.create_index([("uploaded_at", DESCENDING)], name="idx_meddoc_uploaded")


def insert_medical_document(doc: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    full = {
        **doc,
        "document_id": f"DOC-{uuid4().hex[:10].upper()}",
        "uploaded_at": now,
        "updated_at": now,
    }
    database[MEDICAL_DOCUMENTS_COL].insert_one(full)
    full.pop("_id", None)
    return full


def get_medical_document_by_id(document_id: str) -> dict[str, Any] | None:
    return database[MEDICAL_DOCUMENTS_COL].find_one(
        {"document_id": document_id.strip()},
        {"_id": 0},
    )


def list_medical_documents_for_patient(
    patient_id: str,
    visibility_status: str | None = None,
    category: str | None = None,
    q: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {"patient_id": patient_id.strip()}
    if visibility_status:
        query["visibility_status"] = visibility_status
    if category:
        query["category"] = category
    if q and q.strip():
        rx = {"$regex": q.strip(), "$options": "i"}
        query["$or"] = [{"title": rx}, {"hospital_lab_name": rx}, {"category": rx}]
    if start_date or end_date:
        dr: dict[str, str] = {}
        if start_date:
            dr["$gte"] = start_date
        if end_date:
            dr["$lte"] = end_date
        query["report_date"] = dr
    return list(
        database[MEDICAL_DOCUMENTS_COL]
        .find(query, {"_id": 0})
        .sort([("report_date", DESCENDING), ("uploaded_at", DESCENDING)])
        .limit(limit)
    )


def update_medical_document(document_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    clean = dict(updates)
    clean["updated_at"] = datetime.now(timezone.utc)
    return database[MEDICAL_DOCUMENTS_COL].find_one_and_update(
        {"document_id": document_id.strip()},
        {"$set": clean},
        projection={"_id": 0},
        return_document=True,
    )
