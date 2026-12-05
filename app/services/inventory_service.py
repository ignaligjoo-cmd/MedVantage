from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import or_

from app.extensions import db
from app.models import (
    AuditLog,
    Batch,
    Dispensing,
    DispensingItem,
    Medicine,
    StockMovement,
)


class InventoryError(ValueError):
    """A safe, user-correctable inventory operation error."""


def local_today() -> date:
    """Return the configured business date (Philippine time by default)."""
    import os
    try:
        from flask import current_app
        timezone_name = current_app.config.get("APP_TIMEZONE", os.environ.get("APP_TIMEZONE", "Asia/Manila"))
    except RuntimeError:
        timezone_name = os.environ.get("APP_TIMEZONE", "Asia/Manila")
    try:
        return datetime.now(ZoneInfo(timezone_name)).date()
    except Exception:
        return date.today()


def _audit(user_id: int | None, action: str, entity_type: str, entity_id: int | None, details: str) -> None:
    db.session.add(
        AuditLog(
            user_id=user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details[:4000],
        )
    )


def receive_stock(
    *,
    medicine_id: int,
    batch_number: str,
    quantity: int,
    expiry_date: date | None,
    user_id: int,
    supplier_id: int | None = None,
    purchase_price: Decimal | None = None,
    selling_price: Decimal | None = None,
    storage_location: str | None = None,
    notes: str | None = None,
) -> Batch:
    """Receive stock into a batch; the ledger and quantity update commit together."""
    if quantity <= 0:
        raise InventoryError("Received quantity must be greater than zero.")
    if quantity > 100_000_000:
        raise InventoryError("Received quantity is above the allowed limit.")
    batch_number = (batch_number or "").strip()
    if not batch_number:
        raise InventoryError("Batch or lot number is required.")
    if len(batch_number) > 100:
        raise InventoryError("Batch or lot number must be 100 characters or fewer.")
    today = local_today()
    if expiry_date and expiry_date < today:
        raise InventoryError("This batch is already expired. It cannot be received as available stock.")

    try:
        medicine = Medicine.query.filter_by(id=medicine_id, is_active=True).with_for_update().first()
        if medicine is None:
            raise InventoryError("Select an active medicine before receiving stock.")

        batch = (
            Batch.query.filter_by(medicine_id=medicine_id, batch_number=batch_number)
            .with_for_update()
            .first()
        )
        if batch:
            if batch.expiry_date != expiry_date:
                raise InventoryError(
                    "That batch number already exists with a different expiry date. "
                    "Check the lot information instead of merging different batches."
                )
            if batch.is_quarantined:
                raise InventoryError("This batch is quarantined. Release it before receiving more stock into it.")
            batch.quantity += quantity
            if supplier_id:
                batch.supplier_id = supplier_id
            if purchase_price is not None:
                batch.purchase_price = purchase_price
            if selling_price is not None:
                batch.selling_price = selling_price
            if storage_location:
                batch.storage_location = storage_location
        else:
            batch = Batch(
                medicine_id=medicine_id,
                batch_number=batch_number,
                expiry_date=expiry_date,
                quantity=quantity,
                supplier_id=supplier_id,
                purchase_price=purchase_price,
                selling_price=selling_price,
                storage_location=storage_location,
            )
            db.session.add(batch)
            db.session.flush()

        db.session.add(
            StockMovement(
                batch_id=batch.id,
                user_id=user_id,
                movement_type="RECEIVE",
                quantity_change=quantity,
                reference=f"RCV-{uuid4().hex[:10].upper()}",
                notes=(notes or "Stock received").strip()[:1000],
            )
        )
        _audit(user_id, "STOCK_RECEIVED", "Batch", batch.id, f"Received {quantity} units for {medicine.generic_name}; lot {batch_number}.")
        db.session.commit()
        return batch
    except Exception:
        db.session.rollback()
        raise


def adjust_stock(*, batch_id: int, counted_quantity: int, reason: str, user_id: int) -> Batch:
    """Adjust a batch to a verified physical count and record the difference."""
    if counted_quantity < 0:
        raise InventoryError("Physical count cannot be negative.")
    if counted_quantity > 100_000_000:
        raise InventoryError("Physical count is above the allowed limit.")
    reason = (reason or "").strip()
    if len(reason) < 4:
        raise InventoryError("Enter an adjustment reason of at least four characters.")
    reason = reason[:1000]

    try:
        batch = Batch.query.filter_by(id=batch_id).with_for_update().first()
        if batch is None:
            raise InventoryError("The selected batch could not be found.")
        delta = counted_quantity - batch.quantity
        if delta == 0:
            raise InventoryError("The physical count matches the recorded quantity; no adjustment is needed.")
        previous_quantity = batch.quantity
        batch.quantity = counted_quantity
        db.session.add(
            StockMovement(
                batch_id=batch.id,
                user_id=user_id,
                movement_type="ADJUSTMENT",
                quantity_change=delta,
                reference=f"ADJ-{uuid4().hex[:10].upper()}",
                notes=f"{reason} (recorded {previous_quantity}; counted {counted_quantity})",
            )
        )
        _audit(user_id, "STOCK_ADJUSTED", "Batch", batch.id, f"Adjusted lot {batch.batch_number} by {delta}: {reason}")
        db.session.commit()
        return batch
    except Exception:
        db.session.rollback()
        raise


def set_quarantine(*, batch_id: int, quarantine: bool, reason: str, user_id: int) -> Batch:
    """Mark or release a batch from quarantine without changing its on-hand count."""
    reason = (reason or "").strip()
    if quarantine and len(reason) < 4:
        raise InventoryError("A quarantine reason of at least four characters is required.")
    reason = reason[:500]
    try:
        batch = Batch.query.filter_by(id=batch_id).with_for_update().first()
        if batch is None:
            raise InventoryError("The selected batch could not be found.")
        batch.is_quarantined = quarantine
        batch.quarantine_reason = reason if quarantine else None
        label = "QUARANTINED" if quarantine else "RELEASED_FROM_QUARANTINE"
        _audit(user_id, label, "Batch", batch.id, reason or f"Released lot {batch.batch_number}")
        db.session.commit()
        return batch
    except Exception:
        db.session.rollback()
        raise


def dispense_stock(
    *,
    medicine_id: int,
    quantity: int,
    user_id: int,
    recipient_reference: str | None = None,
    notes: str | None = None,
) -> Dispensing:
    """Dispense across eligible batches using FEFO; all deductions are atomic."""
    if quantity <= 0:
        raise InventoryError("Dispensing quantity must be greater than zero.")
    if quantity > 100_000_000:
        raise InventoryError("Dispensing quantity is above the allowed limit.")

    today = local_today()
    try:
        medicine = Medicine.query.filter_by(id=medicine_id, is_active=True).with_for_update().first()
        if medicine is None:
            raise InventoryError("Select an active medicine to dispense.")

        batches = (
            Batch.query.filter(
                Batch.medicine_id == medicine_id,
                Batch.quantity > 0,
                Batch.is_quarantined.is_(False),
                or_(Batch.expiry_date.is_(None), Batch.expiry_date >= today),
            )
            .order_by(Batch.expiry_date.asc().nullslast(), Batch.created_at.asc(), Batch.id.asc())
            .with_for_update()
            .all()
        )
        available = sum(batch.quantity for batch in batches)
        if available < quantity:
            raise InventoryError(
                f"Not enough eligible stock. Available for dispensing: {available}; requested: {quantity}. "
                "Expired and quarantined batches are excluded."
            )

        reference = f"DSP-{datetime.now(timezone.utc):%Y%m%d}-{uuid4().hex[:8].upper()}"
        transaction = Dispensing(
            reference_number=reference,
            processed_by=user_id,
            recipient_reference=(recipient_reference or "").strip()[:120] or None,
            notes=(notes or "").strip()[:2000] or None,
        )
        db.session.add(transaction)
        db.session.flush()

        remaining = quantity
        for batch in batches:
            if remaining <= 0:
                break
            taken = min(batch.quantity, remaining)
            batch.quantity -= taken
            remaining -= taken
            db.session.add(
                DispensingItem(dispensing_id=transaction.id, batch_id=batch.id, quantity=taken)
            )
            db.session.add(
                StockMovement(
                    batch_id=batch.id,
                    user_id=user_id,
                    movement_type="DISPENSE",
                    quantity_change=-taken,
                    reference=reference,
                    notes=f"Dispensed {taken} unit(s) of {medicine.generic_name}.",
                )
            )

        _audit(user_id, "STOCK_DISPENSED", "Dispensing", transaction.id,
               f"Dispensed {quantity} unit(s) of {medicine.generic_name}; reference {reference}.")
        db.session.commit()
        return transaction
    except Exception:
        db.session.rollback()
        raise


def expiry_status(batch: Batch, today: date | None = None) -> tuple[str, int | None]:
    today = today or local_today()
    if batch.quantity <= 0:
        return "Out of stock", None
    if batch.expiry_date is not None and batch.expiry_date < today:
        return "Expired", (batch.expiry_date - today).days
    if batch.is_quarantined:
        return "Quarantined", None
    if batch.expiry_date is None:
        return "No expiry recorded", None
    days_left = (batch.expiry_date - today).days
    if days_left <= 30:
        return "Critical: 30 days or less", days_left
    if days_left <= 60:
        return "Warning: 31–60 days", days_left
    if days_left <= 90:
        return "Upcoming: 61–90 days", days_left
    return "Available", days_left
