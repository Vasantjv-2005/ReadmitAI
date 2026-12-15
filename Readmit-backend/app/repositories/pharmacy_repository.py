from datetime import datetime, timezone
import re
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError

from app.core.database import database

CATALOG_COL = "medication_catalog"
ORDERS_COL = "pharmacy_orders"
ORDER_ITEMS_COL = "pharmacy_order_items"
INVOICES_COL = "pharmacy_invoices"
PAYMENTS_COL = "pharmacy_payments"
INVENTORY_COL = "pharmacy_inventory"
MOVEMENTS_COL = "pharmacy_stock_movements"
WEBHOOKS_COL = "pharmacy_webhook_events"


def ensure_pharmacy_indexes() -> None:
    """Create indexes across all pharmacy collections idempotently."""
    cat = database[CATALOG_COL]
    cat.create_index([("medicine_id", ASCENDING)], unique=True, name="uniq_medicine_id")
    cat.create_index(
        [("medicine_name_norm", ASCENDING), ("strength_norm", ASCENDING), ("dosage_form", ASCENDING)],
        unique=True,
        name="uniq_medicine_identity",
    )
    cat.create_index([("is_active", ASCENDING), ("medicine_name", ASCENDING)], name="idx_med_active_name")

    orders = database[ORDERS_COL]
    orders.create_index([("order_number", ASCENDING)], unique=True, name="uniq_order_number")
    orders.create_index(
        [("patient_id", ASCENDING), ("idempotency_key", ASCENDING)],
        unique=True,
        partialFilterExpression={"idempotency_key": {"$type": "string"}},
        name="uniq_order_idempotency",
    )
    orders.create_index([("patient_id", ASCENDING), ("created_at", DESCENDING)], name="idx_order_patient_created")
    orders.create_index([("visit_id", ASCENDING)], name="idx_order_visit")
    orders.create_index([("payment_status", ASCENDING), ("created_at", DESCENDING)], name="idx_order_payment_status")
    orders.create_index([("pharmacist_id", ASCENDING), ("created_at", DESCENDING)], name="idx_order_pharmacist")

    items = database[ORDER_ITEMS_COL]
    items.create_index([("pharmacy_order_id", ASCENDING)], name="idx_item_order_id")
    items.create_index([("patient_id", ASCENDING), ("created_at", DESCENDING)], name="idx_item_patient")

    invoices = database[INVOICES_COL]
    invoices.create_index([("invoice_number", ASCENDING)], unique=True, name="uniq_invoice_number")
    invoices.create_index([("pharmacy_order_id", ASCENDING)], unique=True, name="uniq_invoice_order_id")
    invoices.create_index([("patient_id", ASCENDING), ("issued_at", DESCENDING)], name="idx_invoice_patient")

    payments = database[PAYMENTS_COL]
    payments.create_index([("payment_reference", ASCENDING)], unique=True, name="uniq_payment_reference")
    payments.create_index([("razorpay_order_id", ASCENDING)], unique=True, name="uniq_razorpay_order_id")
    payments.create_index(
        [("razorpay_payment_id", ASCENDING)],
        unique=True,
        partialFilterExpression={"razorpay_payment_id": {"$type": "string"}},
        name="uniq_razorpay_payment_id",
    )
    payments.create_index(
        [("razorpay_payment_link_id", ASCENDING)],
        unique=True,
        partialFilterExpression={"razorpay_payment_link_id": {"$type": "string"}},
        name="uniq_razorpay_payment_link_id",
    )
    payments.create_index([("patient_id", ASCENDING), ("created_at", DESCENDING)], name="idx_payment_patient")
    payments.create_index([("pharmacy_order_id", ASCENDING)], name="idx_payment_order")

    inv = database[INVENTORY_COL]
    inv.create_index([("medicine_id", ASCENDING), ("batch_number", ASCENDING)], unique=True, name="uniq_med_batch")
    inv.create_index([("medicine_id", ASCENDING), ("quantity_available", ASCENDING)], name="idx_inv_med_stock")

    mov = database[MOVEMENTS_COL]
    mov.create_index([("medicine_id", ASCENDING), ("created_at", DESCENDING)], name="idx_mov_med_created")
    mov.create_index([("pharmacy_order_id", ASCENDING)], name="idx_mov_order")

    wh = database[WEBHOOKS_COL]
    wh.create_index([("event_key", ASCENDING)], unique=True, name="uniq_webhook_event_key")


# --- Medicine Catalog & Inventory ---

def insert_medicine(data: dict) -> dict:
    now = datetime.now(timezone.utc)
    doc = {
        **data,
        "medicine_id": f"MED-{uuid4().hex[:8].upper()}",
        "medicine_name_norm": data["medicine_name"].strip().lower(),
        "strength_norm": data["strength"].strip().lower(),
        "created_at": now,
        "updated_at": now,
    }
    database[CATALOG_COL].insert_one(doc)
    doc.pop("_id", None)
    return doc


def get_medicine_by_id(medicine_id: str) -> dict | None:
    return database[CATALOG_COL].find_one({"medicine_id": medicine_id}, {"_id": 0})


def update_medicine_doc(medicine_id: str, updates: dict) -> dict | None:
    clean = {k: v for k, v in updates.items() if v is not None}
    if "medicine_name" in clean:
        clean["medicine_name_norm"] = clean["medicine_name"].strip().lower()
    if "strength" in clean:
        clean["strength_norm"] = clean["strength"].strip().lower()
    clean["updated_at"] = datetime.now(timezone.utc)
    return database[CATALOG_COL].find_one_and_update(
        {"medicine_id": medicine_id},
        {"$set": clean},
        projection={"_id": 0},
        return_document=True,
    )


def list_medicines(
    search: str | None = None,
    dosage_form: str | None = None,
    category: str | None = None,
    active_only: bool = False,
    limit: int = 100,
    skip: int = 0,
) -> tuple[int, list[dict]]:
    query: dict = {}
    if active_only:
        query["is_active"] = True
    if dosage_form:
        query["dosage_form"] = dosage_form
    if category:
        query["category"] = {"$regex": re.escape(category.strip()), "$options": "i"}
    if search and search.strip():
        pat = re.escape(search.strip())
        query["$or"] = [
            {"medicine_name": {"$regex": pat, "$options": "i"}},
            {"generic_name": {"$regex": pat, "$options": "i"}},
            {"brand_name": {"$regex": pat, "$options": "i"}},
            {"medicine_id": {"$regex": pat, "$options": "i"}},
        ]
    col = database[CATALOG_COL]
    total = col.count_documents(query)
    docs = list(col.find(query, {"_id": 0}).sort("medicine_name", ASCENDING).skip(skip).limit(limit))
    return total, docs


def get_stock_summary_map(medicine_ids: list[str]) -> dict[str, dict]:
    if not medicine_ids:
        return {}
    pipeline = [
        {"$match": {"medicine_id": {"$in": medicine_ids}}},
        {
            "$group": {
                "_id": "$medicine_id",
                "total_stock": {"$sum": "$quantity_available"},
                "min_reorder": {"$min": "$reorder_level"},
            }
        },
    ]
    out: dict[str, dict] = {}
    for row in database[INVENTORY_COL].aggregate(pipeline):
        total = int(row.get("total_stock", 0))
        reorder = int(row.get("min_reorder", 10))
        status_label = "out_of_stock" if total <= 0 else "low_stock" if total <= reorder else "in_stock"
        out[row["_id"]] = {"available_stock": total, "stock_status": status_label}
    return out


def upsert_inventory_batch(
    medicine_id: str,
    batch_number: str,
    quantity_delta: int,
    performed_by: str,
    reason: str,
    expiry_date: str | None = None,
    reorder_level: int = 10,
    pharmacy_order_id: str | None = None,
) -> dict:
    now = datetime.now(timezone.utc)
    existing = database[INVENTORY_COL].find_one(
        {"medicine_id": medicine_id, "batch_number": batch_number}, {"_id": 0}
    )
    new_qty = (existing["quantity_available"] if existing else 0) + quantity_delta
    if new_qty < 0:
        raise ValueError("Insufficient stock available for this deduction.")
    stock_status = "out_of_stock" if new_qty <= 0 else "low_stock" if new_qty <= reorder_level else "in_stock"

    if existing:
        updated = database[INVENTORY_COL].find_one_and_update(
            {"medicine_id": medicine_id, "batch_number": batch_number},
            {
                "$set": {
                    "quantity_available": new_qty,
                    "stock_status": stock_status,
                    "updated_at": now,
                    **({"expiry_date": expiry_date} if expiry_date else {}),
                }
            },
            projection={"_id": 0},
            return_document=True,
        )
    else:
        updated = {
            "medicine_id": medicine_id,
            "batch_number": batch_number,
            "expiry_date": expiry_date,
            "quantity_available": new_qty,
            "reorder_level": reorder_level,
            "stock_status": stock_status,
            "created_at": now,
            "updated_at": now,
        }
        database[INVENTORY_COL].insert_one(updated)
        updated.pop("_id", None)

    database[MOVEMENTS_COL].insert_one(
        {
            "medicine_id": medicine_id,
            "batch_number": batch_number,
            "movement_type": "stock_in" if quantity_delta > 0 else "dispense_out",
            "quantity": quantity_delta,
            "pharmacy_order_id": pharmacy_order_id,
            "performed_by": performed_by,
            "reason": reason,
            "created_at": now,
        }
    )
    return updated


def deduct_stock_for_order(order_number: str, items: list[dict], actor_id: str) -> None:
    """Deduct stock from available inventory batches if inventory records exist for the medicine."""
    for item in items:
        med_id = item["medicine_id"]
        qty_needed = int(item["quantity"])
        batches = list(
            database[INVENTORY_COL]
            .find({"medicine_id": med_id, "quantity_available": {"$gt": 0}}, {"_id": 0})
            .sort("expiry_date", ASCENDING)
        )
        if not batches:
            continue
        for batch in batches:
            if qty_needed <= 0:
                break
            take = min(qty_needed, int(batch["quantity_available"]))
            upsert_inventory_batch(
                medicine_id=med_id,
                batch_number=batch["batch_number"],
                quantity_delta=-take,
                performed_by=actor_id,
                reason=f"Dispensed for order {order_number}",
                reorder_level=int(batch.get("reorder_level", 10)),
                pharmacy_order_id=order_number,
            )
            qty_needed -= take


# --- Orders, Items & Invoices ---

def insert_pharmacy_order_and_invoice(
    order_doc: dict,
    item_docs: list[dict],
    invoice_doc: dict,
    idempotency_key: str | None = None,
) -> tuple[dict, bool]:
    if idempotency_key:
        existing = database[ORDERS_COL].find_one(
            {"patient_id": order_doc["patient_id"], "idempotency_key": idempotency_key},
            {"_id": 0},
        )
        if existing is not None:
            return existing, True

    now = datetime.now(timezone.utc)
    order_number = f"PHM-{uuid4().hex[:10].upper()}"
    invoice_number = f"INV-{uuid4().hex[:10].upper()}"
    stamped_items = [
        {**it, "pharmacy_order_id": order_number, "created_at": now}
        for it in item_docs
    ]

    full_order = {
        **order_doc,
        "items": stamped_items,
        "order_number": order_number,
        "invoice_number": invoice_number,
        "created_at": now,
        "updated_at": now,
    }
    if idempotency_key:
        full_order["idempotency_key"] = idempotency_key

    try:
        database[ORDERS_COL].insert_one(full_order)
        full_order.pop("_id", None)
    except DuplicateKeyError:
        if idempotency_key:
            existing = database[ORDERS_COL].find_one(
                {"patient_id": order_doc["patient_id"], "idempotency_key": idempotency_key},
                {"_id": 0},
            )
            if existing is not None:
                return existing, True
        raise

    if stamped_items:
        database[ORDER_ITEMS_COL].insert_many([dict(it) for it in stamped_items])

    full_invoice = {
        **invoice_doc,
        "invoice_number": invoice_number,
        "pharmacy_order_id": order_number,
        "issued_at": now,
    }
    database[INVOICES_COL].insert_one(full_invoice)
    full_invoice.pop("_id", None)
    return full_order, False


def get_order_by_number(order_number: str) -> dict | None:
    return database[ORDERS_COL].find_one({"order_number": order_number}, {"_id": 0})


def update_order_doc(order_number: str, updates: dict) -> dict | None:
    clean = dict(updates)
    clean["updated_at"] = datetime.now(timezone.utc)
    return database[ORDERS_COL].find_one_and_update(
        {"order_number": order_number},
        {"$set": clean},
        projection={"_id": 0},
        return_document=True,
    )


def list_orders(
    patient_id: str | None = None,
    order_status: str | None = None,
    payment_status: str | None = None,
    pharmacist_id: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 50,
    skip: int = 0,
) -> tuple[int, list[dict]]:
    query: dict = {}
    if patient_id:
        query["patient_id"] = patient_id
    if order_status:
        query["order_status"] = order_status
    if payment_status:
        query["payment_status"] = payment_status
    if pharmacist_id:
        query["pharmacist_id"] = pharmacist_id
    if start_date or end_date:
        dr: dict = {}
        if start_date:
            dr["$gte"] = datetime.fromisoformat(f"{start_date}T00:00:00+00:00")
        if end_date:
            dr["$lte"] = datetime.fromisoformat(f"{end_date}T23:59:59+00:00")
        query["created_at"] = dr
    col = database[ORDERS_COL]
    total = col.count_documents(query)
    docs = list(col.find(query, {"_id": 0}).sort("created_at", DESCENDING).skip(skip).limit(limit))
    return total, docs


def get_invoice_by_number(invoice_number: str) -> dict | None:
    return database[INVOICES_COL].find_one({"invoice_number": invoice_number}, {"_id": 0})


def get_invoice_by_order(order_number: str) -> dict | None:
    return database[INVOICES_COL].find_one({"pharmacy_order_id": order_number}, {"_id": 0})


def update_invoice_status(order_number: str, invoice_status: str) -> None:
    database[INVOICES_COL].update_one(
        {"pharmacy_order_id": order_number},
        {"$set": {"invoice_status": invoice_status}},
    )


# --- Payments & Webhooks ---

def insert_payment_doc(payment_data: dict) -> dict:
    now = datetime.now(timezone.utc)
    doc = {
        **payment_data,
        "payment_reference": f"PAY-{uuid4().hex[:10].upper()}",
        "created_at": now,
        "updated_at": now,
    }
    database[PAYMENTS_COL].insert_one(doc)
    doc.pop("_id", None)
    return doc


def get_payment_by_reference(payment_ref: str) -> dict | None:
    return database[PAYMENTS_COL].find_one({"payment_reference": payment_ref}, {"_id": 0})


def get_payment_by_razorpay_order(razorpay_order_id: str) -> dict | None:
    return database[PAYMENTS_COL].find_one({"razorpay_order_id": razorpay_order_id}, {"_id": 0})


def get_payment_by_payment_link_id(payment_link_id: str) -> dict | None:
    return database[PAYMENTS_COL].find_one({"razorpay_payment_link_id": payment_link_id}, {"_id": 0})


def get_active_payment_for_order(order_number: str, gateway: str) -> dict | None:
    return database[PAYMENTS_COL].find_one(
        {
            "pharmacy_order_id": order_number,
            "gateway": gateway,
            "payment_status": {"$in": ["pending", "initiated"]},
        },
        {"_id": 0},
        sort=[("created_at", DESCENDING)],
    )


def update_payment_doc(payment_ref: str, updates: dict) -> dict | None:
    clean = dict(updates)
    clean["updated_at"] = datetime.now(timezone.utc)
    return database[PAYMENTS_COL].find_one_and_update(
        {"payment_reference": payment_ref},
        {"$set": clean},
        projection={"_id": 0},
        return_document=True,
    )


def list_payments_for_patient(patient_id: str, limit: int = 100) -> list[dict]:
    return list(
        database[PAYMENTS_COL]
        .find({"patient_id": patient_id}, {"_id": 0})
        .sort("created_at", DESCENDING)
        .limit(limit)
    )


def record_webhook_event_once(event_key: str, event_type: str) -> bool:
    """Return True if this webhook event_key is new, False if duplicate."""
    try:
        database[WEBHOOKS_COL].insert_one(
            {
                "event_key": event_key,
                "event_type": event_type,
                "processed_at": datetime.now(timezone.utc),
            }
        )
        return True
    except DuplicateKeyError:
        return False


def delete_pharmacy_test_data(patient_id: str | None = None, medicine_ids: list[str] | None = None) -> None:
    if patient_id:
        database[ORDERS_COL].delete_many({"patient_id": patient_id})
        database[ORDER_ITEMS_COL].delete_many({"patient_id": patient_id})
        database[INVOICES_COL].delete_many({"patient_id": patient_id})
        database[PAYMENTS_COL].delete_many({"patient_id": patient_id})
        database[MOVEMENTS_COL].delete_many({"performed_by": f"test_{patient_id}"})
    if medicine_ids:
        database[CATALOG_COL].delete_many({"medicine_id": {"$in": medicine_ids}})
        database[INVENTORY_COL].delete_many({"medicine_id": {"$in": medicine_ids}})
        database[MOVEMENTS_COL].delete_many({"medicine_id": {"$in": medicine_ids}})
