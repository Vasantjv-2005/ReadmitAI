from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

DosageForm = Literal[
    "tablet",
    "capsule",
    "syrup",
    "injection",
    "inhaler",
    "drops",
    "ointment",
    "other",
]
OrderStatus = Literal["draft", "confirmed", "cancelled", "completed"]
PaymentStatus = Literal[
    "pending",
    "authorized",
    "paid",
    "failed",
    "cancelled",
    "partially_refunded",
    "refunded",
]
DispensingStatus = Literal["pending", "partially_dispensed", "dispensed", "cancelled"]


class MedicineCreateRequest(BaseModel):
    medicine_name: str = Field(min_length=2, max_length=120)
    generic_name: str = Field(default="", max_length=120)
    brand_name: str | None = Field(default=None, max_length=120)
    strength: str = Field(default="", max_length=60)
    dosage_form: DosageForm = "tablet"
    unit_of_measurement: str = Field(default="strip", max_length=40)
    manufacturer: str | None = Field(default=None, max_length=120)
    category: str = Field(default="Tablets", max_length=80)
    description: str | None = Field(default=None, max_length=300)
    unit_price_inr: float = Field(gt=0, le=100000)
    tax_rate: float = Field(ge=0, le=28, default=0.0)
    requires_prescription: bool = False
    initial_stock: int = Field(ge=0, default=0)
    batch_number: str | None = Field(default=None, max_length=60)
    expiry_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    reorder_level: int = Field(ge=0, default=10)

    @field_validator("medicine_name")
    @classmethod
    def strip_required(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("medicine_name must be at least 2 characters.")
        return stripped

    @field_validator("generic_name", "strength", "category")
    @classmethod
    def strip_optional_str(cls, value: str) -> str:
        return value.strip()


class MedicineUpdateRequest(BaseModel):
    medicine_name: str | None = Field(default=None, min_length=2, max_length=120)
    generic_name: str | None = Field(default=None, min_length=2, max_length=120)
    brand_name: str | None = Field(default=None, max_length=120)
    strength: str | None = Field(default=None, min_length=1, max_length=60)
    dosage_form: DosageForm | None = None
    unit_of_measurement: str | None = Field(default=None, max_length=40)
    manufacturer: str | None = Field(default=None, max_length=120)
    category: str | None = Field(default=None, max_length=80)
    unit_price_inr: float | None = Field(default=None, gt=0, le=100000)
    tax_rate: float | None = Field(default=None, ge=0, le=28)
    requires_prescription: bool | None = None
    is_active: bool | None = None


class MedicineResponse(BaseModel):
    medicine_id: str
    medicine_name: str
    generic_name: str = ""
    brand_name: str | None = None
    strength: str = ""
    dosage_form: DosageForm
    unit_of_measurement: str = "strip"
    manufacturer: str | None = None
    category: str = "Tablets"
    description: str | None = None
    unit_price_paise: int
    unit_price_inr: float
    tax_rate: float
    requires_prescription: bool
    is_active: bool
    available_stock: int = 0
    stock_status: str = "not_tracked"
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime


class InventoryAdjustRequest(BaseModel):
    medicine_id: str = Field(min_length=1, max_length=64)
    batch_number: str = Field(min_length=1, max_length=60)
    expiry_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    quantity_delta: int = Field(ge=-100000, le=100000)
    reorder_level: int = Field(ge=0, default=10)
    reason: str = Field(min_length=2, max_length=200)


class PharmacyOrderItemInput(BaseModel):
    medicine_id: str = Field(min_length=1, max_length=64)
    quantity: int = Field(ge=1, le=1000)
    discount_inr: float = Field(ge=0, le=50000, default=0.0)
    dosage_instructions: str | None = Field(default=None, max_length=300)
    duration_days: int | None = Field(default=None, ge=1, le=365)
    prescription_item_id: str | None = Field(default=None, max_length=64)


class PharmacyOrderCreateRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=64)
    visit_id: str | None = Field(default=None, max_length=64)
    prescription_id: str | None = Field(default=None, max_length=64)
    prescription_reference: str | None = Field(default=None, max_length=120)
    items: list[PharmacyOrderItemInput] = Field(min_length=1, max_length=50)
    order_discount_inr: float = Field(ge=0, le=50000, default=0.0)
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)


class PharmacyOrderItemResponse(BaseModel):
    pharmacy_order_id: str
    patient_id: str
    visit_id: str | None = None
    medicine_id: str
    medicine_name_snapshot: str
    generic_name_snapshot: str
    strength_snapshot: str
    dosage_form_snapshot: str
    quantity: int
    unit_price_paise: int
    tax_rate: float
    discount_paise: int
    line_subtotal_paise: int
    line_tax_paise: int
    line_total_paise: int
    dosage_instructions: str | None = None
    duration_days: int | None = None
    prescription_item_id: str | None = None


class PharmacyOrderResponse(BaseModel):
    order_number: str
    patient_id: str
    patient_name_snapshot: str | None = None
    visit_id: str | None = None
    prescription_id: str | None = None
    prescription_reference: str | None = None
    pharmacist_id: str
    pharmacist_name: str | None = None
    items: list[PharmacyOrderItemResponse] = Field(default_factory=list)
    subtotal_paise: int
    tax_paise: int
    discount_paise: int
    total_amount_paise: int
    currency: str = "INR"
    order_status: OrderStatus
    payment_status: PaymentStatus
    dispensing_status: DispensingStatus
    notes: str | None = None
    invoice_number: str | None = None
    razorpay_order_id: str | None = None
    razorpay_payment_id: str | None = None
    razorpay_payment_link_id: str | None = None
    payment_link_url: str | None = None
    idempotent_replay: bool = False
    created_at: datetime
    updated_at: datetime


class RazorpayCreateOrderRequest(BaseModel):
    order_number: str = Field(min_length=1, max_length=64)


class RazorpayCreateOrderResponse(BaseModel):
    payment_reference: str
    order_number: str
    invoice_number: str | None = None
    razorpay_order_id: str
    razorpay_key_id: str
    amount_paise: int
    currency: str = "INR"
    mode: str = "test"
    patient_id: str
    patient_name: str | None = None


class RazorpayPaymentLinkResponse(BaseModel):
    payment_reference: str
    order_number: str
    invoice_number: str | None = None
    patient_id: str
    amount_paise: int
    currency: str = "INR"
    gateway: Literal["razorpay_payment_link", "razorpay_me"]
    payment_status: PaymentStatus
    payment_url: str
    razorpay_payment_link_id: str | None = None
    supports_dynamic_amount: bool
    supports_auto_verification: bool
    message: str


class RazorpayPaymentLinkVerifyRequest(BaseModel):
    razorpay_payment_link_id: str = Field(min_length=1, max_length=100)
    razorpay_payment_link_reference_id: str = Field(min_length=1, max_length=100)
    razorpay_payment_link_status: str = Field(min_length=1, max_length=40)
    razorpay_payment_id: str = Field(min_length=1, max_length=100)
    razorpay_signature: str = Field(min_length=1, max_length=256)


class RazorpayVerifyPaymentIdRequest(BaseModel):
    order_number: str = Field(min_length=1, max_length=64)
    razorpay_payment_id: str = Field(min_length=6, max_length=100)


class ManualPaymentConfirmRequest(BaseModel):
    order_number: str = Field(min_length=1, max_length=64)
    razorpay_payment_id: str | None = Field(default=None, max_length=100)


class RazorpayVerifyPaymentRequest(BaseModel):
    order_number: str = Field(min_length=1, max_length=64)
    razorpay_order_id: str = Field(min_length=1, max_length=100)
    razorpay_payment_id: str = Field(min_length=1, max_length=100)
    razorpay_signature: str = Field(min_length=1, max_length=256)
    payment_method: str | None = Field(default=None, max_length=60)


class RazorpayFailureRequest(BaseModel):
    order_number: str = Field(min_length=1, max_length=64)
    razorpay_order_id: str | None = Field(default=None, max_length=100)
    status: Literal["failed", "cancelled"] = "failed"
    failure_reason: str | None = Field(default=None, max_length=300)


class PharmacyRefundRequest(BaseModel):
    amount_inr: float | None = Field(default=None, gt=0, le=1000000)
    reason: str = Field(min_length=2, max_length=300)


class PharmacyPaymentResponse(BaseModel):
    payment_reference: str
    pharmacy_order_id: str
    invoice_id: str | None = None
    patient_id: str
    visit_id: str | None = None
    amount_paise: int
    currency: str = "INR"
    gateway: str = "razorpay"
    razorpay_order_id: str
    razorpay_payment_link_id: str | None = None
    payment_link_url: str | None = None
    razorpay_payment_id: str | None = None
    payment_method: str | None = None
    payment_status: PaymentStatus
    signature_verified: bool = False
    webhook_verified: bool = False
    refund_amount_paise: int = 0
    refund_status: str | None = None
    failure_reason: str | None = None
    created_at: datetime
    updated_at: datetime
    verified_at: datetime | None = None


class PharmacyInvoiceResponse(BaseModel):
    invoice_number: str
    pharmacy_order_id: str
    patient_id: str
    visit_id: str | None = None
    patient_name_snapshot: str | None = None
    items_snapshot: list[dict] = Field(default_factory=list)
    subtotal_paise: int
    tax_paise: int
    discount_paise: int
    total_amount_paise: int
    currency: str = "INR"
    invoice_status: str
    issued_by: str
    issued_at: datetime
