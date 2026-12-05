from flask import Blueprint, request, jsonify, render_template
from flask_login import current_user
from app.extensions import db
from app.models import Barcode, AuditLog
from app.security import roles_required

barcode_bp = Blueprint("barcode", __name__)

@barcode_bp.post("/lookup")
@roles_required("admin", "pharmacist", "inventory", "cashier", "viewer")
def lookup():
    payload = request.get_json(silent=True) or {}
    code = str(payload.get("code", "")).strip()
    if not code or len(code) > 64:
        return jsonify(ok=False, message="Enter a valid barcode value."), 400
    record = Barcode.query.filter_by(code=code).first()
    if not record or not record.medicine.is_active:
        return jsonify(ok=False, found=False, message="Barcode not registered. Register the medicine or barcode first."), 404
    med = record.medicine
    return jsonify(ok=True, found=True, medicine={
        "id": med.id, "generic_name": med.generic_name, "brand_name": med.brand_name,
        "strength": med.strength, "dosage_form": med.dosage_form,
        "category": med.category, "total_stock": med.total_stock,
        "available_stock": med.available_stock,
        "barcode": record.code, "symbology": record.symbology,
        "is_internal": record.is_internal
    })

@barcode_bp.get("/scan")
@roles_required("admin", "pharmacist", "inventory", "cashier", "viewer")
def scan_page():
    return render_template("barcode/scan.html")
