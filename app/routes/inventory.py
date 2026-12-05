from datetime import date
from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.models import Batch, Dispensing, DispensingItem, Medicine, StockMovement, Supplier
from app.security import roles_required
from app.services.inventory_service import (
    InventoryError,
    adjust_stock,
    dispense_stock,
    expiry_status,
    local_today,
    receive_stock,
    set_quarantine,
)

inventory_bp = Blueprint("inventory", __name__)
VIEW_ROLES = ("admin", "pharmacist", "inventory", "cashier", "viewer")
STOCK_ROLES = ("admin", "pharmacist", "inventory")
DISPENSE_ROLES = ("admin", "pharmacist")


def _parse_optional_date(value: str) -> date | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise InventoryError("Enter a valid expiry date.") from exc


def _parse_optional_money(value: str, label: str) -> Decimal | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise InventoryError(f"{label} must be a valid amount.") from exc
    if not amount.is_finite() or amount < 0 or amount > Decimal("9999999999.99"):
        raise InventoryError(f"{label} must be a non-negative amount within the allowed range.")
    return amount.quantize(Decimal("0.01"))


def _parse_positive_int(value: str, label: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise InventoryError(f"{label} must be a whole number.") from exc
    if number <= 0:
        raise InventoryError(f"{label} must be greater than zero.")
    return number


@inventory_bp.get("/")
@roles_required(*VIEW_ROLES)
def index():
    status_filter = request.args.get("status", "all").strip().lower()
    search = request.args.get("q", "").strip()
    today = local_today()
    all_batches = (
        Batch.query.options(joinedload(Batch.medicine).selectinload(Medicine.batches), joinedload(Batch.supplier))
        .order_by(Batch.expiry_date.asc().nullslast(), Batch.id.desc())
        .all()
    )
    all_rows = []
    for batch in all_batches:
        status, days_left = expiry_status(batch, today)
        all_rows.append({"batch": batch, "status": status, "days_left": days_left})

    summary = {
        "expired": sum(1 for row in all_rows if row["status"] == "Expired"),
        "critical": sum(1 for row in all_rows if row["status"] == "Critical: 30 days or less"),
        "warning": sum(1 for row in all_rows if row["status"] == "Warning: 31–60 days"),
        "quarantined": sum(1 for row in all_rows if row["status"] == "Quarantined"),
    }
    rows = all_rows
    if search:
        term = search.casefold()
        rows = [row for row in rows if term in (row["batch"].medicine.generic_name or "").casefold()
                or term in (row["batch"].medicine.brand_name or "").casefold()
                or term in (row["batch"].batch_number or "").casefold()]

    wanted = {
        "expired": {"Expired"},
        "critical": {"Critical: 30 days or less"},
        "warning": {"Warning: 31–60 days"},
        "upcoming": {"Upcoming: 61–90 days"},
        "quarantined": {"Quarantined"},
        "out": {"Out of stock"},
    }
    if status_filter in wanted:
        rows = [row for row in rows if row["status"] in wanted[status_filter]]
    elif status_filter == "low":
        rows = [row for row in rows if row["batch"].medicine.available_stock <= row["batch"].medicine.minimum_stock]
    rows = rows[:500]
    return render_template("inventory/index.html", rows=rows, status_filter=status_filter,
                           search=search, summary=summary, today=today)


@inventory_bp.route("/receive", methods=["GET", "POST"])
@roles_required(*STOCK_ROLES)
def receive():
    medicines = Medicine.query.filter_by(is_active=True).order_by(Medicine.generic_name).all()
    suppliers = Supplier.query.filter_by(is_active=True).order_by(Supplier.name).all()
    if request.method == "POST":
        try:
            quantity = _parse_positive_int(request.form.get("quantity"), "Received quantity")
            supplier_raw = (request.form.get("supplier_id") or "").strip()
            supplier_id = int(supplier_raw) if supplier_raw else None
            if supplier_id is not None and not Supplier.query.filter_by(id=supplier_id, is_active=True).first():
                raise InventoryError("Select an active supplier.")
            batch = receive_stock(
                medicine_id=int(request.form.get("medicine_id", "0")),
                batch_number=request.form.get("batch_number", ""),
                quantity=quantity,
                expiry_date=_parse_optional_date(request.form.get("expiry_date")),
                supplier_id=supplier_id,
                purchase_price=_parse_optional_money(request.form.get("purchase_price"), "Purchase price"),
                selling_price=_parse_optional_money(request.form.get("selling_price"), "Selling price"),
                storage_location=(request.form.get("storage_location") or "").strip()[:120] or None,
                notes=(request.form.get("notes") or "").strip() or None,
                user_id=current_user.id,
            )
            flash(f"Received {quantity} unit(s) into batch {batch.batch_number}.", "success")
            return redirect(url_for("inventory.index"))
        except (InventoryError, ValueError) as exc:
            flash(str(exc), "danger")
        except IntegrityError:
            flash("The batch could not be saved because a conflicting record exists. Refresh and try again.", "danger")
    return render_template("inventory/receive.html", medicines=medicines, suppliers=suppliers, today=local_today())


@inventory_bp.route("/batches/<int:batch_id>/adjust", methods=["GET", "POST"])
@roles_required(*STOCK_ROLES)
def adjustment(batch_id):
    batch = Batch.query.options(joinedload(Batch.medicine)).get_or_404(batch_id)
    if request.method == "POST":
        try:
            counted = int(request.form.get("counted_quantity", "-1"))
            if counted < 0:
                raise InventoryError("Physical count cannot be negative.")
            if counted > 100_000_000:
                raise InventoryError("Physical count is above the allowed limit.")
            adjust_stock(batch_id=batch.id, counted_quantity=counted,
                         reason=request.form.get("reason", ""), user_id=current_user.id)
            flash("Stock count adjusted and recorded in the movement ledger.", "success")
            return redirect(url_for("inventory.index"))
        except (InventoryError, ValueError) as exc:
            flash(str(exc), "danger")
        except IntegrityError:
            flash("The adjustment could not be saved. Refresh and try again.", "danger")
    return render_template("inventory/adjust.html", batch=batch)


@inventory_bp.post("/batches/<int:batch_id>/quarantine")
@roles_required(*STOCK_ROLES)
def quarantine(batch_id):
    quarantine_value = request.form.get("quarantine") == "yes"
    reason = request.form.get("reason", "")
    try:
        set_quarantine(batch_id=batch_id, quarantine=quarantine_value, reason=reason, user_id=current_user.id)
        flash("Batch quarantine status updated. The on-hand quantity was not changed.", "success")
    except InventoryError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("inventory.index"))


@inventory_bp.route("/dispense", methods=["GET", "POST"])
@roles_required(*DISPENSE_ROLES)
def dispense():
    medicines = Medicine.query.filter_by(is_active=True).order_by(Medicine.generic_name).all()
    if request.method == "POST":
        try:
            qty = _parse_positive_int(request.form.get("quantity"), "Dispensing quantity")
            transaction = dispense_stock(
                medicine_id=int(request.form.get("medicine_id", "0")),
                quantity=qty,
                user_id=current_user.id,
                recipient_reference=request.form.get("recipient_reference"),
                notes=request.form.get("notes"),
            )
            flash(f"Dispensing recorded successfully. Reference: {transaction.reference_number}", "success")
            return redirect(url_for("inventory.movements"))
        except (InventoryError, ValueError) as exc:
            flash(str(exc), "danger")
        except IntegrityError:
            flash("The dispensing operation could not be completed. Refresh and try again.", "danger")
    recent_dispensings = (
        Dispensing.query.options(joinedload(Dispensing.items).joinedload(DispensingItem.batch))
        .order_by(Dispensing.created_at.desc(), Dispensing.id.desc())
        .limit(20).all()
    )
    return render_template("inventory/dispense.html", medicines=medicines, recent_dispensings=recent_dispensings)


@inventory_bp.get("/movements")
@roles_required(*VIEW_ROLES)
def movements():
    movements = (
        StockMovement.query.options(joinedload(StockMovement.batch).joinedload(Batch.medicine),
                                    joinedload(StockMovement.user))
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .limit(250)
        .all()
    )
    return render_template("inventory/movements.html", movements=movements)
