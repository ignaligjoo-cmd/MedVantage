from flask import Blueprint, render_template
from sqlalchemy import func
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import Medicine, Batch, Supplier
from app.security import roles_required
from app.services.inventory_service import expiry_status, local_today


dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.get("/")
@roles_required("admin", "pharmacist", "inventory", "cashier", "viewer")
def index():
    medicine_count = Medicine.query.filter_by(is_active=True).count()
    supplier_count = Supplier.query.filter_by(is_active=True).count()
    total_stock = db.session.query(func.coalesce(func.sum(Batch.quantity), 0)).scalar()
    medicines = Medicine.query.options(selectinload(Medicine.batches)).filter_by(is_active=True).all()
    low_stock = [medicine for medicine in medicines if medicine.available_stock <= medicine.minimum_stock]
    batches = Batch.query.all()
    today = local_today()
    statuses = [expiry_status(batch, today)[0] for batch in batches]
    expired_count = sum(1 for status in statuses if status == "Expired")
    expiring_count = sum(1 for status in statuses if status.startswith(("Critical", "Warning", "Upcoming")))
    available_stock = sum(medicine.available_stock for medicine in medicines)
    return render_template(
        "dashboard/index.html",
        medicine_count=medicine_count,
        supplier_count=supplier_count,
        total_stock=total_stock,
        available_stock=available_stock,
        expired_count=expired_count,
        expiring_count=expiring_count,
        low_stock=low_stock[:8],
    )
