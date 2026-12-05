from datetime import date, timedelta
from io import BytesIO
from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from app.extensions import db
from app.models import Medicine, Purchase, PurchaseItem, PurchaseReceipt, PurchaseReceiptItem, Supplier
from app.security import roles_required
from app.services.purchase_service import (
    PurchaseError,
    cancel_purchase,
    create_purchase,
    place_purchase_order,
    receive_purchase,
    update_draft_purchase,
)
from app.services.inventory_service import local_today
from app.services.reporting_service import REPORT_TYPES, build_report
from app.services.report_export_service import export_csv, export_pdf, export_xlsx

operations_bp = Blueprint("operations", __name__)
PURCHASE_ROLES = ("admin", "pharmacist", "inventory")
REPORT_ROLES = ("admin", "pharmacist", "inventory", "viewer")


def _parse_lines(form):
    medicine_ids = form.getlist("medicine_id")
    quantities = form.getlist("quantity")
    costs = form.getlist("unit_cost")
    lines = []
    for index in range(max(len(medicine_ids), len(quantities), len(costs))):
        medicine_id = medicine_ids[index] if index < len(medicine_ids) else ""
        quantity = quantities[index] if index < len(quantities) else ""
        cost = costs[index] if index < len(costs) else ""
        if not medicine_id and not quantity and not cost:
            continue
        try:
            parsed_cost = Decimal(cost).quantize(Decimal("0.01")) if cost.strip() else None
        except (InvalidOperation, AttributeError) as exc:
            raise PurchaseError("Enter a valid unit cost for each purchase line.") from exc
        lines.append({"medicine_id": medicine_id, "quantity": quantity, "unit_cost": parsed_cost})
    return lines


def _parse_optional_date(value):
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise PurchaseError("Enter a valid batch expiration date.") from exc


def _purchase_query(purchase_id):
    return Purchase.query.options(
        joinedload(Purchase.supplier),
        joinedload(Purchase.creator),
        selectinload(Purchase.items).joinedload(PurchaseItem.medicine),
        selectinload(Purchase.receipts).selectinload(PurchaseReceipt.items).joinedload(PurchaseReceiptItem.batch),
    ).filter_by(id=purchase_id).first_or_404()


@operations_bp.get("/purchases")
@roles_required(*PURCHASE_ROLES)
def purchases():
    orders = Purchase.query.options(joinedload(Purchase.supplier)).order_by(Purchase.created_at.desc()).limit(300).all()
    return render_template("purchases/index.html", purchases=orders)


@operations_bp.route("/purchases/new", methods=["GET", "POST"])
@roles_required(*PURCHASE_ROLES)
def purchase_new():
    medicines = Medicine.query.filter_by(is_active=True).order_by(Medicine.generic_name).all()
    suppliers = Supplier.query.filter_by(is_active=True).order_by(Supplier.name).all()
    if request.method == "POST":
        try:
            purchase = create_purchase(
                supplier_id=int(request.form.get("supplier_id", "0")),
                lines=_parse_lines(request.form), user_id=current_user.id,
                notes=request.form.get("notes"),
            )
            flash(f"Draft purchase order {purchase.reference_number} created.", "success")
            return redirect(url_for("operations.purchase_detail", purchase_id=purchase.id))
        except (PurchaseError, ValueError) as exc:
            flash(str(exc), "danger")
        except IntegrityError:
            db.session.rollback()
            flash("The purchase order could not be saved because of a conflicting record.", "danger")
    return render_template("purchases/form.html", purchase=None, medicines=medicines, suppliers=suppliers)


@operations_bp.get("/purchases/<int:purchase_id>")
@roles_required(*PURCHASE_ROLES)
def purchase_detail(purchase_id):
    purchase = _purchase_query(purchase_id)
    return render_template("purchases/detail.html", purchase=purchase)


@operations_bp.route("/purchases/<int:purchase_id>/edit", methods=["GET", "POST"])
@roles_required(*PURCHASE_ROLES)
def purchase_edit(purchase_id):
    purchase = _purchase_query(purchase_id)
    if purchase.status != "DRAFT":
        flash("Only draft purchase orders can be edited.", "warning")
        return redirect(url_for("operations.purchase_detail", purchase_id=purchase.id))
    medicines = Medicine.query.filter_by(is_active=True).order_by(Medicine.generic_name).all()
    suppliers = Supplier.query.filter_by(is_active=True).order_by(Supplier.name).all()
    if request.method == "POST":
        try:
            update_draft_purchase(
                purchase_id=purchase.id,
                supplier_id=int(request.form.get("supplier_id", "0")),
                lines=_parse_lines(request.form), user_id=current_user.id,
                notes=request.form.get("notes"),
            )
            flash("Draft purchase order updated.", "success")
            return redirect(url_for("operations.purchase_detail", purchase_id=purchase.id))
        except (PurchaseError, ValueError) as exc:
            flash(str(exc), "danger")
        except IntegrityError:
            db.session.rollback()
            flash("The purchase order could not be updated because of a conflicting record.", "danger")
    return render_template("purchases/form.html", purchase=purchase, medicines=medicines, suppliers=suppliers)


@operations_bp.post("/purchases/<int:purchase_id>/place")
@roles_required(*PURCHASE_ROLES)
def purchase_place(purchase_id):
    try:
        purchase = place_purchase_order(purchase_id=purchase_id, user_id=current_user.id)
        flash(f"Purchase order {purchase.reference_number} has been placed.", "success")
    except PurchaseError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("operations.purchase_detail", purchase_id=purchase_id))


@operations_bp.route("/purchases/<int:purchase_id>/receive", methods=["GET", "POST"])
@roles_required(*PURCHASE_ROLES)
def purchase_receive(purchase_id):
    purchase = _purchase_query(purchase_id)
    if purchase.status not in {"ORDERED", "PARTIALLY_RECEIVED"}:
        flash("This purchase order is not currently open for receiving.", "warning")
        return redirect(url_for("operations.purchase_detail", purchase_id=purchase.id))
    outstanding_items = [item for item in purchase.items if item.outstanding_quantity > 0]
    if request.method == "POST":
        try:
            receipt_lines = []
            for item in outstanding_items:
                suffix = str(item.id)
                quantity_value = (request.form.get(f"quantity_{suffix}") or "0").strip()
                quantity = int(quantity_value or 0)
                if quantity < 0:
                    raise PurchaseError("Received quantity cannot be negative.")
                if quantity == 0:
                    continue
                cost_value = (request.form.get(f"unit_cost_{suffix}") or "").strip()
                cost = Decimal(cost_value).quantize(Decimal("0.01")) if cost_value else None
                receipt_lines.append({
                    "purchase_item_id": item.id,
                    "quantity": quantity,
                    "batch_number": request.form.get(f"batch_number_{suffix}"),
                    "expiry_date": _parse_optional_date(request.form.get(f"expiry_date_{suffix}")),
                    "storage_location": request.form.get(f"storage_location_{suffix}"),
                    "unit_cost": cost,
                })
            receipt = receive_purchase(purchase_id=purchase.id, receipt_lines=receipt_lines,
                                       user_id=current_user.id, notes=request.form.get("notes"))
            flash(f"Stock received successfully. Receipt reference: {receipt.reference_number}.", "success")
            return redirect(url_for("operations.purchase_detail", purchase_id=purchase.id))
        except (PurchaseError, ValueError, InvalidOperation) as exc:
            flash(str(exc) or "Enter valid receipt details.", "danger")
        except IntegrityError:
            db.session.rollback()
            flash("The receipt could not be saved because a conflicting record exists. No stock was received.", "danger")
    return render_template("purchases/receive.html", purchase=purchase,
                           outstanding_items=outstanding_items, today=local_today())


@operations_bp.post("/purchases/<int:purchase_id>/cancel")
@roles_required(*PURCHASE_ROLES)
def purchase_cancel(purchase_id):
    try:
        cancel_purchase(purchase_id=purchase_id, user_id=current_user.id)
        flash("Purchase order cancelled. Any stock already received remains in inventory.", "success")
    except PurchaseError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("operations.purchase_detail", purchase_id=purchase_id))


def _report_filters():
    today = local_today()
    raw_start = (request.args.get("start_date") or "").strip()
    raw_end = (request.args.get("end_date") or "").strip()
    try:
        start_date = date.fromisoformat(raw_start) if raw_start else today - timedelta(days=29)
        end_date = date.fromisoformat(raw_end) if raw_end else today
    except ValueError as exc:
        raise ValueError("Enter valid start and end dates.") from exc
    report_type = (request.args.get("type") or "inventory").strip().lower()
    if report_type not in REPORT_TYPES:
        raise ValueError("Choose a valid report type.")
    if start_date > end_date:
        raise ValueError("The start date must be on or before the end date.")
    if (end_date - start_date).days > 1095:
        raise ValueError("Choose a reporting period of three years or less.")
    return report_type, start_date, end_date


@operations_bp.get("/reports")
@roles_required(*REPORT_ROLES)
def reports():
    try:
        report_type, start_date, end_date = _report_filters()
        report = build_report(report_type, start_date, end_date)
    except ValueError as exc:
        flash(str(exc), "danger")
        today = local_today()
        report_type, start_date, end_date = "inventory", today - timedelta(days=29), today
        report = build_report(report_type, start_date, end_date)
    return render_template("reports/index.html", report=report, report_types=REPORT_TYPES)


@operations_bp.get("/reports/export/<export_format>")
@roles_required(*REPORT_ROLES)
def report_export(export_format):
    try:
        report_type, start_date, end_date = _report_filters()
        report = build_report(report_type, start_date, end_date)
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("operations.reports"))

    safe_name = f"medvantage-{report_type}-{start_date.isoformat()}-to-{end_date.isoformat()}"
    if export_format == "csv":
        payload = export_csv(report)
        mimetype, extension = "text/csv; charset=utf-8", "csv"
    elif export_format == "xlsx":
        payload = export_xlsx(report)
        mimetype, extension = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
    elif export_format == "pdf":
        payload = export_pdf(report)
        mimetype, extension = "application/pdf", "pdf"
    else:
        flash("Choose CSV, Excel, or PDF as the export format.", "danger")
        return redirect(url_for("operations.reports"))

    return send_file(
        BytesIO(payload), mimetype=mimetype, as_attachment=True,
        download_name=f"{safe_name}.{extension}", max_age=0,
    )
