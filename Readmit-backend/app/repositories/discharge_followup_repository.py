from datetime import datetime, timezone
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError

from app.core.database import database

PLANS_COLLECTION = "discharge_followups"
TASKS_COLLECTION = "care_followup_tasks"


def ensure_discharge_followup_indexes() -> None:
    """Create indexes on discharge_followups and care_followup_tasks idempotently."""
    plans = database[PLANS_COLLECTION]
    plans.create_index([("plan_id", ASCENDING)], unique=True, name="uniq_plan_id")
    plans.create_index(
        [("patient_id", ASCENDING), ("discharge_date", ASCENDING), ("visit_id", ASCENDING)],
        unique=True,
        name="uniq_patient_discharge_visit",
    )
    plans.create_index(
        [("patient_id", ASCENDING), ("discharge_date", DESCENDING)],
        name="idx_plan_patient_discharge",
    )
    plans.create_index([("status", ASCENDING), ("followup_due_date", ASCENDING)], name="idx_plan_status_due")
    plans.create_index([("assigned_staff_id", ASCENDING)], name="idx_plan_staff")
    plans.create_index([("created_at", DESCENDING)], name="idx_plan_created")

    tasks = database[TASKS_COLLECTION]
    tasks.create_index([("task_id", ASCENDING)], unique=True, name="uniq_task_id")
    tasks.create_index(
        [("discharge_plan_id", ASCENDING), ("idempotency_key", ASCENDING)],
        unique=True,
        partialFilterExpression={"idempotency_key": {"$type": "string"}},
        name="uniq_plan_task_idempotency",
    )
    tasks.create_index([("patient_id", ASCENDING), ("due_date", ASCENDING)], name="idx_task_patient_due")
    tasks.create_index([("discharge_plan_id", ASCENDING)], name="idx_task_plan_id")
    tasks.create_index([("assigned_staff_id", ASCENDING), ("status", ASCENDING)], name="idx_task_staff_status")
    tasks.create_index([("status", ASCENDING), ("due_date", ASCENDING)], name="idx_task_status_due")
    tasks.create_index([("created_at", DESCENDING)], name="idx_task_created")


def insert_discharge_plan(plan_data: dict) -> dict:
    now = datetime.now(timezone.utc)
    doc = {
        **plan_data,
        "plan_id": f"DFP-{uuid4().hex[:10].upper()}",
        "created_at": now,
        "updated_at": now,
    }
    database[PLANS_COLLECTION].insert_one(doc)
    doc.pop("_id", None)
    return doc


def get_discharge_plan_by_id(plan_id: str) -> dict | None:
    return database[PLANS_COLLECTION].find_one({"plan_id": plan_id}, {"_id": 0})


def get_discharge_plan_by_event(
    patient_id: str,
    discharge_date: str,
    visit_id: str | None = None,
) -> dict | None:
    return database[PLANS_COLLECTION].find_one(
        {
            "patient_id": patient_id,
            "discharge_date": discharge_date,
            "visit_id": visit_id,
        },
        {"_id": 0},
    )


def list_discharge_plans(
    patient_id: str | None = None,
    status: str | None = None,
    assigned_staff_id: str | None = None,
    limit: int = 50,
    skip: int = 0,
) -> tuple[int, list[dict]]:
    query: dict = {}
    if patient_id:
        query["patient_id"] = patient_id
    if status:
        query["status"] = status
    if assigned_staff_id:
        query["assigned_staff_id"] = assigned_staff_id
    col = database[PLANS_COLLECTION]
    total = col.count_documents(query)
    docs = list(
        col.find(query, {"_id": 0})
        .sort([("discharge_date", DESCENDING), ("created_at", DESCENDING)])
        .skip(skip)
        .limit(limit)
    )
    return total, docs


def update_discharge_plan(plan_id: str, updates: dict) -> dict | None:
    clean = {k: v for k, v in updates.items() if v is not None}
    clean["updated_at"] = datetime.now(timezone.utc)
    return database[PLANS_COLLECTION].find_one_and_update(
        {"plan_id": plan_id},
        {"$set": clean},
        projection={"_id": 0},
        return_document=True,
    )


def insert_followup_task(
    task_data: dict,
    idempotency_key: str | None = None,
) -> tuple[dict, bool]:
    if idempotency_key:
        existing = database[TASKS_COLLECTION].find_one(
            {
                "discharge_plan_id": task_data["discharge_plan_id"],
                "idempotency_key": idempotency_key,
            },
            {"_id": 0},
        )
        if existing is not None:
            return existing, True

    now = datetime.now(timezone.utc)
    doc = {
        **task_data,
        "task_id": f"TSK-{uuid4().hex[:10].upper()}",
        "created_at": now,
        "updated_at": now,
    }
    if idempotency_key:
        doc["idempotency_key"] = idempotency_key

    try:
        database[TASKS_COLLECTION].insert_one(doc)
        doc.pop("_id", None)
        return doc, False
    except DuplicateKeyError:
        if idempotency_key:
            existing = database[TASKS_COLLECTION].find_one(
                {
                    "discharge_plan_id": task_data["discharge_plan_id"],
                    "idempotency_key": idempotency_key,
                },
                {"_id": 0},
            )
            if existing is not None:
                return existing, True
        raise


def get_followup_task_by_id(task_id: str) -> dict | None:
    return database[TASKS_COLLECTION].find_one({"task_id": task_id}, {"_id": 0})


def list_followup_tasks(
    patient_id: str | None = None,
    discharge_plan_id: str | None = None,
    assigned_staff_id: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    limit: int = 100,
    skip: int = 0,
) -> tuple[int, list[dict]]:
    query: dict = {}
    if patient_id:
        query["patient_id"] = patient_id
    if discharge_plan_id:
        query["discharge_plan_id"] = discharge_plan_id
    if assigned_staff_id:
        query["assigned_staff_id"] = assigned_staff_id
    if status:
        query["status"] = status
    if priority:
        query["priority"] = priority
    col = database[TASKS_COLLECTION]
    total = col.count_documents(query)
    docs = list(
        col.find(query, {"_id": 0})
        .sort([("due_date", ASCENDING), ("created_at", DESCENDING)])
        .skip(skip)
        .limit(limit)
    )
    return total, docs


def update_followup_task(task_id: str, updates: dict) -> dict | None:
    clean = dict(updates)
    clean["updated_at"] = datetime.now(timezone.utc)
    return database[TASKS_COLLECTION].find_one_and_update(
        {"task_id": task_id},
        {"$set": clean},
        projection={"_id": 0},
        return_document=True,
    )


def delete_patient_followup_records(patient_id: str) -> None:
    """Cleanup helper for isolated synthetic tests."""
    database[TASKS_COLLECTION].delete_many({"patient_id": patient_id})
    database[PLANS_COLLECTION].delete_many({"patient_id": patient_id})
