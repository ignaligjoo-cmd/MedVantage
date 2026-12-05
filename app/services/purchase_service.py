from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

from app.extensions import db
from app.models import (
    AuditLog,
    Batch,
    Medicine,
    Purchase,
    PurchaseItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    StockMovement,
    Supplier,
)
from app.services.inventory_service import local_today


class PurchaseError(ValueError):
    """A user-correctable purchasing workflow error."""


def _audit(user_id: int | None, action: str, entity_type: str, entity_id: int | None, details: str) -> None:
    db.session.add(AuditLog(user_id=user_id, action=action, entity_type=entity_type,
                            entity_id=entity_id, details=(details or "")[:4000]))


def _validate_lines(lines: list[dict]) -> list[dict]:
    if not lines:
        raise PurchaseError("Add at least one medicine to the purchase order.")
    clean = []
    seen_medicine_ids = set()
    for line in lines:
        try:
            medicine_id = int(line.get("medicine_id", 0))
            quantity = int(line.get("quantity", 0))
        except (TypeError, ValueError) as exc:
            raise PurchaseError("Each purchase line needs a valid medicine and whole-number quantity.") from exc
        if medicine_id <= 0:
            raise PurchaseError("Select a medicine for every purchase line.")
        if quantity <= 0 or quantity > 100_000_000:
            raise PurchaseError("Ordered quantities must be between 1 and 100,000,000.")
        if medicine_id in seen_medicine_ids:
            raise PurchaseError("A medicine can only appear once per purchase order. Combine its quantity into one line.")
        seen_medicine_ids.add(medicine_id)
        cost = line.get("unit_cost")
        if cost is not None:
            try:
                cost = Decimal(str(cost)).quantize(Decimal("0.01"))
            except Exception as exc:
                raise PurchaseError("Unit cost must be a valid monetary amount.") from exc
            if not cost.is_finite() or cost < 0 or cost > Decimal("9999999999.99"):
                raise PurchaseError("Unit cost must be a non-negative amount within the allowed range.")
        clean.append({"medicine_id": medicine_id, "quantity": quantity, "unit_cost": cost})
    return clean


def create_purchase(*, supplier_id: int, lines: list[dict], user_id: int, notes: str | None = None) -> Purchase:
    clean_lines = _validate_lines(lines)
    supplier = Supplier.query.filter_by(id=supplier_id, is_active=True).first()
    if supplier is None:
        raise PurchaseError("Choose an active supplier.")
    medicines = {m.id: m for m in Medicine.query.filter(
        Medicine.id.in_([line["medicine_id"] for line in clean_lines]), Medicine.is_active.is_(True)
    ).all()}
    if len(medicines) != len(clean_lines):
        raise PurchaseError("One or more selected medicines are inactive or no longer exist.")

    try:
        purchase = Purchase(
            supplier_id=supplier.id,
            reference_number=f"PO-{datetime.now(timezone.utc):%Y%m%d}-{uuid4().hex[:8].upper()}",
            status="DRAFT",
            notes=(notes or "").strip()[:3000] or None,
            created_by=user_id,
        )
        db.session.add(purchase)
        db.session.flush()
        for line in clean_lines:
            db.session.add(PurchaseItem(
                purchase_id=purchase.id,
                medicine_id=line["medicine_id"],
                quantity=line["quantity"],
                received_quantity=0,
                unit_cost=line["unit_cost"],
            ))
        _audit(user_id, "PURCHASE_DRAFT_CREATED", "Purchase", purchase.id,
               f"Created draft {purchase.reference_number} for supplier {supplier.name}.")
        db.session.commit()
        return purchase
    except Exception:
        db.session.rollback()
        raise


def update_draft_purchase(*, purchase_id: int, supplier_id: int, lines: list[dict], user_id: int,
                          notes: str | None = None) -> Purchase:
    clean_lines = _validate_lines(lines)
    try:
        purchase = Purchase.query.filter_by(id=purchase_id).with_for_update().first()
        if purchase is None:
            raise PurchaseError("Purchase order was not found.")
        if purchase.status != "DRAFT":
            raise PurchaseError("Only draft purchase orders can be edited.")
        supplier = Supplier.query.filter_by(id=supplier_id, is_active=True).first()
        if supplier is None:
            raise PurchaseError("Choose an active supplier.")
        medicines = {m.id: m for m in Medicine.query.filter(
            Medicine.id.in_([line["medicine_id"] for line in clean_lines]), Medicine.is_active.is_(True)
        ).all()}
        if len(medicines) != len(clean_lines):
            raise PurchaseError("One or more selected medicines are inactive or no longer exist.")
        purchase.supplier_id = supplier.id
        purchase.notes = (notes or "").strip()[:3000] or None
        purchase.items.clear()
        db.session.flush()
        for line in clean_lines:
            purchase.items.append(PurchaseItem(
                medicine_id=line["medicine_id"], quantity=line["quantity"],
                received_quantity=0, unit_cost=line["unit_cost"],
            ))
        _audit(user_id, "PURCHASE_DRAFT_UPDATED", "Purchase", purchase.id,
               f"Updated draft {purchase.reference_number}.")
        db.session.commit()
        return purchase
    except Exception:
        db.session.rollback()
        raise


def place_purchase_order(*, purchase_id: int, user_id: int) -> Purchase:
    try:
        purchase = Purchase.query.filter_by(id=purchase_id).with_for_update().first()
        if purchase is None:
            raise PurchaseError("Purchase order was not found.")
        if purchase.status != "DRAFT":
            raise PurchaseError("Only draft purchase orders can be placed.")
        if not purchase.items:
            raise PurchaseError("Add at least one item before placing the order.")
        if not purchase.supplier or not purchase.supplier.is_active:
            raise PurchaseError("The selected supplier is inactive. Edit the draft and choose an active supplier.")
        purchase.status = "ORDERED"
        purchase.ordered_at = datetime.now(timezone.utc)
        _audit(user_id, "PURCHASE_ORDERED", "Purchase", purchase.id,
               f"Placed purchase order {purchase.reference_number}.")
        db.session.commit()
        return purchase
    except Exception:
        db.session.rollback()
        raise


def receive_purchase(*, purchase_id: int, receipt_lines: list[dict], user_id: int,
                     notes: str | None = None) -> PurchaseReceipt:
    """Receive all supplied lines in one transaction and update inventory + purchase balances atomically."""
    if not receipt_lines:
        raise PurchaseError("Enter a received quantity for at least one order line.")
    today = local_today()
    try:
        purchase = Purchase.query.filter_by(id=purchase_id).with_for_update().first()
        if purchase is None:
            raise PurchaseError("Purchase order was not found.")
        if purchase.status not in {"ORDERED", "PARTIALLY_RECEIVED"}:
            raise PurchaseError("Only ordered or partially received purchases can receive stock.")

        items_by_id = {item.id: item for item in PurchaseItem.query.filter_by(purchase_id=purchase.id)
                       .with_for_update().all()}
        prepared = []
        seen_ids = set()
        for line in receipt_lines:
            try:
                item_id = int(line.get("purchase_item_id", 0))
                quantity = int(line.get("quantity", 0))
            except (TypeError, ValueError) as exc:
                raise PurchaseError("Received quantities must be whole numbers.") from exc
            if quantity == 0:
                continue
            if quantity < 0 or quantity > 100_000_000:
                raise PurchaseError("Received quantities must be between 0 and 100,000,000.")
            if item_id in seen_ids:
                raise PurchaseError("A purchase order line was submitted more than once.")
            seen_ids.add(item_id)
            item = items_by_id.get(item_id)
            if item is None:
                raise PurchaseError("A submitted purchase line does not belong to this purchase order.")
            if quantity > item.outstanding_quantity:
                raise PurchaseError(
                    f"Received quantity for {item.medicine.generic_name} exceeds the outstanding quantity of {item.outstanding_quantity}."
                )
            batch_number = (line.get("batch_number") or "").strip()
            if not batch_number or len(batch_number) > 100:
                raise PurchaseError(f"Enter a valid batch/lot number for {item.medicine.generic_name}.")
            expiry = line.get("expiry_date")
            if isinstance(expiry, str):
                expiry = date.fromisoformat(expiry) if expiry.strip() else None
            if expiry and expiry < today:
                raise PurchaseError(f"The supplied batch for {item.medicine.generic_name} is already expired.")
            medicine = Medicine.query.filter_by(id=item.medicine_id, is_active=True).with_for_update().first()
            if medicine is None:
                raise PurchaseError(f"{item.medicine.generic_name} is inactive and cannot receive stock.")
            cost = line.get("unit_cost")
            if cost in (None, ""):
                cost = item.unit_cost
            elif not isinstance(cost, Decimal):
                try:
                    cost = Decimal(str(cost)).quantize(Decimal("0.01"))
                except Exception as exc:
                    raise PurchaseError("Receipt unit cost must be a valid monetary amount.") from exc
            if cost is not None and (not cost.is_finite() or cost < 0 or cost > Decimal("9999999999.99")):
                raise PurchaseError("Receipt unit cost must be a non-negative amount within the allowed range.")
            prepared.append({"item": item, "medicine": medicine, "quantity": quantity,
                             "batch_number": batch_number, "expiry_date": expiry,
                             "storage_location": (line.get("storage_location") or "").strip()[:120] or None,
                             "unit_cost": cost})

        if not prepared:
            raise PurchaseError("Enter a received quantity for at least one order line.")

        receipt_ref = f"RCV-{datetime.now(timezone.utc):%Y%m%d}-{uuid4().hex[:8].upper()}"
        receipt = PurchaseReceipt(purchase_id=purchase.id, reference_number=receipt_ref,
                                  received_by=user_id, notes=(notes or "").strip()[:2000] or None)
        db.session.add(receipt)
        db.session.flush()

        for row in prepared:
            item = row["item"]
            medicine = row["medicine"]
            batch = (Batch.query.filter_by(medicine_id=medicine.id, batch_number=row["batch_number"])
                     .with_for_update().first())
            if batch:
                if batch.expiry_date != row["expiry_date"]:
                    raise PurchaseError(
                        f"Lot {row['batch_number']} already exists for {medicine.generic_name} with a different expiry date."
                    )
                if batch.is_quarantined:
                    raise PurchaseError(f"Lot {row['batch_number']} is quarantined and cannot receive stock.")
                batch.quantity += row["quantity"]
                batch.supplier_id = purchase.supplier_id
                if row["unit_cost"] is not None:
                    batch.purchase_price = row["unit_cost"]
                if row["storage_location"]:
                    batch.storage_location = row["storage_location"]
            else:
                batch = Batch(
                    medicine_id=medicine.id, batch_number=row["batch_number"],
                    expiry_date=row["expiry_date"], quantity=row["quantity"],
                    supplier_id=purchase.supplier_id, purchase_price=row["unit_cost"],
                    storage_location=row["storage_location"],
                )
                db.session.add(batch)
                db.session.flush()

            item.received_quantity += row["quantity"]
            if not item.batch_number:
                item.batch_number = row["batch_number"]
            db.session.add(PurchaseReceiptItem(
                receipt_id=receipt.id, purchase_item_id=item.id, batch_id=batch.id,
                quantity=row["quantity"], unit_cost=row["unit_cost"],
            ))
            db.session.add(StockMovement(
                batch_id=batch.id, user_id=user_id, movement_type="PURCHASE_RECEIPT",
                quantity_change=row["quantity"], reference=receipt_ref,
                notes=f"Received against purchase order {purchase.reference_number}.",
            ))

        purchase.status = "RECEIVED" if all(item.outstanding_quantity == 0 for item in items_by_id.values()) else "PARTIALLY_RECEIVED"
        _audit(user_id, "PURCHASE_STOCK_RECEIVED", "PurchaseReceipt", receipt.id,
               f"Received stock against {purchase.reference_number}; receipt {receipt_ref}.")
        db.session.commit()
        return receipt
    except Exception:
        db.session.rollback()
        raise


def cancel_purchase(*, purchase_id: int, user_id: int) -> Purchase:
    try:
        purchase = Purchase.query.filter_by(id=purchase_id).with_for_update().first()
        if purchase is None:
            raise PurchaseError("Purchase order was not found.")
        if purchase.status not in {"DRAFT", "ORDERED", "PARTIALLY_RECEIVED"}:
            raise PurchaseError("This purchase order cannot be cancelled.")
        purchase.status = "CANCELLED"
        _audit(user_id, "PURCHASE_CANCELLED", "Purchase", purchase.id,
               f"Cancelled {purchase.reference_number}; received inventory was retained.")
        db.session.commit()
        return purchase
    except Exception:
        db.session.rollback()
        raise
