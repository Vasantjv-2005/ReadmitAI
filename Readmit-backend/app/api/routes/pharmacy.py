from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status

from app.api.deps import require_roles
from app.core.database import database
from app.repositories.pharmacy_repository import (
    INVENTORY_COL,
    get_invoice_by_number,
    get_invoice_by_order,
    get_payment_by_reference,
    list_orders,
    list_payments_for_patient,
)
from app.schemas.auth import UserResponse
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
    RazorpayCreateOrderRequest,
    RazorpayCreateOrderResponse,
    RazorpayFailureRequest,
    RazorpayPaymentLinkResponse,
    RazorpayPaymentLinkVerifyRequest,
    RazorpayVerifyPaymentIdRequest,
    RazorpayVerifyPaymentRequest,
)
from app.services.pharmacy_service import (
    adjust_inventory_service,
    cancel_order_service,
    confirm_manual_payment_service,
    create_medicine_service,
    create_pharmacy_order_service,
    get_medicine_service,
    get_order_service,
    get_patient_pharmacy_profile,
    get_pharmacy_patient_context,
    get_pharmacy_reports_service,
    initiate_payment_link_or_page_service,
    initiate_razorpay_checkout_service,
    list_medicines_service,
    process_razorpay_webhook_service,
    record_payment_failure_service,
    refund_pharmacy_payment_service,
    search_pharmacy_patients,
    update_medicine_service,
    verify_payment_by_id_service,
    verify_payment_link_callback_service,
    verify_razorpay_payment_service,
)

router = APIRouter(tags=["Pharmacy & Medication Billing"])


@router.get("/pharmacy/patients/search")
def search_pharmacy_patients_endpoint(
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=25, ge=1, le=100),
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician")),
) -> list[dict]:
    return search_pharmacy_patients(query=q, limit=limit)


@router.get("/pharmacy/patients/{patient_id}")
def get_pharmacy_patient_endpoint(
    patient_id: str,
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician")),
) -> dict:
    return get_pharmacy_patient_context(patient_id)


@router.post(
    "/pharmacy/medicines",
    response_model=MedicineResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_medicine_endpoint(
    payload: MedicineCreateRequest,
    current_user: UserResponse = Depends(require_roles("admin", "pharmacist")),
) -> MedicineResponse:
    return create_medicine_service(payload, actor_id=current_user.id)


@router.get("/pharmacy/medicines")
def list_medicines_endpoint(
    q: str | None = Query(default=None, max_length=100),
    dosage_form: str | None = Query(default=None, max_length=40),
    category: str | None = Query(default=None, max_length=80),
    active_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician")),
) -> dict:
    return list_medicines_service(
        search=q,
        dosage_form=dosage_form,
        category=category,
        active_only=active_only,
        limit=limit,
        skip=skip,
    )


@router.get("/pharmacy/medicines/search")
def search_medicines_endpoint(
    q: str = Query(min_length=1, max_length=100),
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician")),
) -> dict:
    return list_medicines_service(search=q, active_only=True, limit=25, skip=0)


@router.get("/pharmacy/medicines/{medicine_id}", response_model=MedicineResponse)
def get_medicine_endpoint(
    medicine_id: str,
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician")),
) -> MedicineResponse:
    return get_medicine_service(medicine_id)


@router.patch("/pharmacy/medicines/{medicine_id}", response_model=MedicineResponse)
def update_medicine_endpoint(
    medicine_id: str,
    payload: MedicineUpdateRequest,
    current_user: UserResponse = Depends(require_roles("admin", "pharmacist")),
) -> MedicineResponse:
    return update_medicine_service(medicine_id, payload, actor_id=current_user.id)


@router.post("/pharmacy/inventory/adjust")
def adjust_inventory_endpoint(
    payload: InventoryAdjustRequest,
    current_user: UserResponse = Depends(require_roles("admin", "pharmacist")),
) -> dict:
    return adjust_inventory_service(payload, actor_id=current_user.id)


@router.get("/pharmacy/inventory")
def list_inventory_endpoint(
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician")),
) -> list[dict]:
    return list(database[INVENTORY_COL].find({}, {"_id": 0}).limit(200))


@router.post(
    "/pharmacy/orders",
    response_model=PharmacyOrderResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_pharmacy_order_endpoint(
    payload: PharmacyOrderCreateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: UserResponse = Depends(require_roles("admin", "pharmacist")),
) -> PharmacyOrderResponse:
    return create_pharmacy_order_service(
        payload,
        actor_id=current_user.id,
        actor_name=current_user.name,
        idempotency_key=idempotency_key,
    )


@router.get("/pharmacy/orders")
def list_pharmacy_orders_endpoint(
    patient_id: str | None = Query(default=None, max_length=64),
    order_status: str | None = Query(default=None, max_length=30),
    payment_status: str | None = Query(default=None, max_length=30),
    pharmacist_id: str | None = Query(default=None, max_length=64),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician")),
) -> dict:
    total, docs = list_orders(
        patient_id=patient_id,
        order_status=order_status,
        payment_status=payment_status,
        pharmacist_id=pharmacist_id,
        start_date=start_date.isoformat() if start_date else None,
        end_date=end_date.isoformat() if end_date else None,
        limit=limit,
        skip=skip,
    )
    return {
        "total": total,
        "limit": limit,
        "skip": skip,
        "items": [PharmacyOrderResponse(**d) for d in docs],
    }


@router.get("/pharmacy/orders/{order_id}", response_model=PharmacyOrderResponse)
def get_pharmacy_order_endpoint(
    order_id: str,
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician")),
) -> PharmacyOrderResponse:
    return get_order_service(order_id)


@router.patch("/pharmacy/orders/{order_id}/cancel", response_model=PharmacyOrderResponse)
def cancel_pharmacy_order_endpoint(
    order_id: str,
    current_user: UserResponse = Depends(require_roles("admin", "pharmacist")),
) -> PharmacyOrderResponse:
    return cancel_order_service(order_id, actor_id=current_user.id)


@router.get("/pharmacy/invoices/{invoice_id}", response_model=PharmacyInvoiceResponse)
def get_invoice_endpoint(
    invoice_id: str,
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician")),
) -> PharmacyInvoiceResponse:
    doc = get_invoice_by_number(invoice_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found.")
    return PharmacyInvoiceResponse(**doc)


@router.get("/pharmacy/orders/{order_id}/invoice", response_model=PharmacyInvoiceResponse)
def get_order_invoice_endpoint(
    order_id: str,
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician")),
) -> PharmacyInvoiceResponse:
    doc = get_invoice_by_order(order_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found.")
    return PharmacyInvoiceResponse(**doc)


@router.post("/pharmacy/payments/create-order", response_model=RazorpayCreateOrderResponse)
def create_razorpay_order_endpoint(
    payload: RazorpayCreateOrderRequest,
    current_user: UserResponse = Depends(require_roles("admin", "pharmacist")),
) -> RazorpayCreateOrderResponse:
    return initiate_razorpay_checkout_service(payload.order_number, actor_id=current_user.id)


@router.post("/pharmacy/payments/create-link", response_model=RazorpayPaymentLinkResponse)
def create_razorpay_payment_link_endpoint(
    payload: RazorpayCreateOrderRequest,
    current_user: UserResponse = Depends(require_roles("admin", "pharmacist")),
) -> RazorpayPaymentLinkResponse:
    return initiate_payment_link_or_page_service(payload.order_number, actor_id=current_user.id)


@router.post("/pharmacy/payments/verify-link", response_model=PharmacyPaymentResponse)
def verify_razorpay_payment_link_endpoint(
    payload: RazorpayPaymentLinkVerifyRequest,
    current_user: UserResponse = Depends(require_roles("admin", "pharmacist")),
) -> PharmacyPaymentResponse:
    return verify_payment_link_callback_service(payload, actor_id=current_user.id)


@router.post("/pharmacy/payments/verify-payment-id", response_model=PharmacyPaymentResponse)
def verify_razorpay_payment_id_endpoint(
    payload: RazorpayVerifyPaymentIdRequest,
    current_user: UserResponse = Depends(require_roles("admin", "pharmacist")),
) -> PharmacyPaymentResponse:
    return verify_payment_by_id_service(payload, actor_id=current_user.id)


@router.post("/pharmacy/payments/confirm-manual", response_model=PharmacyPaymentResponse)
def confirm_manual_payment_endpoint(
    payload: ManualPaymentConfirmRequest,
    current_user: UserResponse = Depends(require_roles("admin", "pharmacist")),
) -> PharmacyPaymentResponse:
    return confirm_manual_payment_service(payload, actor_id=current_user.id)


@router.post("/pharmacy/payments/verify", response_model=PharmacyPaymentResponse)
def verify_razorpay_payment_endpoint(
    payload: RazorpayVerifyPaymentRequest,
    current_user: UserResponse = Depends(require_roles("admin", "pharmacist")),
) -> PharmacyPaymentResponse:
    return verify_razorpay_payment_service(payload, actor_id=current_user.id)


@router.post("/pharmacy/payments/fail", response_model=PharmacyOrderResponse)
def record_payment_failure_endpoint(
    payload: RazorpayFailureRequest,
    current_user: UserResponse = Depends(require_roles("admin", "pharmacist")),
) -> PharmacyOrderResponse:
    return record_payment_failure_service(payload, actor_id=current_user.id)


@router.post("/pharmacy/payments/webhook")
async def razorpay_webhook_endpoint(
    request: Request,
    x_razorpay_signature: str = Header(default="", alias="X-Razorpay-Signature"),
) -> dict:
    raw_body = await request.body()
    return process_razorpay_webhook_service(raw_body, x_razorpay_signature)


@router.get("/pharmacy/payments/{payment_id}", response_model=PharmacyPaymentResponse)
def get_payment_endpoint(
    payment_id: str,
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician")),
) -> PharmacyPaymentResponse:
    doc = get_payment_by_reference(payment_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found.")
    return PharmacyPaymentResponse(**doc)


@router.post("/pharmacy/payments/{payment_id}/refund", response_model=PharmacyPaymentResponse)
def refund_payment_endpoint(
    payment_id: str,
    payload: PharmacyRefundRequest,
    current_user: UserResponse = Depends(require_roles("admin")),
) -> PharmacyPaymentResponse:
    return refund_pharmacy_payment_service(payment_id, payload, actor_id=current_user.id)


@router.get("/pharmacy/reports")
def get_pharmacy_reports_endpoint(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    patient_id: str | None = Query(default=None, max_length=64),
    order_status: str | None = Query(default=None, max_length=30),
    payment_status: str | None = Query(default=None, max_length=30),
    pharmacist_id: str | None = Query(default=None, max_length=64),
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician")),
) -> dict:
    return get_pharmacy_reports_service(
        start_date=start_date.isoformat() if start_date else None,
        end_date=end_date.isoformat() if end_date else None,
        patient_id=patient_id,
        order_status=order_status,
        payment_status=payment_status,
        pharmacist_id=pharmacist_id,
    )


@router.get("/patients/{patient_id}/pharmacy")
def get_patient_pharmacy_endpoint(
    patient_id: str,
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician", "care_team")),
) -> dict:
    return get_patient_pharmacy_profile(patient_id)


@router.get("/patients/{patient_id}/pharmacy/orders")
def get_patient_pharmacy_orders_endpoint(
    patient_id: str,
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician", "care_team")),
) -> list[dict]:
    return get_patient_pharmacy_profile(patient_id)["orders"]


@router.get("/patients/{patient_id}/pharmacy/payments")
def get_patient_pharmacy_payments_endpoint(
    patient_id: str,
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician", "care_team")),
) -> list[dict]:
    get_patient_pharmacy_profile(patient_id)
    return list_payments_for_patient(patient_id)


@router.get("/patients/{patient_id}/pharmacy/summary")
def get_patient_pharmacy_summary_endpoint(
    patient_id: str,
    _: UserResponse = Depends(require_roles("admin", "pharmacist", "clinician", "care_team")),
) -> dict:
    return get_patient_pharmacy_profile(patient_id)["summary"]
