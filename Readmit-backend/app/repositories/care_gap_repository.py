from datetime import datetime, timezone
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError

from app.core.database import database

GAPS_COLLECTION = "care_gaps"
NOTIFICATIONS_COLLECTION = "care_notifications"


def ensure_care_gap_indexes() -> None:
    """Create indexes on care_gaps and care_notifications idempotently."""
    gaps = database[GAPS_COLLECTION]
    gaps.create_index([("gap_id", ASCENDING)], unique=True, name="uniq_gap_id")
    gaps.create_index(
        [
            ("patient_id", ASCENDING),
            ("discharge_plan_id", ASCENDING),
            ("task_id", ASCENDING),
            ("gap_category", ASCENDING),
        ],
        unique=True,
        partialFilterExpression={"status": "open"},
        name="uniq_open_care_gap",
    )
    gaps.create_index([("patient_id", ASCENDING), ("status", ASCENDING)], name="idx_gap_patient_status")
    gaps.create_index([("severity", ASCENDING), ("status", ASCENDING)], name="idx_gap_severity_status")
    gaps.create_index([("assigned_staff_id", ASCENDING)], name="idx_gap_staff")
    gaps.create_index([("due_date", ASCENDING)], name="idx_gap_due_date")
    gaps.create_index([("created_at", DESCENDING)], name="idx_gap_created")

    notifs = database[NOTIFICATIONS_COLLECTION]
    notifs.create_index([("notification_id", ASCENDING)], unique=True, name="uniq_notification_id")
    notifs.create_index(
        [("recipient_user_id", ASCENDING), ("dedup_key", ASCENDING)],
        unique=True,
        partialFilterExpression={"is_read": False, "dedup_key": {"$type": "string"}},
        name="uniq_unread_notification_dedup",
    )
    notifs.create_index(
        [("recipient_user_id", ASCENDING), ("is_read", ASCENDING), ("created_at", DESCENDING)],
        name="idx_notif_recipient_read",
    )


def upsert_open_care_gap(gap_data: dict) -> tuple[dict, bool, bool]:
    """
    Create an open care gap if not already open for (patient_id, discharge_plan_id, task_id, gap_category).
    If already open, update severity/priority_reason/description/assigned_staff_id.
    Returns (doc, was_created, was_updated).
    """
    filter_q = {
        "patient_id": gap_data["patient_id"],
        "discharge_plan_id": gap_data["discharge_plan_id"],
        "task_id": gap_data.get("task_id"),
        "gap_category": gap_data["gap_category"],
        "status": "open",
    }
    now = datetime.now(timezone.utc)
    existing = database[GAPS_COLLECTION].find_one(filter_q, {"_id": 0})
    if existing is not None:
        changed = (
            existing.get("severity") != gap_data["severity"]
            or existing.get("priority_reason") != gap_data["priority_reason"]
            or existing.get("assigned_staff_id") != gap_data.get("assigned_staff_id")
            or existing.get("description") != gap_data["description"]
        )
        if not changed:
            return existing, False, False
        updated = database[GAPS_COLLECTION].find_one_and_update(
            {"gap_id": existing["gap_id"]},
            {
                "$set": {
                    "severity": gap_data["severity"],
                    "priority_reason": gap_data["priority_reason"],
                    "assigned_staff_id": gap_data.get("assigned_staff_id"),
                    "assigned_staff_name": gap_data.get("assigned_staff_name"),
                    "description": gap_data["description"],
                    "due_date": gap_data.get("due_date"),
                    "updated_at": now,
                }
            },
            projection={"_id": 0},
            return_document=True,
        )
        return updated or existing, False, True

    doc = {
        **gap_data,
        "gap_id": f"GAP-{uuid4().hex[:10].upper()}",
        "status": "open",
        "resolution_date": None,
        "resolution_notes": None,
        "resolved_by": None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        database[GAPS_COLLECTION].insert_one(doc)
        doc.pop("_id", None)
        return doc, True, False
    except DuplicateKeyError:
        existing = database[GAPS_COLLECTION].find_one(filter_q, {"_id": 0})
        return existing or doc, False, False


def get_care_gap_by_id(gap_id: str) -> dict | None:
    return database[GAPS_COLLECTION].find_one({"gap_id": gap_id}, {"_id": 0})


def list_care_gaps(
    patient_id: str | None = None,
    status: str | None = None,
    severity: str | None = None,
    gap_category: str | None = None,
    assigned_staff_id: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 100,
    skip: int = 0,
) -> tuple[int, list[dict]]:
    query: dict = {}
    if patient_id:
        query["patient_id"] = patient_id
    if status:
        query["status"] = status
    if severity:
        query["severity"] = severity
    if gap_category:
        query["gap_category"] = gap_category
    if assigned_staff_id:
        query["assigned_staff_id"] = assigned_staff_id
    if start_date or end_date:
        dr: dict = {}
        if start_date:
            dr["$gte"] = start_date
        if end_date:
            dr["$lte"] = end_date
        query["detection_date"] = dr

    col = database[GAPS_COLLECTION]
    total = col.count_documents(query)
    docs = list(
        col.find(query, {"_id": 0})
        .sort([("status", ASCENDING), ("created_at", DESCENDING)])
        .skip(skip)
        .limit(limit)
    )
    return total, docs


def resolve_care_gap_doc(
    gap_id: str,
    resolved_by: str,
    resolution_notes: str | None = None,
) -> dict | None:
    now = datetime.now(timezone.utc)
    return database[GAPS_COLLECTION].find_one_and_update(
        {"gap_id": gap_id},
        {
            "$set": {
                "status": "resolved",
                "resolution_date": now.date().isoformat(),
                "resolution_notes": resolution_notes,
                "resolved_by": resolved_by,
                "updated_at": now,
            }
        },
        projection={"_id": 0},
        return_document=True,
    )


def resolve_open_gaps_for_task(task_id: str, resolved_by: str, notes: str | None = None) -> list[dict]:
    now = datetime.now(timezone.utc)
    open_gaps = list(
        database[GAPS_COLLECTION].find({"task_id": task_id, "status": "open"}, {"_id": 0})
    )
    if not open_gaps:
        return []
    database[GAPS_COLLECTION].update_many(
        {"task_id": task_id, "status": "open"},
        {
            "$set": {
                "status": "resolved",
                "resolution_date": now.date().isoformat(),
                "resolution_notes": notes or "Resolved upon task completion.",
                "resolved_by": resolved_by,
                "updated_at": now,
            }
        },
    )
    return [
        get_care_gap_by_id(g["gap_id"]) or g
        for g in open_gaps
    ]


def create_notification_dedup(
    recipient_user_id: str,
    category: str,
    message: str,
    dedup_key: str | None = None,
    patient_id: str | None = None,
    related_task_id: str | None = None,
    related_gap_id: str | None = None,
) -> tuple[dict, bool]:
    """Create an in-app notification, preventing duplicate unread alerts for the same dedup_key."""
    now = datetime.now(timezone.utc)
    doc = {
        "notification_id": f"NTF-{uuid4().hex[:10].upper()}",
        "recipient_user_id": recipient_user_id,
        "patient_id": patient_id,
        "related_task_id": related_task_id,
        "related_gap_id": related_gap_id,
        "category": category,
        "message": message,
        "is_read": False,
        "created_at": now,
    }
    if dedup_key:
        doc["dedup_key"] = dedup_key
    try:
        database[NOTIFICATIONS_COLLECTION].insert_one(doc)
        doc.pop("_id", None)
        return doc, True
    except DuplicateKeyError:
        existing = database[NOTIFICATIONS_COLLECTION].find_one(
            {"recipient_user_id": recipient_user_id, "dedup_key": dedup_key, "is_read": False},
            {"_id": 0},
        )
        return existing or doc, False


def list_notifications_for_user(
    recipient_user_id: str,
    unread_only: bool = False,
    limit: int = 50,
) -> list[dict]:
    query: dict = {"recipient_user_id": recipient_user_id}
    if unread_only:
        query["is_read"] = False
    return list(
        database[NOTIFICATIONS_COLLECTION]
        .find(query, {"_id": 0})
        .sort("created_at", DESCENDING)
        .limit(limit)
    )


def mark_notification_read(notification_id: str, recipient_user_id: str) -> dict | None:
    return database[NOTIFICATIONS_COLLECTION].find_one_and_update(
        {"notification_id": notification_id, "recipient_user_id": recipient_user_id},
        {"$set": {"is_read": True}},
        projection={"_id": 0},
        return_document=True,
    )


def mark_all_notifications_read(recipient_user_id: str) -> int:
    res = database[NOTIFICATIONS_COLLECTION].update_many(
        {"recipient_user_id": recipient_user_id, "is_read": False},
        {"$set": {"is_read": True}},
    )
    return res.modified_count


def delete_patient_care_gaps_and_notifications(patient_id: str) -> None:
    """Cleanup helper for isolated synthetic tests."""
    database[GAPS_COLLECTION].delete_many({"patient_id": patient_id})
    database[NOTIFICATIONS_COLLECTION].delete_many({"patient_id": patient_id})
