from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import current_user
from app.extensions import db
from app.models import Medicine, Barcode, AuditLog
from app.security import roles_required

medicines_bp = Blueprint("medicines", __name__)
EDIT_ROLES = ("admin", "pharmacist", "inventory")

@medicines_bp.get("/")
@roles_required("admin", "pharmacist", "inventory", "cashier", "viewer")
def index():
    term = request.args.get("q", "").strip()
    query = Medicine.query.filter_by(is_active=True)
    if term:
        query = query.filter(Medicine.generic_name.ilike(f"%{term}%") | Medicine.brand_name.ilike(f"%{term}%"))
    return render_template("medicines/index.html", medicines=query.order_by(Medicine.generic_name).all(), term=term)

def _clean_optional(value):
    return (value or "").strip() or None

def _save_medicine(medicine=None):
    name = request.form.get("generic_name", "").strip()
    code = request.form.get("barcode", "").strip()
    try:
        minimum_stock = int(request.form.get("minimum_stock", "10") or 10)
        if minimum_stock < 0:
            raise ValueError
    except ValueError:
        flash("Minimum stock must be a whole number of zero or greater.", "danger")
        return None
    if not name:
        flash("Generic name is required.", "danger")
        return None
    existing_code = Barcode.query.filter_by(code=code).first() if code else None
    if existing_code and (medicine is None or existing_code.medicine_id != medicine.id):
        flash("That barcode is already assigned to another medicine.", "danger")
        return None
    if medicine is None:
        medicine = Medicine(generic_name=name)
        db.session.add(medicine)
    medicine.generic_name = name
    medicine.brand_name = _clean_optional(request.form.get("brand_name"))
    medicine.strength = _clean_optional(request.form.get("strength"))
    medicine.dosage_form = _clean_optional(request.form.get("dosage_form"))
    medicine.category = _clean_optional(request.form.get("category"))
    medicine.manufacturer = _clean_optional(request.form.get("manufacturer"))
    medicine.minimum_stock = minimum_stock
    db.session.flush()
    if code:
        if existing_code:
            existing_code.symbology = request.form.get("symbology", "UNKNOWN")
            existing_code.is_internal = request.form.get("is_internal") == "on"
        else:
            db.session.add(Barcode(code=code, symbology=request.form.get("symbology", "UNKNOWN"),
                                   is_internal=request.form.get("is_internal") == "on", medicine=medicine))
    db.session.add(AuditLog(user_id=current_user.id, action="MEDICINE_SAVED", entity_type="Medicine",
                            entity_id=medicine.id, details=f"Saved {medicine.generic_name}"))
    db.session.commit()
    return medicine

@medicines_bp.route("/new", methods=["GET", "POST"])
@roles_required(*EDIT_ROLES)
def create():
    if request.method == "POST":
        med = _save_medicine()
        if med:
            flash("Medicine registered successfully.", "success")
            return redirect(url_for("medicines.index"))
    return render_template("medicines/form.html", medicine=None)

@medicines_bp.route("/<int:medicine_id>/edit", methods=["GET", "POST"])
@roles_required(*EDIT_ROLES)
def edit(medicine_id):
    med = Medicine.query.get_or_404(medicine_id)
    if request.method == "POST":
        saved = _save_medicine(med)
        if saved:
            flash("Medicine details updated.", "success")
            return redirect(url_for("medicines.index"))
    return render_template("medicines/form.html", medicine=med)

@medicines_bp.post("/<int:medicine_id>/archive")
@roles_required(*EDIT_ROLES)
def archive(medicine_id):
    med = Medicine.query.get_or_404(medicine_id)
    med.is_active = False
    db.session.add(AuditLog(user_id=current_user.id, action="MEDICINE_ARCHIVED", entity_type="Medicine",
                            entity_id=med.id, details=f"Archived {med.generic_name}"))
    db.session.commit()
    flash("Medicine archived. Historical stock records were preserved.", "success")
    return redirect(url_for("medicines.index"))
