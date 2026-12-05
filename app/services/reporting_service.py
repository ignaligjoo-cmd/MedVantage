from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import case, func
from sqlalchemy.orm import joinedload, selectinload

from app.extensions import db
from app.models import (
    Batch,
    Dispensing,
    DispensingItem,
    Medicine,
    Purchase,
    PurchaseItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    StockMovement,
)
from app.services.inventory_service import expiry_status, local_today

REPORT_TYPES = {"inventory", "expiry", "movements", "purchases", "dispensing"}
MAX_REPORT_ROWS = 10_000

REPORT_LABELS = {
    "inventory": "Inventory valuation",
    "expiry": "Expiry monitoring",
    "movements": "Stock movement ledger",
    "purchases": "Purchase receipts",
    "dispensing": "Dispensing history",
}


def business_timezone() -> ZoneInfo:
    try:
        from flask import current_app
        name = current_app.config.get("APP_TIMEZONE", "Asia/Manila")
    except RuntimeError:
        name = "Asia/Manila"
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo("Asia/Manila")


def period_bounds(start_date: date, end_date: date) -> tuple[datetime, datetime]:
    """Convert inclusive business-local dates into UTC-aware query boundaries."""
    zone = business_timezone()
    start_local = datetime.combine(start_date, time.min, tzinfo=zone)
    end_local = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=zone)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def _local_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(business_timezone())


def _money(value) -> Decimal:
    if value is None:
        return Decimal("0.00")
    return Decimal(str(value)).quantize(Decimal("0.01"))


def _money_text(value) -> str:
    return f"{_money(value):,.2f}"


def _month_key(value: datetime | None) -> str:
    local_value = _local_datetime(value)
    return local_value.strftime("%Y-%m") if local_value else "Unknown"


def _month_label(key: str) -> str:
    try:
        return datetime.strptime(key, "%Y-%m").strftime("%b %Y")
    except ValueError:
        return key


def _months_between(start_date: date, end_date: date) -> list[str]:
    cursor = date(start_date.year, start_date.month, 1)
    final = date(end_date.year, end_date.month, 1)
    keys = []
    while cursor <= final:
        keys.append(cursor.strftime("%Y-%m"))
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)
    return keys


def _fetch_window_rows(query, order_by, limit: int = MAX_REPORT_ROWS):
    records = query.order_by(*order_by).limit(limit + 1).all()
    return records[:limit], len(records) > limit


def build_report(report_type: str, start_date: date, end_date: date) -> dict:
    """Build KPI summaries, chart series, and export-ready rows for a report view."""
    if report_type not in REPORT_TYPES:
        raise ValueError("Choose a valid report type.")
    if start_date > end_date:
        raise ValueError("The start date must be on or before the end date.")
    if (end_date - start_date).days > 1095:
        raise ValueError("Choose a reporting period of three years or less.")

    today = local_today()
    start_dt, end_dt = period_bounds(start_date, end_date)

    medicines = Medicine.query.options(selectinload(Medicine.batches)).order_by(Medicine.generic_name).all()
    active_medicines = [medicine for medicine in medicines if medicine.is_active]
    all_batches = Batch.query.options(joinedload(Batch.medicine)).order_by(Batch.expiry_date.asc().nullslast(), Batch.id.asc()).all()

    total_on_hand = sum(batch.quantity for batch in all_batches)
    available_units = sum(medicine.available_stock for medicine in active_medicines)
    low_stock_medicines = [medicine for medicine in active_medicines if medicine.available_stock <= medicine.minimum_stock]
    stock_value = sum((_money(batch.purchase_price) * batch.quantity for batch in all_batches), Decimal("0.00"))
    expired_units = sum(batch.quantity for batch in all_batches if batch.quantity > 0 and batch.expiry_date and batch.expiry_date < today)
    expiring_30_units = sum(batch.quantity for batch in all_batches if batch.quantity > 0 and not batch.is_quarantined and batch.expiry_date and today <= batch.expiry_date <= today + timedelta(days=30))
    expiring_90_units = sum(batch.quantity for batch in all_batches if batch.quantity > 0 and not batch.is_quarantined and batch.expiry_date and today <= batch.expiry_date <= today + timedelta(days=90))

    movement_query = StockMovement.query.options(
        joinedload(StockMovement.batch).joinedload(Batch.medicine),
        joinedload(StockMovement.user),
    ).filter(StockMovement.created_at >= start_dt, StockMovement.created_at < end_dt)
    movement_rows, movement_truncated = _fetch_window_rows(
        movement_query, [StockMovement.created_at.desc(), StockMovement.id.desc()]
    )

    receipt_query = PurchaseReceiptItem.query.join(PurchaseReceiptItem.receipt).options(
        joinedload(PurchaseReceiptItem.receipt).joinedload(PurchaseReceipt.purchase).joinedload(Purchase.supplier),
        joinedload(PurchaseReceiptItem.purchase_item).joinedload(PurchaseItem.medicine),
        joinedload(PurchaseReceiptItem.batch),
    ).filter(PurchaseReceipt.received_at >= start_dt, PurchaseReceipt.received_at < end_dt)
    receipt_rows, receipt_truncated = _fetch_window_rows(
        receipt_query, [PurchaseReceipt.received_at.desc(), PurchaseReceiptItem.id.desc()]
    )

    dispensing_query = DispensingItem.query.join(DispensingItem.dispensing).options(
        joinedload(DispensingItem.dispensing).joinedload(Dispensing.processor),
        joinedload(DispensingItem.batch).joinedload(Batch.medicine),
    ).filter(Dispensing.created_at >= start_dt, Dispensing.created_at < end_dt)
    dispensing_rows, dispensing_truncated = _fetch_window_rows(
        dispensing_query, [Dispensing.created_at.desc(), DispensingItem.id.desc()]
    )

    # Exact period KPIs are database aggregates, independent of the 10,000-row display cap.
    movement_in = db.session.query(func.coalesce(func.sum(case((StockMovement.quantity_change > 0, StockMovement.quantity_change), else_=0)), 0)).filter(
        StockMovement.created_at >= start_dt, StockMovement.created_at < end_dt
    ).scalar() or 0
    movement_out = db.session.query(func.coalesce(func.sum(case((StockMovement.quantity_change < 0, -StockMovement.quantity_change), else_=0)), 0)).filter(
        StockMovement.created_at >= start_dt, StockMovement.created_at < end_dt
    ).scalar() or 0
    dispensing_units = db.session.query(func.coalesce(func.sum(DispensingItem.quantity), 0)).join(
        DispensingItem.dispensing
    ).filter(Dispensing.created_at >= start_dt, Dispensing.created_at < end_dt).scalar() or 0
    purchase_value_expr = PurchaseReceiptItem.quantity * func.coalesce(
        PurchaseReceiptItem.unit_cost, PurchaseItem.unit_cost, 0
    )
    purchase_value = db.session.query(func.coalesce(func.sum(purchase_value_expr), 0)).join(
        PurchaseReceiptItem.receipt
    ).join(PurchaseReceiptItem.purchase_item).filter(
        PurchaseReceipt.received_at >= start_dt, PurchaseReceipt.received_at < end_dt
    ).scalar() or 0
    receipt_count = db.session.query(func.count(func.distinct(PurchaseReceipt.id))).join(
        PurchaseReceiptItem, PurchaseReceiptItem.receipt_id == PurchaseReceipt.id
    ).filter(PurchaseReceipt.received_at >= start_dt, PurchaseReceipt.received_at < end_dt).scalar() or 0

    # Chart datasets use lightweight scalar queries (not the 10,000-row table sample),
    # grouped in the configured business timezone so month boundaries are consistent.
    month_keys = _months_between(start_date, end_date)
    monthly_in = defaultdict(int)
    monthly_out = defaultdict(int)
    monthly_dispensed = defaultdict(int)
    monthly_purchase_value = defaultdict(Decimal)
    movement_chart_rows = db.session.query(
        StockMovement.created_at, StockMovement.quantity_change
    ).filter(StockMovement.created_at >= start_dt, StockMovement.created_at < end_dt).all()
    for created_at, quantity_change in movement_chart_rows:
        key = _month_key(created_at)
        if quantity_change > 0:
            monthly_in[key] += quantity_change
        elif quantity_change < 0:
            monthly_out[key] += abs(quantity_change)

    dispensing_chart_rows = db.session.query(
        Dispensing.created_at, func.coalesce(func.sum(DispensingItem.quantity), 0)
    ).join(DispensingItem, DispensingItem.dispensing_id == Dispensing.id).filter(
        Dispensing.created_at >= start_dt, Dispensing.created_at < end_dt
    ).group_by(Dispensing.id, Dispensing.created_at).all()
    for created_at, quantity in dispensing_chart_rows:
        monthly_dispensed[_month_key(created_at)] += int(quantity or 0)

    purchase_chart_rows = db.session.query(
        PurchaseReceipt.received_at, PurchaseReceiptItem.quantity,
        func.coalesce(PurchaseReceiptItem.unit_cost, PurchaseItem.unit_cost, 0),
    ).join(PurchaseReceiptItem, PurchaseReceiptItem.receipt_id == PurchaseReceipt.id).join(
        PurchaseItem, PurchaseItem.id == PurchaseReceiptItem.purchase_item_id
    ).filter(PurchaseReceipt.received_at >= start_dt, PurchaseReceipt.received_at < end_dt).all()
    for received_at, quantity, unit_cost in purchase_chart_rows:
        monthly_purchase_value[_month_key(received_at)] += _money(unit_cost) * quantity

    expiry_counts = {"Expired": 0, "0–30 days": 0, "31–60 days": 0, "61–90 days": 0, "Over 90 days": 0, "No expiry": 0, "Quarantined": 0}
    for batch in all_batches:
        if batch.quantity <= 0:
            continue
        status, days_left = expiry_status(batch, today)
        if status == "Expired":
            expiry_counts["Expired"] += batch.quantity
        elif batch.is_quarantined:
            expiry_counts["Quarantined"] += batch.quantity
        elif days_left is None:
            expiry_counts["No expiry"] += batch.quantity
        elif days_left <= 30:
            expiry_counts["0–30 days"] += batch.quantity
        elif days_left <= 60:
            expiry_counts["31–60 days"] += batch.quantity
        elif days_left <= 90:
            expiry_counts["61–90 days"] += batch.quantity
        else:
            expiry_counts["Over 90 days"] += batch.quantity

    # Report rows and consistent column headings feed the on-screen table and all export formats.
    rows = []
    if report_type == "inventory":
        headers = ["Generic name", "Brand", "Strength", "Dosage form", "On hand", "Eligible", "Minimum", "Batches", "Stock value", "Catalog status"]
        for medicine in medicines:
            batches = medicine.batches
            value = sum((_money(batch.purchase_price) * batch.quantity for batch in batches), Decimal("0.00"))
            eligible = medicine.available_stock if medicine.is_active else 0
            rows.append([
                medicine.generic_name, medicine.brand_name or "", medicine.strength or "", medicine.dosage_form or "",
                medicine.total_stock, eligible, medicine.minimum_stock, len(batches), _money_text(value),
                "Active" if medicine.is_active else "Archived",
            ])
    elif report_type == "expiry":
        headers = ["Medicine", "Brand", "Batch", "Expiry date", "Days remaining", "Quantity", "Status", "Storage location"]
        for batch in all_batches:
            if batch.quantity <= 0:
                continue
            status, days_left = expiry_status(batch, today)
            rows.append([
                batch.medicine.generic_name, batch.medicine.brand_name or "", batch.batch_number,
                batch.expiry_date.isoformat() if batch.expiry_date else "Not recorded",
                days_left if days_left is not None else "", batch.quantity, status, batch.storage_location or "",
            ])
    elif report_type == "movements":
        headers = ["Date/time", "Medicine", "Batch", "Movement", "Quantity change", "Reference", "User", "Notes"]
        for item in movement_rows:
            local_dt = _local_datetime(item.created_at)
            rows.append([
                local_dt.strftime("%Y-%m-%d %H:%M") if local_dt else "", item.batch.medicine.generic_name,
                item.batch.batch_number, item.movement_type, item.quantity_change, item.reference or "",
                item.user.full_name if item.user else "System", item.notes or "",
            ])
    elif report_type == "purchases":
        headers = ["Received date", "Receipt reference", "Purchase order", "Supplier", "Medicine", "Batch", "Quantity", "Unit cost", "Line total"]
        for item in receipt_rows:
            receipt = item.receipt
            purchase = receipt.purchase
            unit_cost = item.unit_cost if item.unit_cost is not None else item.purchase_item.unit_cost
            line_total = _money(unit_cost) * item.quantity
            local_dt = _local_datetime(receipt.received_at)
            rows.append([
                local_dt.strftime("%Y-%m-%d %H:%M") if local_dt else "", receipt.reference_number,
                purchase.reference_number or "", purchase.supplier.name if purchase.supplier else "",
                item.purchase_item.medicine.generic_name, item.batch.batch_number, item.quantity,
                _money_text(unit_cost), _money_text(line_total),
            ])
    elif report_type == "dispensing":
        headers = ["Date/time", "Reference", "Medicine", "Batch", "Quantity", "Recipient reference", "Processed by", "Notes"]
        for item in dispensing_rows:
            transaction = item.dispensing
            local_dt = _local_datetime(transaction.created_at)
            rows.append([
                local_dt.strftime("%Y-%m-%d %H:%M") if local_dt else "", transaction.reference_number or "",
                item.batch.medicine.generic_name, item.batch.batch_number, item.quantity,
                transaction.recipient_reference or "", transaction.processor.full_name if transaction.processor else "System",
                transaction.notes or "",
            ])

    if report_type == "inventory":
        total_report_rows = len(medicines)
    elif report_type == "expiry":
        total_report_rows = sum(1 for batch in all_batches if batch.quantity > 0)
    elif report_type == "movements":
        total_report_rows = db.session.query(func.count(StockMovement.id)).filter(
            StockMovement.created_at >= start_dt, StockMovement.created_at < end_dt
        ).scalar() or 0
    elif report_type == "purchases":
        total_report_rows = db.session.query(func.count(PurchaseReceiptItem.id)).join(
            PurchaseReceiptItem.receipt
        ).filter(PurchaseReceipt.received_at >= start_dt, PurchaseReceipt.received_at < end_dt).scalar() or 0
    else:
        total_report_rows = db.session.query(func.count(DispensingItem.id)).join(
            DispensingItem.dispensing
        ).filter(Dispensing.created_at >= start_dt, Dispensing.created_at < end_dt).scalar() or 0

    truncated = (
        total_report_rows > MAX_REPORT_ROWS
        or (report_type == "movements" and movement_truncated)
        or (report_type == "purchases" and receipt_truncated)
        or (report_type == "dispensing" and dispensing_truncated)
    )

    low_stock_rows = sorted(low_stock_medicines, key=lambda medicine: (medicine.available_stock - medicine.minimum_stock, medicine.generic_name))[:8]
    return {
        "report_type": report_type,
        "report_label": REPORT_LABELS[report_type],
        "start_date": start_date,
        "end_date": end_date,
        "today": today,
        "summary": {
            "medicine_count": len(active_medicines),
            "total_on_hand": total_on_hand,
            "available_units": available_units,
            "low_stock_count": len(low_stock_medicines),
            "stock_value": _money(stock_value),
            "expired_units": expired_units,
            "expiring_30_units": expiring_30_units,
            "expiring_90_units": expiring_90_units,
            "movement_in": int(movement_in),
            "movement_out": int(movement_out),
            "dispensing_units": int(dispensing_units),
            "purchase_value": _money(purchase_value),
            "receipt_count": int(receipt_count),
        },
        "headers": headers,
        "rows": rows[:MAX_REPORT_ROWS],
        "row_count": int(total_report_rows),
        "truncated": truncated,
        "low_stock_rows": low_stock_rows,
        "charts": {
            "month_labels": [_month_label(key) for key in month_keys],
            "stock_in": [monthly_in[key] for key in month_keys],
            "stock_out": [monthly_out[key] for key in month_keys],
            "dispensed": [monthly_dispensed[key] for key in month_keys],
            "purchase_value": [float(monthly_purchase_value[key]) for key in month_keys],
            "expiry_labels": list(expiry_counts.keys()),
            "expiry_units": list(expiry_counts.values()),
        },
    }
