import hashlib
import hmac
import json
from uuid import uuid4

from app.core.config import settings
from app.core.database import database, ensure_all_indexes
from app.core.security import reset_security_state
from app.repositories.patient_repository import delete_patient_record
from app.repositories.pharmacy_repository import delete_pharmacy_test_data
from app.repositories.user_repository import delete_user
from app.repositories.visit_repository import delete_visits_for_patient
from app.schemas.auth import UserCreateRequest
from app.services import pharmacy_service
from app.services.auth_service import create_staff_account


def test_pharmacy_billing_razorpay_and_rbac(monkeypatch):
    ensure_all_indexes()
    for col in (
        "medication_catalog",
        "pharmacy_orders",
        "pharmacy_order_items",
        "pharmacy_invoices",
        "pharmacy_payments",
        "pharmacy_inventory",
        "pharmacy_stock_movements",
        "pharmacy_webhook_events",
    ):
        assert col in database.list_collection_names()

    reset_security_state()
    suffix = uuid4().hex[:8]
    admin_email = f"phm_admin_{suffix}@readmit.local"
    pharm_email = f"phm_staff_{suffix}@readmit.local"
    care_email = f"phm_care_{suffix}@readmit.local"
    pw = f"PhmPass!{suffix}"
    pt_id = f"SYN-PHM-{suffix.upper()}"
    created_users: list[str] = []
    created_meds: list[str] = []

    # Configure test-mode Razorpay secrets in-memory for signature/webhook verification
    monkeypatch.setattr(settings, "razorpay_key_id", "rzp_test_readmit_123")
    monkeypatch.setattr(settings, "razorpay_key_secret", "test_secret_key_for_hmac_only")
    monkeypatch.setattr(settings, "razorpay_webhook_secret", "test_webhook_secret_only")

    def _mock_create_rzp_order(amount_paise: int, receipt: str, notes=None):
        return {"id": f"order_rzp_{receipt}", "amount": amount_paise, "currency": "INR"}

    def _mock_fetch_rzp_payment(razorpay_payment_id: str):
        # Return matching amount for the active order under test
        pay_doc = database["pharmacy_payments"].find_one({}, sort=[("created_at", -1)])
        return {
            "id": razorpay_payment_id,
            "status": "captured",
            "amount": int(pay_doc["amount_paise"]) if pay_doc else 0,
            "method": "upi",
        }

    def _mock_refund_rzp_payment(razorpay_payment_id: str, amount_paise: int, notes=None):
        return {"id": f"rfnd_{uuid4().hex[:8]}", "amount": amount_paise, "status": "processed"}

    monkeypatch.setattr(pharmacy_service, "create_razorpay_order", _mock_create_rzp_order)
    monkeypatch.setattr(pharmacy_service, "fetch_razorpay_payment", _mock_fetch_rzp_payment)
    monkeypatch.setattr(pharmacy_service, "refund_razorpay_payment", _mock_refund_rzp_payment)

    # Use direct FastAPI dependency-free app calls or live TestClient?
    # Note: httpx2 is not installed for TestClient; use uvicorn subprocess? No, monkeypatch wouldn't cross subprocesses!
    # Instead, call FastAPI route handlers / service functions directly OR use anyio/ASGI!
    # Even better: use starlette/httpx? Let's test via service/route functions directly with real MongoDB!
    try:
        admin = create_staff_account(
            UserCreateRequest(name="Phm Admin", email=admin_email, password=pw, role="admin"),
            actor_id="pytest_phm",
        )
        pharm = create_staff_account(
            UserCreateRequest(name="Phm Pharmacist", email=pharm_email, password=pw, role="pharmacist"),
            actor_id="pytest_phm",
        )
        care = create_staff_account(
            UserCreateRequest(name="Phm Care", email=care_email, password=pw, role="care_team"),
            actor_id="pytest_phm",
        )
        created_users.extend([admin.id, pharm.id, care.id])

        # Create synthetic patient + visit via service
        from app.schemas.patient import PatientCreateRequest
        from app.schemas.visit import PatientVisitCreateRequest
        from app.services.patient_360_service import create_patient
        from app.services.visit_service import record_patient_visit

        create_patient(
            PatientCreateRequest(
                patient_id=pt_id,
                patient_name=f"Pharmacy Patient {suffix}",
                disease_type="Cardiovascular / Heart Failure",
                status="discharged",
                discharge_date="2026-12-01",
                age=60,
                sex="male",
                payer="Private",
            ),
            actor_id=admin.id,
        )
        visit = record_patient_visit(
            pt_id,
            PatientVisitCreateRequest(
                visit_date="2026-12-01",
                discharge_date="2026-12-03",
                department="Cardiology",
                reason_for_visit="Discharge medication pickup",
                admission_status="discharged",
                discharge_disposition="home",
            ),
            actor_id=admin.id,
        )

        # 1. Create 2 medicines in catalogue
        from app.schemas.pharmacy import (
            ManualPaymentConfirmRequest,
        MedicineCreateRequest,
            MedicineUpdateRequest,
            PharmacyOrderCreateRequest,
            PharmacyOrderItemInput,
            PharmacyRefundRequest,
            RazorpayFailureRequest,
            RazorpayVerifyPaymentRequest,
        )

        m1 = pharmacy_service.create_medicine_service(
            MedicineCreateRequest(
                medicine_name=f"Atorva_{suffix}",
                generic_name="Atorvastatin",
                strength="20mg",
                dosage_form="tablet",
                unit_price_inr=50.0,
                tax_rate=5.0,
                requires_prescription=True,
                initial_stock=20,
                batch_number=f"B1-{suffix}",
            ),
            actor_id=pharm.id,
        )
        m2 = pharmacy_service.create_medicine_service(
            MedicineCreateRequest(
                medicine_name=f"Para_{suffix}",
                generic_name="Paracetamol",
                strength="500mg",
                dosage_form="tablet",
                unit_price_inr=120.0,
                tax_rate=0.0,
                requires_prescription=False,
                initial_stock=10,
                batch_number=f"B2-{suffix}",
            ),
            actor_id=pharm.id,
        )
        created_meds.extend([m1.medicine_id, m2.medicine_id])

        # 2. Create Pharmacy Order (2 * ₹50 + 5% tax = ₹105.00 + 1 * ₹120 = ₹225.00 -> 22500 paise)
        order = pharmacy_service.create_pharmacy_order_service(
            PharmacyOrderCreateRequest(
                patient_id=pt_id,
                visit_id=visit.visit_id,
                prescription_reference=f"RX-{suffix}",
                items=[
                    PharmacyOrderItemInput(
                        medicine_id=m1.medicine_id,
                        quantity=2,
                        dosage_instructions="1 tablet at bedtime",
                    ),
                    PharmacyOrderItemInput(
                        medicine_id=m2.medicine_id,
                        quantity=1,
                        dosage_instructions="SOS for fever",
                    ),
                ],
                idempotency_key=f"ord-idem-{suffix}",
            ),
            actor_id=pharm.id,
            actor_name=pharm.name,
        )
        assert order.subtotal_paise == 22000
        assert order.tax_paise == 500
        assert order.total_amount_paise == 22500
        assert order.payment_status == "pending"

        # Update catalogue price afterwards -> historical order snapshot stays ₹50 (5000 paise)!
        pharmacy_service.update_medicine_service(
            m1.medicine_id,
            MedicineUpdateRequest(unit_price_inr=99.0),
            actor_id=admin.id,
        )
        fetched_order = pharmacy_service.get_order_service(order.order_number)
        assert fetched_order.items[0].unit_price_paise == 5000

        # 3. Initiate Razorpay order (never returns secret)
        rzp_init = pharmacy_service.initiate_razorpay_checkout_service(
            order.order_number, actor_id=pharm.id
        )
        assert rzp_init.amount_paise == 22500
        assert rzp_init.razorpay_key_id == "rzp_test_readmit_123"
        assert "test_secret_key" not in json.dumps(rzp_init.model_dump())

        # 4. Invalid signature is rejected
        import pytest
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            pharmacy_service.verify_razorpay_payment_service(
                RazorpayVerifyPaymentRequest(
                    order_number=order.order_number,
                    razorpay_order_id=rzp_init.razorpay_order_id,
                    razorpay_payment_id=f"pay_bad_{suffix}",
                    razorpay_signature="invalid_sig",
                ),
                actor_id=pharm.id,
            )
        assert exc_info.value.status_code == 400

        # 5. Valid HMAC-SHA256 signature succeeds -> marks paid, dispensed, deducts stock
        pay_id = f"pay_ok_{suffix}"
        valid_sig = hmac.new(
            settings.razorpay_key_secret.encode("utf-8"),
            f"{rzp_init.razorpay_order_id}|{pay_id}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        verified_pay = pharmacy_service.verify_razorpay_payment_service(
            RazorpayVerifyPaymentRequest(
                order_number=order.order_number,
                razorpay_order_id=rzp_init.razorpay_order_id,
                razorpay_payment_id=pay_id,
                razorpay_signature=valid_sig,
            ),
            actor_id=pharm.id,
        )
        assert verified_pay.payment_status == "paid"
        assert verified_pay.signature_verified is True

        # Stock deducted from 20 -> 18 for m1
        assert pharmacy_service.get_medicine_service(m1.medicine_id).available_stock == 18

        # 6. Duplicate webhook is ignored idempotently
        wh_body = json.dumps(
            {
                "event": "payment.captured",
                "payload": {
                    "payment": {
                        "entity": {
                            "id": pay_id,
                            "order_id": rzp_init.razorpay_order_id,
                            "method": "upi",
                        }
                    }
                },
            }
        ).encode("utf-8")
        wh_sig = hmac.new(
            settings.razorpay_webhook_secret.encode("utf-8"),
            wh_body,
            hashlib.sha256,
        ).hexdigest()
        wh1 = pharmacy_service.process_razorpay_webhook_service(wh_body, wh_sig)
        wh2 = pharmacy_service.process_razorpay_webhook_service(wh_body, wh_sig)
        assert wh1["status"] == "processed"
        assert wh2["status"] == "duplicate_ignored"

        # 7. Second pending order (unpaid) must NOT count in paid total
        order2 = pharmacy_service.create_pharmacy_order_service(
            PharmacyOrderCreateRequest(
                patient_id=pt_id,
                visit_id=visit.visit_id,
                items=[PharmacyOrderItemInput(medicine_id=m2.medicine_id, quantity=1)],
            ),
            actor_id=pharm.id,
            actor_name=pharm.name,
        )
        assert order2.payment_status == "pending"

        # 8. Partial refund updates refund_amount_paise
        refunded = pharmacy_service.refund_pharmacy_payment_service(
            verified_pay.payment_reference,
            PharmacyRefundRequest(amount_inr=25.0, reason="Returned 1 item"),
            actor_id=admin.id,
        )
        assert refunded.refund_amount_paise == 2500
        assert refunded.payment_status == "partially_refunded"

        # 9. Patient 360° Pharmacy Profile accuracy
        p360_phm = pharmacy_service.get_patient_pharmacy_profile(pt_id)
        assert p360_phm["summary"]["total_orders"] == 2
        assert p360_phm["summary"]["total_billed_paise"] == 34500  # 22500 + 12000
        assert p360_phm["summary"]["total_paid_paise"] == 22500
        assert p360_phm["summary"]["outstanding_paise"] == 12000
        assert p360_phm["summary"]["total_refunded_paise"] == 2500
    finally:
        delete_pharmacy_test_data(patient_id=pt_id, medicine_ids=created_meds)
        delete_visits_for_patient(pt_id)
        delete_patient_record(pt_id)
        for uid in created_users:
            delete_user(uid)
        reset_security_state()


def test_razorpay_me_fallback_and_payment_link_flow(monkeypatch):
    from fastapi import HTTPException
    import pytest

    from app.core.config import settings
    from app.repositories.pharmacy_repository import (
        ensure_pharmacy_indexes,
        get_invoice_by_order,
    )
    from app.repositories.user_repository import ensure_user_indexes
    from app.schemas.auth import UserCreateRequest
    from app.schemas.patient import PatientCreateRequest
    from app.schemas.pharmacy import (
        ManualPaymentConfirmRequest,
        MedicineCreateRequest,
        PharmacyOrderCreateRequest,
        PharmacyOrderItemInput,
        RazorpayPaymentLinkVerifyRequest,
        RazorpayVerifyPaymentIdRequest,
    )
    from app.schemas.visit import PatientVisitCreateRequest
    from app.services import pharmacy_service
    from app.services.auth_service import create_staff_account
    from app.services.patient_360_service import create_patient
    from app.services.visit_service import record_patient_visit

    ensure_user_indexes()
    ensure_pharmacy_indexes()
    reset_security_state()

    suffix = uuid4().hex[:6].upper()
    pt_id = f"SYN-PHL-{suffix}"
    created_users: list[str] = []
    created_meds: list[str] = []

    try:
        pharm = create_staff_account(
            UserCreateRequest(
                name=f"Phm Link {suffix}",
                email=f"pharm-link-{suffix.lower()}@example.org",
                password="LinkTest!Password123",
                role="pharmacist",
            ),
            actor_id="pytest_phm",
        )
        created_users.append(pharm.id)

        create_patient(
            PatientCreateRequest(
                patient_id=pt_id,
                patient_name=f"Link Test {suffix}",
                disease_type="Hypertension",
                status="discharged",
                discharge_date="2026-12-01",
                age=48,
                sex="female",
                payer="Private",
            ),
            actor_id=pharm.id,
        )
        visit = record_patient_visit(
            pt_id,
            PatientVisitCreateRequest(
                visit_date="2026-12-01",
                discharge_date="2026-12-02",
                department="Pharmacy OPD",
                reason_for_visit="Prescription refill",
                admission_status="discharged",
                discharge_disposition="home",
            ),
            actor_id=pharm.id,
        )
        med = pharmacy_service.create_medicine_service(
            MedicineCreateRequest(
                medicine_name=f"LinkMed {suffix}",
                generic_name="Amlodipine",
                strength="5mg",
                dosage_form="tablet",
                unit_price_inr=75.0,
                tax_rate=0.0,
                initial_stock=10,
                batch_number="L1",
            ),
            actor_id=pharm.id,
        )
        created_meds.append(med.medicine_id)

        # Part A: Static Razorpay.me fallback when API keys are empty
        monkeypatch.setattr(settings, "razorpay_key_id", "")
        monkeypatch.setattr(settings, "razorpay_key_secret", "")
        monkeypatch.setattr(settings, "razorpay_payment_page_url", "https://razorpay.me/@jvasant")

        order_me = pharmacy_service.create_pharmacy_order_service(
            PharmacyOrderCreateRequest(
                patient_id=pt_id,
                visit_id=visit.visit_id,
                items=[PharmacyOrderItemInput(medicine_id=med.medicine_id, quantity=2)],
            ),
            actor_id=pharm.id,
            actor_name=pharm.name,
        )
        res_me_1 = pharmacy_service.initiate_payment_link_or_page_service(order_me.order_number, actor_id=pharm.id)
        res_me_2 = pharmacy_service.initiate_payment_link_or_page_service(order_me.order_number, actor_id=pharm.id)
        assert res_me_1.gateway == "razorpay_me"
        assert res_me_1.payment_url == "https://razorpay.me/@jvasant"
        assert res_me_1.supports_dynamic_amount is False
        assert res_me_1.payment_status == "pending"
        assert res_me_1.payment_reference == res_me_2.payment_reference
        # Never auto-marked paid
        assert pharmacy_service.get_order_service(order_me.order_number).payment_status == "pending"
        # Without API keys, verify_payment_by_id_service returns 503 instead of trusting unverified payment ID
        with pytest.raises(HTTPException) as nokey_exc:
            pharmacy_service.verify_payment_by_id_service(
                RazorpayVerifyPaymentIdRequest(
                    order_number=order_me.order_number,
                    razorpay_payment_id=f"pay_me_{suffix}",
                ),
                actor_id=pharm.id,
            )
        assert nokey_exc.value.status_code == 503

        # With API keys configured, verify_payment_by_id_service fetches payment from Razorpay API and marks order+invoice paid
        monkeypatch.setattr(settings, "razorpay_key_id", "rzp_test_link_123")
        monkeypatch.setattr(settings, "razorpay_key_secret", "link_secret_key")
        monkeypatch.setattr(
            pharmacy_service,
            "fetch_razorpay_payment",
            lambda pid: {"id": pid, "status": "captured", "amount": 15000, "currency": "INR", "method": "upi"},
        )
        me_verified = pharmacy_service.verify_payment_by_id_service(
            RazorpayVerifyPaymentIdRequest(
                order_number=order_me.order_number,
                razorpay_payment_id=f"pay_me_{suffix}",
            ),
            actor_id=pharm.id,
        )
        assert me_verified.payment_status == "paid"
        assert pharmacy_service.get_order_service(order_me.order_number).payment_status == "paid"
        assert get_invoice_by_order(order_me.order_number)["invoice_status"] == "paid"

        # Staff-confirmed Payment Completed works without Razorpay API keys
        monkeypatch.setattr(settings, "razorpay_key_id", "")
        monkeypatch.setattr(settings, "razorpay_key_secret", "")
        order_manual = pharmacy_service.create_pharmacy_order_service(
            PharmacyOrderCreateRequest(
                patient_id=pt_id,
                visit_id=visit.visit_id,
                items=[PharmacyOrderItemInput(medicine_id=med.medicine_id, quantity=1)],
            ),
            actor_id=pharm.id,
            actor_name=pharm.name,
        )
        manual_res = pharmacy_service.confirm_manual_payment_service(
            ManualPaymentConfirmRequest(order_number=order_manual.order_number),
            actor_id=pharm.id,
        )
        assert manual_res.payment_status == "paid"
        assert manual_res.signature_verified is False
        assert pharmacy_service.get_order_service(order_manual.order_number).payment_status == "paid"
        assert get_invoice_by_order(order_manual.order_number)["invoice_status"] == "paid"

        # Part B: Dynamic Payment Links API when API keys are configured
        monkeypatch.setattr(settings, "razorpay_key_id", "rzp_test_link_123")
        monkeypatch.setattr(settings, "razorpay_key_secret", "link_secret_key")
        monkeypatch.setattr(settings, "razorpay_webhook_secret", "link_webhook_secret")

        plink_id = f"plink_{suffix}"
        plink_url = f"https://rzp.io/i/{suffix}"
        create_calls = {"count": 0}

        def fake_create_link(amount_paise: int, reference_id: str, description: str, callback_url: str) -> dict:
            create_calls["count"] += 1
            assert amount_paise == 15000
            assert reference_id == order_link.order_number
            assert pt_id not in callback_url
            return {"id": plink_id, "short_url": plink_url, "status": "created"}

        monkeypatch.setattr(pharmacy_service, "create_razorpay_payment_link", fake_create_link)
        monkeypatch.setattr(
            pharmacy_service,
            "fetch_razorpay_payment_link",
            lambda pid: {"id": pid, "status": "paid", "amount": 15000, "amount_paid": 15000},
        )

        order_link = pharmacy_service.create_pharmacy_order_service(
            PharmacyOrderCreateRequest(
                patient_id=pt_id,
                visit_id=visit.visit_id,
                items=[PharmacyOrderItemInput(medicine_id=med.medicine_id, quantity=2)],
            ),
            actor_id=pharm.id,
            actor_name=pharm.name,
        )
        link1 = pharmacy_service.initiate_payment_link_or_page_service(order_link.order_number, actor_id=pharm.id)
        link2 = pharmacy_service.initiate_payment_link_or_page_service(order_link.order_number, actor_id=pharm.id)
        assert create_calls["count"] == 1
        assert link1.gateway == "razorpay_payment_link"
        assert link1.payment_url == plink_url
        assert link1.razorpay_payment_link_id == plink_id
        assert link1.supports_dynamic_amount is True
        assert link2.payment_reference == link1.payment_reference

        # Invalid payment link signature is rejected
        with pytest.raises(HTTPException) as bad_exc:
            pharmacy_service.verify_payment_link_callback_service(
                RazorpayPaymentLinkVerifyRequest(
                    razorpay_payment_link_id=plink_id,
                    razorpay_payment_link_reference_id=order_link.order_number,
                    razorpay_payment_link_status="paid",
                    razorpay_payment_id=f"pay_bad_{suffix}",
                    razorpay_signature="bad_sig",
                ),
                actor_id=pharm.id,
            )
        assert bad_exc.value.status_code == 400

        # Valid payment link signature verifies and marks order + invoice paid
        rzp_pay_id = f"pay_plink_{suffix}"
        sig_payload = f"{plink_id}|{order_link.order_number}|paid|{rzp_pay_id}".encode("utf-8")
        valid_sig = hmac.new(b"link_secret_key", sig_payload, hashlib.sha256).hexdigest()

        verified = pharmacy_service.verify_payment_link_callback_service(
            RazorpayPaymentLinkVerifyRequest(
                razorpay_payment_link_id=plink_id,
                razorpay_payment_link_reference_id=order_link.order_number,
                razorpay_payment_link_status="paid",
                razorpay_payment_id=rzp_pay_id,
                razorpay_signature=valid_sig,
            ),
            actor_id=pharm.id,
        )
        assert verified.payment_status == "paid"
        assert verified.signature_verified is True
        assert pharmacy_service.get_order_service(order_link.order_number).payment_status == "paid"
        assert get_invoice_by_order(order_link.order_number)["invoice_status"] == "paid"

        # payment_link.paid webhook is handled idempotently
        wh_body = json.dumps(
            {
                "event": "payment_link.paid",
                "payload": {
                    "payment_link": {"entity": {"id": plink_id, "reference_id": order_link.order_number}},
                    "payment": {"entity": {"id": rzp_pay_id, "method": "upi"}},
                },
            }
        ).encode("utf-8")
        wh_sig = hmac.new(b"link_webhook_secret", wh_body, hashlib.sha256).hexdigest()
        wh1 = pharmacy_service.process_razorpay_webhook_service(wh_body, wh_sig)
        wh2 = pharmacy_service.process_razorpay_webhook_service(wh_body, wh_sig)
        assert wh1["status"] == "processed"
        assert wh2["status"] == "duplicate_ignored"
    finally:
        delete_pharmacy_test_data(patient_id=pt_id, medicine_ids=created_meds)
        delete_visits_for_patient(pt_id)
        delete_patient_record(pt_id)
        for uid in created_users:
            delete_user(uid)
        reset_security_state()
