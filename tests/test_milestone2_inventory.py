from datetime import date, timedelta

import pytest

from app.extensions import db
from app.models import Batch, Medicine, StockMovement, User, Dispensing
from app.services.inventory_service import (
    InventoryError,
    adjust_stock,
    dispense_stock,
    local_today,
    receive_stock,
    set_quarantine,
)


def add_user(role="admin", email="stock@example.test"):
    user = User(full_name="Stock Operator", email=email, role=role)
    user.set_password("stock-operator-password")
    db.session.add(user)
    db.session.commit()
    return user


def sign_in(client, email="stock@example.test"):
    return client.post("/login", data={"email": email, "password": "stock-operator-password"}, follow_redirects=True)


def add_medicine(name="Paracetamol"):
    medicine = Medicine(generic_name=name, strength="500 mg", dosage_form="Tablet", minimum_stock=5)
    db.session.add(medicine)
    db.session.commit()
    return medicine


def add_batch(medicine, lot, qty, days_to_expiry=60, quarantined=False):
    expiry = None if days_to_expiry is None else local_today() + timedelta(days=days_to_expiry)
    batch = Batch(medicine_id=medicine.id, batch_number=lot, expiry_date=expiry,
                  quantity=qty, is_quarantined=quarantined)
    db.session.add(batch)
    db.session.commit()
    return batch


def test_receive_stock_creates_batch_and_positive_ledger_entry(app):
    user = add_user()
    medicine = add_medicine()
    batch = receive_stock(medicine_id=medicine.id, batch_number="LOT-001", quantity=30,
                          expiry_date=local_today() + timedelta(days=180), user_id=user.id,
                          notes="Delivery invoice 55")
    assert batch.quantity == 30
    movement = StockMovement.query.filter_by(batch_id=batch.id).one()
    assert movement.movement_type == "RECEIVE"
    assert movement.quantity_change == 30
    assert movement.user_id == user.id


def test_receiving_same_lot_adds_quantity_without_duplicate_batch(app):
    user = add_user()
    medicine = add_medicine()
    expiry = local_today() + timedelta(days=180)
    first = receive_stock(medicine_id=medicine.id, batch_number="LOT-002", quantity=10,
                          expiry_date=expiry, user_id=user.id)
    second = receive_stock(medicine_id=medicine.id, batch_number="LOT-002", quantity=7,
                           expiry_date=expiry, user_id=user.id)
    assert first.id == second.id
    assert Batch.query.filter_by(medicine_id=medicine.id, batch_number="LOT-002").count() == 1
    assert second.quantity == 17
    assert StockMovement.query.filter_by(batch_id=second.id, movement_type="RECEIVE").count() == 2


def test_receiving_rejects_expired_or_invalid_quantity(app):
    user = add_user()
    medicine = add_medicine()
    with pytest.raises(InventoryError, match="greater than zero"):
        receive_stock(medicine_id=medicine.id, batch_number="LOT-003", quantity=0,
                      expiry_date=None, user_id=user.id)
    with pytest.raises(InventoryError, match="already expired"):
        receive_stock(medicine_id=medicine.id, batch_number="LOT-003", quantity=5,
                      expiry_date=local_today() - timedelta(days=1), user_id=user.id)
    assert Batch.query.count() == 0


def test_receiving_rejects_same_lot_with_different_expiry(app):
    user = add_user()
    medicine = add_medicine()
    receive_stock(medicine_id=medicine.id, batch_number="LOT-004", quantity=5,
                  expiry_date=local_today() + timedelta(days=100), user_id=user.id)
    with pytest.raises(InventoryError, match="different expiry date"):
        receive_stock(medicine_id=medicine.id, batch_number="LOT-004", quantity=2,
                      expiry_date=local_today() + timedelta(days=120), user_id=user.id)
    assert Batch.query.filter_by(medicine_id=medicine.id).one().quantity == 5


def test_adjustment_records_signed_difference(app):
    user = add_user()
    medicine = add_medicine()
    batch = add_batch(medicine, "LOT-005", 20)
    adjust_stock(batch_id=batch.id, counted_quantity=16, reason="Physical count discrepancy", user_id=user.id)
    assert Batch.query.get(batch.id).quantity == 16
    movement = StockMovement.query.filter_by(batch_id=batch.id, movement_type="ADJUSTMENT").one()
    assert movement.quantity_change == -4
    assert "Physical count discrepancy" in movement.notes


def test_adjustment_rejects_negative_or_unchanged_count(app):
    user = add_user()
    medicine = add_medicine()
    batch = add_batch(medicine, "LOT-006", 20)
    with pytest.raises(InventoryError, match="cannot be negative"):
        adjust_stock(batch_id=batch.id, counted_quantity=-1, reason="Count correction", user_id=user.id)
    with pytest.raises(InventoryError, match="matches the recorded quantity"):
        adjust_stock(batch_id=batch.id, counted_quantity=20, reason="Count correction", user_id=user.id)
    assert Batch.query.get(batch.id).quantity == 20


def test_dispensing_uses_fefo_and_writes_items_and_movements(app):
    user = add_user()
    medicine = add_medicine()
    early = add_batch(medicine, "EARLY", 3, days_to_expiry=10)
    later = add_batch(medicine, "LATER", 5, days_to_expiry=20)
    no_expiry = add_batch(medicine, "NO-EXPIRY", 9, days_to_expiry=None)

    dispensing = dispense_stock(medicine_id=medicine.id, quantity=6, user_id=user.id,
                                 recipient_reference="RX-100")

    assert dispensing.reference_number.startswith("DSP-")
    assert Batch.query.get(early.id).quantity == 0
    assert Batch.query.get(later.id).quantity == 2
    assert Batch.query.get(no_expiry.id).quantity == 9
    allocations = {item.batch_id: item.quantity for item in dispensing.items}
    assert allocations == {early.id: 3, later.id: 3}
    assert StockMovement.query.filter_by(reference=dispensing.reference_number, movement_type="DISPENSE").count() == 2


def test_dispensing_excludes_expired_and_quarantined_batches_atomically(app):
    user = add_user()
    medicine = add_medicine()
    expired = add_batch(medicine, "EXPIRED", 10, days_to_expiry=-1)
    quarantined = add_batch(medicine, "HOLD", 10, days_to_expiry=40, quarantined=True)
    with pytest.raises(InventoryError, match="Not enough eligible stock"):
        dispense_stock(medicine_id=medicine.id, quantity=1, user_id=user.id)
    assert Batch.query.get(expired.id).quantity == 10
    assert Batch.query.get(quarantined.id).quantity == 10
    assert Dispensing.query.count() == 0
    assert StockMovement.query.filter_by(movement_type="DISPENSE").count() == 0


def test_quarantine_excludes_batch_from_available_stock(app):
    user = add_user()
    medicine = add_medicine()
    batch = add_batch(medicine, "LOT-007", 12)
    assert Medicine.query.get(medicine.id).available_stock == 12
    set_quarantine(batch_id=batch.id, quarantine=True, reason="Damaged outer packaging", user_id=user.id)
    assert Medicine.query.get(medicine.id).available_stock == 0
    set_quarantine(batch_id=batch.id, quarantine=False, reason="", user_id=user.id)
    assert Medicine.query.get(medicine.id).available_stock == 12


def test_inventory_staff_can_receive_but_viewer_cannot(app, client):
    user = add_user(role="viewer")
    medicine = add_medicine()
    sign_in(client)
    assert client.get("/inventory/receive").status_code == 403
    client.post("/logout")
    staff = add_user(role="inventory", email="inventory@example.test")
    sign_in(client, email="inventory@example.test")
    response = client.post("/inventory/receive", data={
        "medicine_id": medicine.id,
        "batch_number": "WEB-LOT-001",
        "quantity": "8",
        "expiry_date": (local_today() + timedelta(days=200)).isoformat(),
    }, follow_redirects=True)
    assert response.status_code == 200
    assert Batch.query.filter_by(batch_number="WEB-LOT-001").one().quantity == 8


def test_inventory_pages_render_and_movement_history_is_visible(app, client):
    user = add_user()
    medicine = add_medicine()
    receive_stock(medicine_id=medicine.id, batch_number="LOT-008", quantity=4,
                  expiry_date=local_today() + timedelta(days=150), user_id=user.id)
    sign_in(client)
    assert client.get("/inventory/").status_code == 200
    response = client.get("/inventory/movements")
    assert response.status_code == 200
    assert b"LOT-008" in response.data
    assert b"RECEIVE" in response.data


def test_pharmacist_can_submit_dispensing_route_and_inventory_staff_cannot(app, client):
    inventory_user = add_user(role="inventory", email="inventory-role@example.test")
    medicine = add_medicine("Ibuprofen")
    add_batch(medicine, "IBU-LOT", 15, days_to_expiry=45)
    sign_in(client, email="inventory-role@example.test")
    assert client.get("/inventory/dispense").status_code == 403
    client.post("/logout")

    pharmacist = add_user(role="pharmacist", email="pharmacist@example.test")
    sign_in(client, email="pharmacist@example.test")
    response = client.post("/inventory/dispense", data={
        "medicine_id": str(medicine.id),
        "quantity": "4",
        "recipient_reference": "COUNTER-001",
        "notes": "Test dispensing",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert Batch.query.filter_by(batch_number="IBU-LOT").one().quantity == 11
    assert Dispensing.query.count() == 1
