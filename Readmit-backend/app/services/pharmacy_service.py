from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
import re

from fastapi import HTTPException, status
from pymongo.errors import DuplicateKeyError

from app.core.config import settings
from app.core.database import database
from app.repositories.audit_repository import log_audit_event
from app.repositories.patient_repository import get_patient_record
from app.repositories.pharmacy_repository import (
    CATALOG_COL,
    INVENTORY_COL,
    INVOICES_COL,
    ORDERS_COL,
    ORDER_ITEMS_COL,
    PAYMENTS_COL,
    deduct_stock_for_order,
    get_active_payment_for_order,
    get_invoice_by_number,
    get_invoice_by_order,
    get_medicine_by_id,
    get_order_by_number,
    get_payment_by_payment_link_id,
    get_payment_by_razorpay_order,
    get_payment_by_reference,
    get_stock_summary_map,
    insert_medicine,
    insert_payment_doc,
    insert_pharmacy_order_and_invoice,
    list_medicines,
    list_orders,
    list_payments_for_patient,
    record_webhook_event_once,
    update_invoice_status,
    update_medicine_doc,
    update_order_doc,
    update_payment_doc,
    upsert_inventory_batch,
)
from app.repositories.user_repository import get_user_by_id
from app.repositories.visit_repository import get_visit_by_id, list_visits_for_patient
from app.schemas.pharmacy import (
    InventoryAdjustRequest,
    ManualPaymentConfirmRequest,
    MedicineCreateRequest,
    MedicineResponse,
    MedicineUpdateRequest,
    PharmacyInvoiceResponse,
    PharmacyOrderCreateRequest,
    PharmacyOrderResponse,
    PharmacyPaymentResponse,
    PharmacyRefundRequest,
    RazorpayCreateOrderResponse,
    RazorpayFailureRequest,
    RazorpayPaymentLinkResponse,
    RazorpayPaymentLinkVerifyRequest,
    RazorpayVerifyPaymentIdRequest,
    RazorpayVerifyPaymentRequest,
)
from app.services.razorpay_service import (
    create_razorpay_order,
    create_razorpay_payment_link,
    fetch_razorpay_payment,
    fetch_razorpay_payment_link,
    has_razorpay_api_keys,
    refund_razorpay_payment,
    verify_checkout_signature,
    verify_payment_link_signature,
    verify_webhook_signature,
)


def _inr_to_paise(amount_inr: float) -> int:
    dec = Decimal(str(amount_inr)) * Decimal("100")
    return int(dec.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _paise_to_inr(paise: int) -> float:
    return float((Decimal(int(paise)) / Decimal("100")).quantize(Decimal("0.01")))


def _to_medicine_response(doc: dict, stock_map: dict[str, dict] | None = None) -> MedicineResponse:
    smap = stock_map if stock_map is not None else get_stock_summary_map([doc["medicine_id"]])
    st = smap.get(doc["medicine_id"], {})
    return MedicineResponse(
        medicine_id=doc["medicine_id"],
        medicine_name=doc["medicine_name"],
        generic_name=doc["generic_name"],
        brand_name=doc.get("brand_name"),
        strength=doc["strength"],
        dosage_form=doc["dosage_form"],
        unit_of_measurement=doc.get("unit_of_measurement", "strip"),
        manufacturer=doc.get("manufacturer"),
        category=doc.get("category", "Tablets"),
        description=doc.get("description"),
        unit_price_paise=int(doc["unit_price_paise"]),
        unit_price_inr=_paise_to_inr(int(doc["unit_price_paise"])),
        tax_rate=float(doc.get("tax_rate", 0.0)),
        requires_prescription=bool(doc.get("requires_prescription", False)),
        is_active=bool(doc.get("is_active", True)),
        available_stock=int(st.get("available_stock", 0)),
        stock_status=str(st.get("stock_status", "not_tracked")),
        created_by=doc.get("created_by"),
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )


# --- Patient Selection ---

def search_pharmacy_patients(query: str | None = None, limit: int = 25) -> list[dict]:
    mongo_q: dict = {}
    if query and query.strip():
        pat = re.escape(query.strip())
        mongo_q["$or"] = [
            {"patient_id": {"$regex": pat, "$options": "i"}},
            {"patient_name": {"$regex": pat, "$options": "i"}},
            {"phone": {"$regex": pat, "$options": "i"}},
        ]
    docs = list(
        database["patient_records"]
        .find(mongo_q, {"_id": 0, "patient_id": 1, "patient_name": 1, "age": 1, "sex": 1, "phone": 1, "discharge_date": 1, "disease_type": 1, "status": 1})
        .sort("discharge_date", -1)
        .limit(limit)
    )
    return docs


def get_pharmacy_patient_context(patient_id: str) -> dict:
    patient = get_patient_record(patient_id)
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient record not found.")
    visits = list_visits_for_patient(patient_id, order="desc", limit=50)
    summary = get_patient_pharmacy_profile(patient_id)
    return {
        "patient": patient,
        "visits": visits,
        **summary,
    }


# --- Medicine Catalogue & Inventory ---

def create_medicine_service(payload: MedicineCreateRequest, actor_id: str) -> MedicineResponse:
    price_paise = _inr_to_paise(payload.unit_price_inr)
    try:
        doc = insert_medicine(
            {
                "medicine_name": payload.medicine_name,
                "generic_name": payload.generic_name or payload.medicine_name,
                "brand_name": payload.brand_name,
                "strength": payload.strength,
                "dosage_form": payload.dosage_form,
                "unit_of_measurement": payload.unit_of_measurement,
                "manufacturer": payload.manufacturer,
                "category": payload.category or "Tablets",
                "description": payload.description,
                "unit_price_paise": price_paise,
                "tax_rate": float(payload.tax_rate),
                "requires_prescription": payload.requires_prescription,
                "is_active": True,
                "created_by": actor_id,
            }
        )
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A medicine with this name, strength, and dosage form already exists.",
        ) from exc

    if payload.initial_stock > 0:
        upsert_inventory_batch(
            medicine_id=doc["medicine_id"],
            batch_number=payload.batch_number or "INIT-BATCH-1",
            quantity_delta=payload.initial_stock,
            performed_by=actor_id,
            reason="Initial medicine catalogue stock",
            expiry_date=payload.expiry_date,
            reorder_level=payload.reorder_level,
        )

    log_audit_event(
        event_type="pharmacy_medicine_created",
        resource_type=CATALOG_COL,
        resource_id=doc["medicine_id"],
        status="success",
        metadata={"actor_id": actor_id, "dosage_form": doc["dosage_form"]},
    )
    return _to_medicine_response(doc)


def list_medicines_service(
    search: str | None = None,
    dosage_form: str | None = None,
    category: str | None = None,
    active_only: bool = False,
    limit: int = 100,
    skip: int = 0,
) -> dict:
    total, docs = list_medicines(
        search=search,
        dosage_form=dosage_form,
        category=category,
        active_only=active_only,
        limit=limit,
        skip=skip,
    )
    smap = get_stock_summary_map([d["medicine_id"] for d in docs])
    return {
        "total": total,
        "limit": limit,
        "skip": skip,
        "items": [_to_medicine_response(d, smap) for d in docs],
    }


def get_medicine_service(medicine_id: str) -> MedicineResponse:
    doc = get_medicine_by_id(medicine_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found.")
    return _to_medicine_response(doc)


def update_medicine_service(
    medicine_id: str,
    payload: MedicineUpdateRequest,
    actor_id: str,
) -> MedicineResponse:
    existing = get_medicine_by_id(medicine_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found.")
    updates = payload.model_dump(exclude_unset=True)
    if "unit_price_inr" in updates:
        updates["unit_price_paise"] = _inr_to_paise(updates.pop("unit_price_inr"))
    try:
        updated = update_medicine_doc(medicine_id, updates)
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Another medicine with this name, strength, and dosage form already exists.",
        ) from exc
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found.")

    audit_meta: dict = {"actor_id": actor_id, "updated_fields": sorted(updates.keys())}
    if "unit_price_paise" in updates:
        audit_meta["old_price_paise"] = int(existing.get("unit_price_paise", 0))
        audit_meta["new_price_paise"] = int(updates["unit_price_paise"])
    log_audit_event(
        event_type="pharmacy_medicine_updated",
        resource_type=CATALOG_COL,
        resource_id=medicine_id,
        status="success",
        metadata=audit_meta,
    )
    return _to_medicine_response(updated)


def adjust_inventory_service(payload: InventoryAdjustRequest, actor_id: str) -> dict:
    if get_medicine_by_id(payload.medicine_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found.")
    try:
        batch = upsert_inventory_batch(
            medicine_id=payload.medicine_id,
            batch_number=payload.batch_number,
            quantity_delta=payload.quantity_delta,
            performed_by=actor_id,
            reason=payload.reason,
            expiry_date=payload.expiry_date,
            reorder_level=payload.reorder_level,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return batch


# --- Pharmacy Orders & Automatic Server-Side Billing ---

def create_pharmacy_order_service(
    payload: PharmacyOrderCreateRequest,
    actor_id: str,
    actor_name: str,
    idempotency_key: str | None = None,
) -> PharmacyOrderResponse:
    patient = get_patient_record(payload.patient_id)
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient record not found.")

    if payload.visit_id:
        visit = get_visit_by_id(payload.visit_id)
        if visit is None or visit.get("patient_id") != payload.patient_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Hospital visit not found for this patient.",
            )

    effective_key = payload.idempotency_key or (
        idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
    )

    subtotal_paise = 0
    tax_paise = 0
    item_discount_total = 0
    item_docs: list[dict] = []
    stock_map = get_stock_summary_map([i.medicine_id for i in payload.items])

    for line in payload.items:
        med = get_medicine_by_id(line.medicine_id)
        if med is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Medicine '{line.medicine_id}' not found in catalogue.",
            )
        if not med.get("is_active", True):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Medicine '{med['medicine_name']}' is inactive and cannot be dispensed.",
            )
        if med.get("requires_prescription") and not (payload.prescription_id or payload.prescription_reference):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Prescription reference is required for '{med['medicine_name']}'.",
            )
        if line.medicine_id in stock_map and stock_map[line.medicine_id]["available_stock"] < line.quantity:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Insufficient inventory for '{med['medicine_name']}'.",
            )

        unit_paise = int(med["unit_price_paise"])
        line_sub = unit_paise * int(line.quantity)
        line_disc = _inr_to_paise(line.discount_inr)
        if line_disc > line_sub:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Discount exceeds line subtotal for '{med['medicine_name']}'.",
            )
        taxable = Decimal(line_sub - line_disc)
        rate = Decimal(str(med.get("tax_rate", 0.0))) / Decimal("100")
        line_tax = int((taxable * rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        line_total = (line_sub - line_disc) + line_tax

        subtotal_paise += line_sub
        tax_paise += line_tax
        item_discount_total += line_disc

        item_docs.append(
            {
                "patient_id": payload.patient_id,
                "visit_id": payload.visit_id,
                "medicine_id": med["medicine_id"],
                "medicine_name_snapshot": med["medicine_name"],
                "generic_name_snapshot": med["generic_name"],
                "strength_snapshot": med["strength"],
                "dosage_form_snapshot": med["dosage_form"],
                "quantity": int(line.quantity),
                "unit_price_paise": unit_paise,
                "tax_rate": float(med.get("tax_rate", 0.0)),
                "discount_paise": line_disc,
                "line_subtotal_paise": line_sub,
                "line_tax_paise": line_tax,
                "line_total_paise": line_total,
                "dosage_instructions": line.dosage_instructions,
                "duration_days": line.duration_days,
                "prescription_item_id": line.prescription_item_id,
            }
        )

    order_discount = _inr_to_paise(payload.order_discount_inr)
    total_discount = item_discount_total + order_discount
    total_amount_paise = (subtotal_paise + tax_paise) - total_discount
    if total_amount_paise <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Final payable total must be greater than zero after discounts.",
        )

    order_doc = {
        "patient_id": payload.patient_id,
        "patient_name_snapshot": patient.get("patient_name"),
        "visit_id": payload.visit_id,
        "prescription_id": payload.prescription_id,
        "prescription_reference": payload.prescription_reference,
        "pharmacist_id": actor_id,
        "pharmacist_name": actor_name,
        "items": item_docs,
        "subtotal_paise": subtotal_paise,
        "tax_paise": tax_paise,
        "discount_paise": total_discount,
        "total_amount_paise": total_amount_paise,
        "currency": "INR",
        "order_status": "confirmed",
        "payment_status": "pending",
        "dispensing_status": "pending",
        "notes": payload.notes,
        "razorpay_order_id": None,
    }
    invoice_doc = {
        "patient_id": payload.patient_id,
        "visit_id": payload.visit_id,
        "patient_name_snapshot": patient.get("patient_name"),
        "items_snapshot": item_docs,
        "subtotal_paise": subtotal_paise,
        "tax_paise": tax_paise,
        "discount_paise": total_discount,
        "total_amount_paise": total_amount_paise,
        "currency": "INR",
        "invoice_status": "pending",
        "issued_by": actor_id,
    }

    created_order, is_replay = insert_pharmacy_order_and_invoice(
        order_doc=order_doc,
        item_docs=item_docs,
        invoice_doc=invoice_doc,
        idempotency_key=effective_key,
    )

    if not is_replay:
        log_audit_event(
            event_type="pharmacy_order_created",
            resource_type=ORDERS_COL,
            resource_id=created_order["order_number"],
            status="success",
            metadata={
                "actor_id": actor_id,
                "patient_id": payload.patient_id,
                "total_amount_paise": total_amount_paise,
                "item_count": len(item_docs),
            },
        )

    return PharmacyOrderResponse(**created_order, idempotent_replay=is_replay)


def get_order_service(order_number: str) -> PharmacyOrderResponse:
    doc = get_order_by_number(order_number)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pharmacy order not found.")
    return PharmacyOrderResponse(**doc)


def cancel_order_service(order_number: str, actor_id: str) -> PharmacyOrderResponse:
    order = get_order_by_number(order_number)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pharmacy order not found.")
    if order["payment_status"] == "paid":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Paid orders cannot be cancelled; process a refund instead.",
        )
    updated = update_order_doc(
        order_number,
        {
            "order_status": "cancelled",
            "payment_status": "cancelled",
            "dispensing_status": "cancelled",
        },
    )
    update_invoice_status(order_number, "cancelled")
    log_audit_event(
        event_type="pharmacy_order_cancelled",
        resource_type=ORDERS_COL,
        resource_id=order_number,
        status="success",
        metadata={"actor_id": actor_id},
    )
    return PharmacyOrderResponse(**updated)


# --- Razorpay Payment Integration ---

def initiate_razorpay_checkout_service(order_number: str, actor_id: str) -> RazorpayCreateOrderResponse:
    order = get_order_by_number(order_number)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pharmacy order not found.")
    if order["order_status"] == "cancelled":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Order is cancelled.")
    if order["payment_status"] == "paid":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Order is already paid.")

    # Reuse existing pending Razorpay order if already initiated
    if order.get("razorpay_order_id"):
        existing_pay = get_payment_by_razorpay_order(order["razorpay_order_id"])
        if existing_pay and existing_pay.get("payment_status") == "pending":
            return RazorpayCreateOrderResponse(
                payment_reference=existing_pay["payment_reference"],
                order_number=order_number,
                invoice_number=order.get("invoice_number"),
                razorpay_order_id=order["razorpay_order_id"],
                razorpay_key_id=settings.razorpay_key_id,
                amount_paise=int(order["total_amount_paise"]),
                currency="INR",
                mode=settings.razorpay_mode,
                patient_id=order["patient_id"],
                patient_name=order.get("patient_name_snapshot"),
            )

    rzp_order = create_razorpay_order(
        amount_paise=int(order["total_amount_paise"]),
        receipt=order_number,
        notes={"patient_id": order["patient_id"], "order_number": order_number},
    )
    rzp_order_id = rzp_order["id"]

    payment_doc = insert_payment_doc(
        {
            "pharmacy_order_id": order_number,
            "invoice_id": order.get("invoice_number"),
            "patient_id": order["patient_id"],
            "visit_id": order.get("visit_id"),
            "amount_paise": int(order["total_amount_paise"]),
            "currency": "INR",
            "gateway": "razorpay",
            "razorpay_order_id": rzp_order_id,
            "razorpay_payment_id": None,
            "payment_method": None,
            "payment_status": "pending",
            "signature_verified": False,
            "webhook_verified": False,
            "refund_amount_paise": 0,
            "refund_status": None,
            "failure_reason": None,
            "verified_at": None,
        }
    )
    update_order_doc(order_number, {"razorpay_order_id": rzp_order_id})

    log_audit_event(
        event_type="pharmacy_razorpay_order_created",
        resource_type=PAYMENTS_COL,
        resource_id=payment_doc["payment_reference"],
        status="success",
        metadata={"actor_id": actor_id, "order_number": order_number, "amount_paise": int(order["total_amount_paise"])},
    )

    return RazorpayCreateOrderResponse(
        payment_reference=payment_doc["payment_reference"],
        order_number=order_number,
        invoice_number=order.get("invoice_number"),
        razorpay_order_id=rzp_order_id,
        razorpay_key_id=settings.razorpay_key_id,
        amount_paise=int(order["total_amount_paise"]),
        currency="INR",
        mode=settings.razorpay_mode,
        patient_id=order["patient_id"],
        patient_name=order.get("patient_name_snapshot"),
    )


def initiate_payment_link_or_page_service(order_number: str, actor_id: str) -> RazorpayPaymentLinkResponse:
    order = get_order_by_number(order_number)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pharmacy order not found.")
    if order["order_status"] == "cancelled":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Order is cancelled.")
    if order["payment_status"] == "paid":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Order is already paid.")

    amount_paise = int(order["total_amount_paise"])
    if has_razorpay_api_keys():
        if order.get("razorpay_payment_link_id") and order.get("payment_link_url"):
            existing_pay = get_payment_by_payment_link_id(order["razorpay_payment_link_id"])
            if existing_pay and existing_pay.get("payment_status") == "pending":
                return RazorpayPaymentLinkResponse(
                    payment_reference=existing_pay["payment_reference"],
                    order_number=order_number,
                    invoice_number=order.get("invoice_number"),
                    patient_id=order["patient_id"],
                    amount_paise=amount_paise,
                    currency="INR",
                    gateway="razorpay_payment_link",
                    payment_status="pending",
                    payment_url=order["payment_link_url"],
                    razorpay_payment_link_id=order["razorpay_payment_link_id"],
                    supports_dynamic_amount=True,
                    supports_auto_verification=True,
                    message="Payment link ready. Complete payment in Razorpay and return to verify.",
                )

        callback_url = f"{settings.frontend_base_url.rstrip('/')}/pharmacy"
        rzp_link = create_razorpay_payment_link(
            amount_paise=amount_paise,
            reference_id=order_number,
            description=f"ReadmitAI Pharmacy Order {order_number}",
            callback_url=callback_url,
        )
        plink_id = rzp_link["id"]
        plink_url = rzp_link["short_url"]
        payment_doc = insert_payment_doc(
            {
                "pharmacy_order_id": order_number,
                "invoice_id": order.get("invoice_number"),
                "patient_id": order["patient_id"],
                "visit_id": order.get("visit_id"),
                "amount_paise": amount_paise,
                "currency": "INR",
                "gateway": "razorpay_payment_link",
                "razorpay_order_id": plink_id,
                "razorpay_payment_link_id": plink_id,
                "payment_link_url": plink_url,
                "razorpay_payment_id": None,
                "payment_method": None,
                "payment_status": "pending",
                "signature_verified": False,
                "webhook_verified": False,
                "refund_amount_paise": 0,
                "refund_status": None,
                "failure_reason": None,
                "verified_at": None,
            }
        )
        update_order_doc(
            order_number,
            {"razorpay_payment_link_id": plink_id, "payment_link_url": plink_url},
        )
        log_audit_event(
            event_type="pharmacy_payment_link_created",
            resource_type=PAYMENTS_COL,
            resource_id=payment_doc["payment_reference"],
            status="success",
            metadata={"actor_id": actor_id, "order_number": order_number, "amount_paise": amount_paise},
        )
        return RazorpayPaymentLinkResponse(
            payment_reference=payment_doc["payment_reference"],
            order_number=order_number,
            invoice_number=order.get("invoice_number"),
            patient_id=order["patient_id"],
            amount_paise=amount_paise,
            currency="INR",
            gateway="razorpay_payment_link",
            payment_status="pending",
            payment_url=plink_url,
            razorpay_payment_link_id=plink_id,
            supports_dynamic_amount=True,
            supports_auto_verification=True,
            message="Payment link created for exact INR amount. Complete payment in Razorpay and return to verify.",
        )

    # Static Razorpay.me fallback: never auto-marks paid, preserves pending record
    existing_me = get_active_payment_for_order(order_number, "razorpay_me")
    page_url = settings.razorpay_payment_page_url
    if existing_me is None:
        existing_me = insert_payment_doc(
            {
                "pharmacy_order_id": order_number,
                "invoice_id": order.get("invoice_number"),
                "patient_id": order["patient_id"],
                "visit_id": order.get("visit_id"),
                "amount_paise": amount_paise,
                "currency": "INR",
                "gateway": "razorpay_me",
                "razorpay_order_id": f"razorpay_me:{order_number}",
                "razorpay_payment_link_id": None,
                "payment_link_url": page_url,
                "razorpay_payment_id": None,
                "payment_method": None,
                "payment_status": "pending",
                "signature_verified": False,
                "webhook_verified": False,
                "refund_amount_paise": 0,
                "refund_status": None,
                "failure_reason": None,
                "verified_at": None,
            }
        )
        update_order_doc(order_number, {"payment_link_url": page_url})
        log_audit_event(
            event_type="pharmacy_razorpay_me_opened",
            resource_type=PAYMENTS_COL,
            resource_id=existing_me["payment_reference"],
            status="success",
            metadata={"actor_id": actor_id, "order_number": order_number, "amount_paise": amount_paise},
        )

    return RazorpayPaymentLinkResponse(
        payment_reference=existing_me["payment_reference"],
        order_number=order_number,
        invoice_number=order.get("invoice_number"),
        patient_id=order["patient_id"],
        amount_paise=amount_paise,
        currency="INR",
        gateway="razorpay_me",
        payment_status="pending",
        payment_url=page_url,
        razorpay_payment_link_id=None,
        supports_dynamic_amount=False,
        supports_auto_verification=False,
        message=(
            "Razorpay.me page opened. Enter the exact payable amount in Razorpay; "
            "order status remains pending until the transaction is verified."
        ),
    )


def verify_payment_link_callback_service(
    payload: RazorpayPaymentLinkVerifyRequest,
    actor_id: str,
) -> PharmacyPaymentResponse:
    payment = get_payment_by_payment_link_id(payload.razorpay_payment_link_id)
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment link record not found.")
    order = get_order_by_number(payment["pharmacy_order_id"])
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pharmacy order not found.")
    if payload.razorpay_payment_link_reference_id != order["order_number"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment link reference does not match pharmacy order.",
        )

    if payment.get("payment_status") == "paid":
        return PharmacyPaymentResponse(**payment)

    if not verify_payment_link_signature(
        payment_link_id=payload.razorpay_payment_link_id,
        payment_link_reference_id=payload.razorpay_payment_link_reference_id,
        payment_link_status=payload.razorpay_payment_link_status,
        razorpay_payment_id=payload.razorpay_payment_id,
        razorpay_signature=payload.razorpay_signature,
    ):
        update_payment_doc(
            payment["payment_reference"],
            {"payment_status": "failed", "failure_reason": "Invalid Razorpay payment link signature."},
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid Razorpay payment link signature.")

    plink_details = fetch_razorpay_payment_link(payload.razorpay_payment_link_id)
    if plink_details.get("status") != "paid":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Payment link is not marked paid by Razorpay.")
    paid_amount = int(plink_details.get("amount_paid", plink_details.get("amount", 0)))
    if paid_amount != int(order["total_amount_paise"]):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Paid amount does not match order total.")

    updated = _finalize_paid_order(
        order=order,
        payment=payment,
        razorpay_payment_id=payload.razorpay_payment_id,
        actor_id=actor_id,
        signature_verified=True,
    )
    return PharmacyPaymentResponse(**updated)


def verify_payment_by_id_service(
    payload: RazorpayVerifyPaymentIdRequest,
    actor_id: str,
) -> PharmacyPaymentResponse:
    order = get_order_by_number(payload.order_number)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pharmacy order not found.")
    if order.get("order_status") == "cancelled":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cancelled orders cannot be paid.")

    if not has_razorpay_api_keys():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Razorpay API keys (RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET) are not configured in backend .env. "
                "Add your Razorpay API keys to verify Razorpay.me Payment IDs."
            ),
        )

    payment = (
        get_active_payment_for_order(order["order_number"], "razorpay_me")
        or get_active_payment_for_order(order["order_number"], "razorpay_payment_link")
        or (get_payment_by_razorpay_order(order["razorpay_order_id"]) if order.get("razorpay_order_id") else None)
    )
    if payment and payment.get("payment_status") == "paid":
        return PharmacyPaymentResponse(**payment)

    rzp_pay_id = payload.razorpay_payment_id.strip()
    rzp_pay = fetch_razorpay_payment(rzp_pay_id)
    if rzp_pay.get("status") not in {"captured", "authorized"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Razorpay payment {rzp_pay_id} is not captured (status: {rzp_pay.get('status')}).",
        )
    if int(rzp_pay.get("amount", 0)) != int(order["total_amount_paise"]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Paid amount in Razorpay does not match the order total.",
        )
    if str(rzp_pay.get("currency", "INR")).upper() != "INR":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid payment currency.")

    if payment is None:
        payment = insert_payment_doc(
            {
                "pharmacy_order_id": order["order_number"],
                "invoice_id": order.get("invoice_number"),
                "patient_id": order["patient_id"],
                "visit_id": order.get("visit_id"),
                "amount_paise": int(order["total_amount_paise"]),
                "currency": "INR",
                "gateway": "razorpay_me",
                "razorpay_order_id": f"razorpay_me:{order['order_number']}",
                "razorpay_payment_link_id": None,
                "payment_link_url": settings.razorpay_payment_page_url,
                "razorpay_payment_id": None,
                "payment_method": None,
                "payment_status": "pending",
                "signature_verified": False,
                "webhook_verified": False,
                "refund_amount_paise": 0,
                "refund_status": None,
                "failure_reason": None,
                "verified_at": None,
            }
        )

    try:
        updated = _finalize_paid_order(
            order=order,
            payment=payment,
            razorpay_payment_id=rzp_pay_id,
            actor_id=actor_id,
            payment_method=rzp_pay.get("method"),
            signature_verified=False,
            webhook_verified=False,
        )
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Razorpay payment ID {rzp_pay_id} is already linked to another order.",
        )
    return PharmacyPaymentResponse(**updated)


def _finalize_paid_order(
    order: dict,
    payment: dict,
    razorpay_payment_id: str,
    actor_id: str,
    payment_method: str | None = None,
    signature_verified: bool = False,
    webhook_verified: bool = False,
) -> dict:
    now = datetime.now(timezone.utc)
    if payment.get("payment_status") == "paid":
        return payment

    updated_payment = update_payment_doc(
        payment["payment_reference"],
        {
            "razorpay_payment_id": razorpay_payment_id,
            "payment_method": payment_method or payment.get("payment_method"),
            "payment_status": "paid",
            "signature_verified": signature_verified or payment.get("signature_verified", False),
            "webhook_verified": webhook_verified or payment.get("webhook_verified", False),
            "verified_at": now,
        },
    )
    update_order_doc(
        order["order_number"],
        {
            "order_status": "completed",
            "payment_status": "paid",
            "dispensing_status": "dispensed",
            "razorpay_payment_id": razorpay_payment_id,
        },
    )
    update_invoice_status(order["order_number"], "paid")
    deduct_stock_for_order(order["order_number"], order.get("items", []), actor_id=actor_id)

    log_audit_event(
        event_type="pharmacy_payment_verified",
        resource_type=PAYMENTS_COL,
        resource_id=payment["payment_reference"],
        status="success",
        metadata={
            "actor_id": actor_id,
            "order_number": order["order_number"],
            "amount_paise": int(order["total_amount_paise"]),
        },
    )
    return updated_payment


def confirm_manual_payment_service(
    payload: ManualPaymentConfirmRequest,
    actor_id: str,
) -> PharmacyPaymentResponse:
    """Confirm Razorpay.me / staff-verified payment without requiring Razorpay API keys."""
    order = get_order_by_number(payload.order_number)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pharmacy order not found.")
    if order.get("order_status") == "cancelled":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cancelled orders cannot be paid.")

    payment = (
        get_active_payment_for_order(order["order_number"], "razorpay_me")
        or get_active_payment_for_order(order["order_number"], "razorpay_payment_link")
        or (get_payment_by_razorpay_order(order["razorpay_order_id"]) if order.get("razorpay_order_id") else None)
    )
    if payment and payment.get("payment_status") == "paid":
        return PharmacyPaymentResponse(**payment)

    if payment is None:
        payment = insert_payment_doc(
            {
                "pharmacy_order_id": order["order_number"],
                "invoice_id": order.get("invoice_number"),
                "patient_id": order["patient_id"],
                "visit_id": order.get("visit_id"),
                "amount_paise": int(order["total_amount_paise"]),
                "currency": "INR",
                "gateway": "razorpay_me",
                "razorpay_order_id": f"razorpay_me:{order['order_number']}",
                "razorpay_payment_link_id": None,
                "payment_link_url": settings.razorpay_payment_page_url,
                "razorpay_payment_id": None,
                "payment_method": None,
                "payment_status": "pending",
                "signature_verified": False,
                "webhook_verified": False,
                "refund_amount_paise": 0,
                "refund_status": None,
                "failure_reason": None,
                "verified_at": None,
            }
        )

    rzp_pay_id = (payload.razorpay_payment_id or "").strip() or f"staff_{payment['payment_reference']}"
    try:
        updated = _finalize_paid_order(
            order=order,
            payment=payment,
            razorpay_payment_id=rzp_pay_id,
            actor_id=actor_id,
            payment_method="razorpay_me_staff_confirmed",
            signature_verified=False,
            webhook_verified=False,
        )
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Razorpay payment ID {rzp_pay_id} is already linked to another order.",
        )

    log_audit_event(
        event_type="pharmacy_payment_staff_confirmed",
        resource_type=PAYMENTS_COL,
        resource_id=payment["payment_reference"],
        status="success",
        metadata={"actor_id": actor_id, "order_number": order["order_number"]},
    )
    return PharmacyPaymentResponse(**updated)


def verify_razorpay_payment_service(
    payload: RazorpayVerifyPaymentRequest,
    actor_id: str,
) -> PharmacyPaymentResponse:
    order = get_order_by_number(payload.order_number)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pharmacy order not found.")
    if not order.get("razorpay_order_id") or order["razorpay_order_id"] != payload.razorpay_order_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Razorpay order ID does not match the server-stored order.",
        )

    payment = get_payment_by_razorpay_order(order["razorpay_order_id"])
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment record not found.")

    if payment.get("payment_status") == "paid":
        return PharmacyPaymentResponse(**payment)

    if not verify_checkout_signature(
        razorpay_order_id=order["razorpay_order_id"],
        razorpay_payment_id=payload.razorpay_payment_id,
        razorpay_signature=payload.razorpay_signature,
    ):
        update_payment_doc(
            payment["payment_reference"],
            {"payment_status": "failed", "failure_reason": "Invalid Razorpay signature."},
        )
        update_order_doc(order["order_number"], {"payment_status": "failed"})
        log_audit_event(
            event_type="pharmacy_payment_signature_failed",
            resource_type=PAYMENTS_COL,
            resource_id=payment["payment_reference"],
            status="failure",
            metadata={"actor_id": actor_id, "order_number": order["order_number"]},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Razorpay payment signature verification failed.",
        )

    # Confirm captured status & exact amount from Razorpay API
    rzp_payment = fetch_razorpay_payment(payload.razorpay_payment_id)
    if int(rzp_payment.get("amount", -1)) != int(order["total_amount_paise"]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Captured payment amount does not match invoice total.",
        )
    if rzp_payment.get("status") not in {"captured", "authorized"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Razorpay payment status is '{rzp_payment.get('status')}', not captured.",
        )

    finalized = _finalize_paid_order(
        order=order,
        payment=payment,
        razorpay_payment_id=payload.razorpay_payment_id,
        actor_id=actor_id,
        payment_method=payload.payment_method or rzp_payment.get("method"),
        signature_verified=True,
    )
    return PharmacyPaymentResponse(**finalized)


def record_payment_failure_service(
    payload: RazorpayFailureRequest,
    actor_id: str,
) -> PharmacyOrderResponse:
    order = get_order_by_number(payload.order_number)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pharmacy order not found.")
    if order["payment_status"] == "paid":
        return PharmacyOrderResponse(**order)

    if order.get("razorpay_order_id"):
        payment = get_payment_by_razorpay_order(order["razorpay_order_id"])
        if payment and payment.get("payment_status") != "paid":
            update_payment_doc(
                payment["payment_reference"],
                {
                    "payment_status": payload.status,
                    "failure_reason": payload.failure_reason or f"Checkout {payload.status}",
                },
            )
    updated = update_order_doc(order["order_number"], {"payment_status": payload.status})
    log_audit_event(
        event_type=f"pharmacy_payment_{payload.status}",
        resource_type=ORDERS_COL,
        resource_id=order["order_number"],
        status="failure",
        metadata={"actor_id": actor_id},
    )
    return PharmacyOrderResponse(**updated)


def process_razorpay_webhook_service(raw_body: bytes, signature_header: str) -> dict:
    if not signature_header or not verify_webhook_signature(raw_body, signature_header):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Razorpay webhook signature.",
        )

    event_payload = json.loads(raw_body.decode("utf-8"))
    event_type = str(event_payload.get("event") or "")
    pay_entity = (event_payload.get("payload") or {}).get("payment", {}).get("entity", {})
    ord_entity = (event_payload.get("payload") or {}).get("order", {}).get("entity", {})
    plink_entity = (event_payload.get("payload") or {}).get("payment_link", {}).get("entity", {})

    rzp_order_id = pay_entity.get("order_id") or ord_entity.get("id")
    rzp_plink_id = plink_entity.get("id")
    rzp_payment_id = pay_entity.get("id")
    event_key = f"{event_type}:{rzp_plink_id or rzp_order_id}:{rzp_payment_id}"

    if not record_webhook_event_once(event_key, event_type):
        return {"status": "duplicate_ignored", "event": event_type}

    if not rzp_order_id and not rzp_plink_id:
        return {"status": "ignored_no_order_id", "event": event_type}

    payment = get_payment_by_payment_link_id(rzp_plink_id) if rzp_plink_id else None
    if payment is None and rzp_order_id:
        payment = get_payment_by_razorpay_order(rzp_order_id)
    if payment is None:
        return {"status": "order_not_found", "event": event_type}
    order = get_order_by_number(payment["pharmacy_order_id"])
    if order is None:
        return {"status": "order_not_found", "event": event_type}

    if event_type in {"payment.captured", "order.paid", "payment_link.paid"} and rzp_payment_id:
        _finalize_paid_order(
            order=order,
            payment=payment,
            razorpay_payment_id=rzp_payment_id,
            actor_id="razorpay_webhook",
            payment_method=pay_entity.get("method"),
            webhook_verified=True,
        )
    elif event_type == "payment.failed":
        if payment.get("payment_status") != "paid":
            update_payment_doc(
                payment["payment_reference"],
                {
                    "payment_status": "failed",
                    "failure_reason": pay_entity.get("error_description") or "Webhook payment.failed",
                    "webhook_verified": True,
                },
            )
            update_order_doc(order["order_number"], {"payment_status": "failed"})

    return {"status": "processed", "event": event_type}


def refund_pharmacy_payment_service(
    payment_reference: str,
    payload: PharmacyRefundRequest,
    actor_id: str,
) -> PharmacyPaymentResponse:
    payment = get_payment_by_reference(payment_reference)
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found.")
    if payment.get("payment_status") not in {"paid", "partially_refunded"} or not payment.get("razorpay_payment_id"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only captured paid transactions can be refunded.",
        )

    already_refunded = int(payment.get("refund_amount_paise", 0))
    remaining = int(payment["amount_paise"]) - already_refunded
    req_paise = _inr_to_paise(payload.amount_inr) if payload.amount_inr else remaining
    if req_paise <= 0 or req_paise > remaining:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Refund amount exceeds remaining refundable balance.",
        )

    refund_razorpay_payment(
        razorpay_payment_id=payment["razorpay_payment_id"],
        amount_paise=req_paise,
        notes={"reason": payload.reason, "payment_reference": payment_reference},
    )

    new_refund_total = already_refunded + req_paise
    new_pay_status = "refunded" if new_refund_total >= int(payment["amount_paise"]) else "partially_refunded"
    updated_pay = update_payment_doc(
        payment_reference,
        {
            "refund_amount_paise": new_refund_total,
            "refund_status": new_pay_status,
            "payment_status": new_pay_status,
        },
    )
    update_order_doc(payment["pharmacy_order_id"], {"payment_status": new_pay_status})
    update_invoice_status(payment["pharmacy_order_id"], new_pay_status)

    log_audit_event(
        event_type="pharmacy_payment_refunded",
        resource_type=PAYMENTS_COL,
        resource_id=payment_reference,
        status="success",
        metadata={"actor_id": actor_id, "refund_amount_paise": req_paise},
    )
    return PharmacyPaymentResponse(**updated_pay)


# --- Patient 360° & Dashboard Reports ---

def get_patient_pharmacy_profile(patient_id: str) -> dict:
    if get_patient_record(patient_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient record not found.")

    _, orders = list_orders(patient_id=patient_id, limit=200)
    payments = list_payments_for_patient(patient_id, limit=200)
    invoices = list(
        database[INVOICES_COL]
        .find({"patient_id": patient_id}, {"_id": 0})
        .sort("issued_at", -1)
        .limit(200)
    )

    non_cancelled_invoices = [inv for inv in invoices if inv.get("invoice_status") != "cancelled"]
    total_billed = sum(int(inv.get("total_amount_paise", 0)) for inv in non_cancelled_invoices)
    total_paid = sum(
        int(p.get("amount_paise", 0))
        for p in payments
        if p.get("payment_status") in {"paid", "partially_refunded", "refunded"}
    )
    total_refunded = sum(int(p.get("refund_amount_paise", 0)) for p in payments)
    outstanding = max(0, total_billed - total_paid)
    medicines_dispensed = sum(
        sum(int(it.get("quantity", 0)) for it in o.get("items", []))
        for o in orders
        if o.get("dispensing_status") == "dispensed"
    )

    return {
        "patient_id": patient_id,
        "summary": {
            "total_orders": len(orders),
            "total_medicines_dispensed": medicines_dispensed,
            "total_billed_paise": total_billed,
            "total_paid_paise": total_paid,
            "outstanding_paise": outstanding,
            "total_refunded_paise": total_refunded,
            "currency": "INR",
        },
        "orders": orders,
        "payments": payments,
        "invoices": invoices,
    }


def get_pharmacy_reports_service(
    start_date: str | None = None,
    end_date: str | None = None,
    patient_id: str | None = None,
    order_status: str | None = None,
    payment_status: str | None = None,
    pharmacist_id: str | None = None,
) -> dict:
    _, orders = list_orders(
        patient_id=patient_id,
        order_status=order_status,
        payment_status=payment_status,
        pharmacist_id=pharmacist_id,
        start_date=start_date,
        end_date=end_date,
        limit=500,
    )
    today_str = datetime.now(timezone.utc).date().isoformat()
    week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).date().isoformat()

    total_paid_paise = 0
    pending_paise = 0
    failed_count = 0
    today_sales_paise = 0
    weekly_sales_paise = 0
    refunded_paise = 0
    med_freq: dict[str, int] = {}
    pharmacist_counts: dict[str, int] = {}

    for o in orders:
        o_date = o["created_at"].date().isoformat() if isinstance(o["created_at"], datetime) else str(o["created_at"])[:10]
        amt = int(o.get("total_amount_paise", 0))
        pst = o.get("payment_status", "pending")
        if pst in {"paid", "partially_refunded", "refunded"}:
            total_paid_paise += amt
            if o_date == today_str:
                today_sales_paise += amt
            if o_date >= week_ago:
                weekly_sales_paise += amt
        elif pst == "pending" and o.get("order_status") != "cancelled":
            pending_paise += amt
        elif pst == "failed":
            failed_count += 1

        pname = o.get("pharmacist_name") or o.get("pharmacist_id") or "Staff"
        pharmacist_counts[pname] = pharmacist_counts.get(pname, 0) + 1
        for it in o.get("items", []):
            mname = it.get("medicine_name_snapshot", "Medicine")
            med_freq[mname] = med_freq.get(mname, 0) + int(it.get("quantity", 0))

    all_payments = list(database[PAYMENTS_COL].find({}, {"_id": 0, "refund_amount_paise": 1}))
    refunded_paise = sum(int(p.get("refund_amount_paise", 0)) for p in all_payments)

    total_meds = database[CATALOG_COL].count_documents({"is_active": True})
    low_stock_count = database[INVENTORY_COL].count_documents({"stock_status": {"$in": ["low_stock", "out_of_stock"]}})

    return {
        "total_orders": len(orders),
        "today_sales_paise": today_sales_paise,
        "weekly_sales_paise": weekly_sales_paise,
        "total_paid_paise": total_paid_paise,
        "pending_payments_paise": pending_paise,
        "failed_payments_count": failed_count,
        "total_refunded_paise": refunded_paise,
        "total_medicines": total_meds,
        "low_stock_medicines": low_stock_count,
        "top_medicines": [
            {"medicine_name": k, "quantity_dispensed": v}
            for k, v in sorted(med_freq.items(), key=lambda kv: -kv[1])[:10]
        ],
        "activity_by_pharmacist": [
            {"pharmacist": k, "order_count": v}
            for k, v in sorted(pharmacist_counts.items(), key=lambda kv: -kv[1])
        ],
        "recent_orders": orders[:25],
    }
