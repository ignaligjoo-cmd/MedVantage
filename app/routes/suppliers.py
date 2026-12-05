from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import AuditLog, Supplier
from app.security import roles_required

suppliers_bp = Blueprint("suppliers", __name__)
VIEW_ROLES = ("admin", "pharmacist", "inventory", "cashier", "viewer")
MANAGE_ROLES = ("admin", "pharmacist", "inventory")


def _supplier_values(form):
    name = (form.get("name") or "").strip()
    if not name or len(name) > 160:
        raise ValueError("Supplier name is required and must be 160 characters or fewer.")
    email = (form.get("email") or "").strip().lower() or None
    if email and ("@" not in email or "." not in email.split("@")[-1] or len(email) > 255):
        raise ValueError("Enter a valid supplier email address.")
    return {
        "name": name,
        "contact_person": (form.get("contact_person") or "").strip()[:120] or None,
        "email": email,
        "phone": (form.get("phone") or "").strip()[:50] or None,
        "address": (form.get("address") or "").strip()[:2000] or None,
    }


@suppliers_bp.get("/")
@roles_required(*VIEW_ROLES)
def index():
    suppliers = Supplier.query.order_by(Supplier.is_active.desc(), Supplier.name.asc()).all()
    return render_template("suppliers/index.html", suppliers=suppliers)


@suppliers_bp.route("/new", methods=["GET", "POST"])
@roles_required(*MANAGE_ROLES)
def create():
    if request.method == "POST":
        try:
            values = _supplier_values(request.form)
            duplicate = Supplier.query.filter(func.lower(Supplier.name) == values["name"].lower()).first()
            if duplicate:
                raise ValueError("A supplier with that name already exists.")
            supplier = Supplier(**values, is_active=True)
            db.session.add(supplier)
            db.session.flush()
            db.session.add(AuditLog(user_id=current_user.id, action="SUPPLIER_CREATED",
                                    entity_type="Supplier", entity_id=supplier.id,
                                    details=f"Created supplier {supplier.name}."))
            db.session.commit()
            flash("Supplier registered successfully.", "success")
            return redirect(url_for("suppliers.index"))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        except IntegrityError:
            db.session.rollback()
            flash("A supplier with that name already exists. Refresh and try again.", "danger")
    return render_template("suppliers/form.html", supplier=None)


@suppliers_bp.route("/<int:supplier_id>/edit", methods=["GET", "POST"])
@roles_required(*MANAGE_ROLES)
def edit(supplier_id):
    supplier = Supplier.query.get_or_404(supplier_id)
    if request.method == "POST":
        try:
            values = _supplier_values(request.form)
            duplicate = Supplier.query.filter(
                func.lower(Supplier.name) == values["name"].lower(), Supplier.id != supplier.id
            ).first()
            if duplicate:
                raise ValueError("Another supplier already uses that name.")
            for key, value in values.items():
                setattr(supplier, key, value)
            db.session.add(AuditLog(user_id=current_user.id, action="SUPPLIER_UPDATED",
                                    entity_type="Supplier", entity_id=supplier.id,
                                    details=f"Updated supplier {supplier.name}."))
            db.session.commit()
            flash("Supplier details updated.", "success")
            return redirect(url_for("suppliers.index"))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        except IntegrityError:
            db.session.rollback()
            flash("The supplier could not be updated because of a conflicting record.", "danger")
    return render_template("suppliers/form.html", supplier=supplier)


@suppliers_bp.post("/<int:supplier_id>/toggle-active")
@roles_required(*MANAGE_ROLES)
def toggle_active(supplier_id):
    supplier = Supplier.query.get_or_404(supplier_id)
    supplier.is_active = not supplier.is_active
    db.session.add(AuditLog(user_id=current_user.id, action="SUPPLIER_ACTIVATED" if supplier.is_active else "SUPPLIER_DEACTIVATED",
                            entity_type="Supplier", entity_id=supplier.id,
                            details=f"Supplier {supplier.name} {'activated' if supplier.is_active else 'deactivated'}."))
    db.session.commit()
    flash("Supplier status updated. Existing purchase and batch history was preserved.", "success")
    return redirect(url_for("suppliers.index"))
