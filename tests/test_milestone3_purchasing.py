from datetime import timedelta
from decimal import Decimal

import pytest

from app import create_app
from app.extensions import db
from app.models import (
    Batch, Medicine, Purchase, PurchaseReceipt, PurchaseReceiptItem,
    StockMovement, Supplier, User,
)
from app.services.inventory_service import local_today
from app.services.purchase_service import (
    PurchaseError, cancel_purchase, create_purchase, place_purchase_order, receive_purchase,
)


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False
    SESSION_COOKIE_SECURE = False
    ENVIRONMENT = "test"
    APP_TIMEZONE = "Asia/Manila"


@pytest.fixture()
def app():
    application = create_app(TestConfig)
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def add_user(role="admin", email="purchasing@example.test"):
    user = User(full_name="Purchasing Operator", email=email, role=role)
    user.set_password("purchasing-test-password")
    db.session.add(user)
    db.session.commit()
    return user


def sign_in(client, email="purchasing@example.test"):
    return client.post("/login", data={
        "email": email, "password": "purchasing-test-password"
    }, follow_redirects=True)


def add_supplier(name="Northstar Medical Supply"):
    supplier = Supplier(name=name, contact_person="Sample Contact", email="orders@example.test", is_active=True)
    db.session.add(supplier)
    db.session.commit()
    return supplier


def add_medicine(name="Paracetamol"):
    medicine = Medicine(generic_name=name, strength="500 mg", dosage_form="Tablet", minimum_stock=10)
    db.session.add(medicine)
    db.session.commit()
    return medicine


def create_order(user, supplier, medicine, qty=10, cost=Decimal("4.25")):
    return create_purchase(
        supplier_id=supplier.id,
        lines=[{"medicine_id": medicine.id, "quantity": qty, "unit_cost": cost}],
        user_id=user.id,
        notes="Test order",
    )


def test_supplier_create_edit_and_deactivate_routes(app, client):
    add_user()
    sign_in(client)
    response = client.post("/suppliers/new", data={
        "name": "Harbor Pharma", "contact_person": "A. Santos",
        "email": "sales@harbor.example", "phone": "09170000000", "address": "Cantilan",
    }, follow_redirects=True)
    assert response.status_code == 200
    supplier = Supplier.query.filter_by(name="Harbor Pharma").one()
    response = client.post(f"/suppliers/{supplier.id}/edit", data={
        "name": "Harbor Pharma Trading", "contact_person": "A. Santos",
        "email": "sales@harbor.example", "phone": "09170000001", "address": "Surigao del Sur",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert Supplier.query.get(supplier.id).name == "Harbor Pharma Trading"
    response = client.post(f"/suppliers/{supplier.id}/toggle-active", follow_redirects=True)
    assert response.status_code == 200
    assert Supplier.query.get(supplier.id).is_active is False


def test_supplier_duplicate_name_check_is_case_insensitive(client, app):
    add_user()
    add_supplier("Northstar Medical Supply")
    sign_in(client)
    response = client.post("/suppliers/new", data={"name": "NORTHSTAR MEDICAL SUPPLY"}, follow_redirects=True)
    assert b"already exists" in response.data
    assert Supplier.query.count() == 1


def test_draft_purchase_can_be_placed_and_partially_received(app):
    user = add_user()
    supplier = add_supplier()
    medicine = add_medicine()
    purchase = create_order(user, supplier, medicine, qty=10)
    assert purchase.status == "DRAFT"
    assert purchase.reference_number.startswith("PO-")

    place_purchase_order(purchase_id=purchase.id, user_id=user.id)
    assert Purchase.query.get(purchase.id).status == "ORDERED"

    first_receipt = receive_purchase(
        purchase_id=purchase.id,
        receipt_lines=[{
            "purchase_item_id": purchase.items[0].id,
            "quantity": 4,
            "batch_number": "PARA-A-01",
            "expiry_date": local_today() + timedelta(days=180),
            "unit_cost": Decimal("4.10"),
        }],
        user_id=user.id,
        notes="First partial delivery",
    )
    db.session.refresh(purchase)
    assert first_receipt.reference_number.startswith("RCV-")
    assert purchase.status == "PARTIALLY_RECEIVED"
    assert purchase.total_received_units == 4
    assert purchase.outstanding_units == 6
    assert Batch.query.filter_by(batch_number="PARA-A-01").one().quantity == 4
    movement = StockMovement.query.filter_by(reference=first_receipt.reference_number).one()
    assert movement.movement_type == "PURCHASE_RECEIPT"
    assert movement.quantity_change == 4

    second_receipt = receive_purchase(
        purchase_id=purchase.id,
        receipt_lines=[{
            "purchase_item_id": purchase.items[0].id,
            "quantity": 6,
            "batch_number": "PARA-A-02",
            "expiry_date": local_today() + timedelta(days=240),
        }],
        user_id=user.id,
    )
    db.session.refresh(purchase)
    assert purchase.status == "RECEIVED"
    assert purchase.outstanding_units == 0
    assert PurchaseReceipt.query.count() == 2
    assert PurchaseReceiptItem.query.count() == 2
    assert Batch.query.filter_by(batch_number="PARA-A-02").one().quantity == 6
    assert second_receipt.purchase_id == purchase.id


def test_over_receiving_rejects_entire_receipt_without_stock_changes(app):
    user = add_user()
    supplier = add_supplier()
    medicine = add_medicine()
    purchase = create_order(user, supplier, medicine, qty=5)
    place_purchase_order(purchase_id=purchase.id, user_id=user.id)
    with pytest.raises(PurchaseError, match="exceeds the outstanding"):
        receive_purchase(purchase_id=purchase.id, receipt_lines=[{
            "purchase_item_id": purchase.items[0].id,
            "quantity": 6,
            "batch_number": "OVER-RECEIVE",
        }], user_id=user.id)
    db.session.refresh(purchase)
    assert purchase.total_received_units == 0
    assert Batch.query.count() == 0
    assert PurchaseReceipt.query.count() == 0
    assert StockMovement.query.count() == 0


def test_expired_delivery_and_lot_expiry_conflict_are_rejected(app):
    user = add_user()
    supplier = add_supplier()
    medicine = add_medicine()
    purchase = create_order(user, supplier, medicine, qty=5)
    place_purchase_order(purchase_id=purchase.id, user_id=user.id)
    with pytest.raises(PurchaseError, match="already expired"):
        receive_purchase(purchase_id=purchase.id, receipt_lines=[{
            "purchase_item_id": purchase.items[0].id,
            "quantity": 1,
            "batch_number": "EXPIRED-LOT",
            "expiry_date": local_today() - timedelta(days=1),
        }], user_id=user.id)
    existing = Batch(medicine_id=medicine.id, batch_number="SAME-LOT",
                     expiry_date=local_today() + timedelta(days=90), quantity=3,
                     supplier_id=supplier.id)
    db.session.add(existing)
    db.session.commit()
    with pytest.raises(PurchaseError, match="different expiry date"):
        receive_purchase(purchase_id=purchase.id, receipt_lines=[{
            "purchase_item_id": purchase.items[0].id,
            "quantity": 1,
            "batch_number": "SAME-LOT",
            "expiry_date": local_today() + timedelta(days=120),
        }], user_id=user.id)
    assert Batch.query.filter_by(batch_number="SAME-LOT").one().quantity == 3
    assert PurchaseReceipt.query.count() == 0


def test_cancelled_partial_order_preserves_inventory_and_blocks_more_receipts(app):
    user = add_user()
    supplier = add_supplier()
    medicine = add_medicine()
    purchase = create_order(user, supplier, medicine, qty=5)
    place_purchase_order(purchase_id=purchase.id, user_id=user.id)
    receive_purchase(purchase_id=purchase.id, receipt_lines=[{
        "purchase_item_id": purchase.items[0].id,
        "quantity": 2,
        "batch_number": "PARTIAL-LOT",
    }], user_id=user.id)
    cancel_purchase(purchase_id=purchase.id, user_id=user.id)
    db.session.refresh(purchase)
    assert purchase.status == "CANCELLED"
    assert Batch.query.filter_by(batch_number="PARTIAL-LOT").one().quantity == 2
    with pytest.raises(PurchaseError, match="Only ordered or partially received"):
        receive_purchase(purchase_id=purchase.id, receipt_lines=[{
            "purchase_item_id": purchase.items[0].id,
            "quantity": 1,
            "batch_number": "PARTIAL-LOT",
        }], user_id=user.id)


def test_purchase_order_routes_render_create_and_place(client, app):
    add_user()
    supplier = add_supplier()
    medicine = add_medicine()
    sign_in(client)
    assert client.get("/purchases").status_code == 200
    response = client.post("/purchases/new", data={
        "supplier_id": str(supplier.id),
        "medicine_id": [str(medicine.id)],
        "quantity": ["7"],
        "unit_cost": ["3.50"],
        "notes": "Route test order",
    }, follow_redirects=True)
    assert response.status_code == 200
    purchase = Purchase.query.one()
    assert purchase.status == "DRAFT"
    response = client.post(f"/purchases/{purchase.id}/place", follow_redirects=True)
    assert response.status_code == 200
    assert Purchase.query.get(purchase.id).status == "ORDERED"
    assert client.get(f"/purchases/{purchase.id}/receive").status_code == 200


def test_viewer_cannot_manage_suppliers_or_purchases(client, app):
    add_user(role="viewer")
    sign_in(client)
    assert client.get("/suppliers/new").status_code == 403
    assert client.get("/purchases").status_code == 403
    assert client.get("/suppliers/").status_code == 200


def test_receipt_is_atomic_across_multiple_purchase_lines(app):
    user = add_user()
    supplier = add_supplier()
    first_medicine = add_medicine("Paracetamol")
    second_medicine = add_medicine("Cetirizine")
    purchase = create_purchase(
        supplier_id=supplier.id,
        lines=[
            {"medicine_id": first_medicine.id, "quantity": 4, "unit_cost": Decimal("2.00")},
            {"medicine_id": second_medicine.id, "quantity": 3, "unit_cost": Decimal("3.00")},
        ],
        user_id=user.id,
    )
    place_purchase_order(purchase_id=purchase.id, user_id=user.id)
    conflicting = Batch(
        medicine_id=second_medicine.id,
        batch_number="CONFLICT-LOT",
        expiry_date=local_today() + timedelta(days=60),
        quantity=8,
    )
    db.session.add(conflicting)
    db.session.commit()

    lines = sorted(purchase.items, key=lambda item: item.medicine_id)
    with pytest.raises(PurchaseError, match="different expiry date"):
        receive_purchase(
            purchase_id=purchase.id,
            receipt_lines=[
                {
                    "purchase_item_id": lines[0].id,
                    "quantity": 2,
                    "batch_number": "NEW-FIRST-LOT",
                    "expiry_date": local_today() + timedelta(days=120),
                },
                {
                    "purchase_item_id": lines[1].id,
                    "quantity": 1,
                    "batch_number": "CONFLICT-LOT",
                    "expiry_date": local_today() + timedelta(days=90),
                },
            ],
            user_id=user.id,
        )

    db.session.refresh(purchase)
    assert purchase.total_received_units == 0
    assert Batch.query.filter_by(batch_number="NEW-FIRST-LOT").count() == 0
    assert Batch.query.filter_by(batch_number="CONFLICT-LOT").one().quantity == 8
    assert PurchaseReceipt.query.count() == 0
    assert StockMovement.query.count() == 0


def test_purchase_receipt_form_posts_partial_delivery(client, app):
    add_user()
    supplier = add_supplier()
    medicine = add_medicine("Vitamin C")
    user = User.query.filter_by(email="purchasing@example.test").one()
    purchase = create_order(user, supplier, medicine, qty=9)
    place_purchase_order(purchase_id=purchase.id, user_id=user.id)
    item = purchase.items[0]
    sign_in(client)
    response = client.post(f"/purchases/{purchase.id}/receive", data={
        f"quantity_{item.id}": "3",
        f"batch_number_{item.id}": "VITC-2026-01",
        f"expiry_date_{item.id}": (local_today() + timedelta(days=365)).isoformat(),
        f"unit_cost_{item.id}": "5.25",
        f"storage_location_{item.id}": "Cabinet B",
        "notes": "Three boxes arrived",
    }, follow_redirects=True)
    assert response.status_code == 200
    db.session.refresh(purchase)
    assert purchase.status == "PARTIALLY_RECEIVED"
    assert Batch.query.filter_by(batch_number="VITC-2026-01").one().quantity == 3
