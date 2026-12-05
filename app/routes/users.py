from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import current_user
from app.extensions import db
from app.models import User, AuditLog
from app.security import roles_required, ROLES, password_policy_error, valid_email

users_bp = Blueprint("users", __name__)

@users_bp.get("/")
@roles_required("admin")
def index():
    return render_template("users/index.html", users=User.query.order_by(User.created_at.desc()).all(), roles=ROLES)

@users_bp.post("/new")
@roles_required("admin")
def create():
    name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    role = request.form.get("role", "inventory")
    password_error = password_policy_error(password)
    if not name or len(name) > 120 or not valid_email(email) or password_error or role not in ROLES or role == "admin":
        flash(password_error or "Enter a valid name and email address, then choose a non-administrator staff role.", "danger")
    elif User.query.filter_by(email=email).first():
        flash("An account with that email already exists.", "danger")
    else:
        user = User(full_name=name, email=email, role=role)
        user.set_password(password)
        db.session.add(user)
        db.session.flush()
        db.session.add(AuditLog(user_id=current_user.id, action="USER_CREATED", entity_type="User", entity_id=user.id,
                                details=f"Created {role} account"))
        db.session.commit()
        flash("Staff account created.", "success")
    return redirect(url_for("users.index"))

@users_bp.post("/<int:user_id>/update")
@roles_required("admin")
def update(user_id):
    user = User.query.get_or_404(user_id)
    new_role = request.form.get("role", user.role)
    active = request.form.get("is_active") == "on"

    if new_role not in ROLES:
        flash("Choose a valid role.", "danger")
        return redirect(url_for("users.index"))
    if user.id == current_user.id and (not active or new_role != "admin"):
        flash("You cannot deactivate or demote your own administrator account.", "danger")
        return redirect(url_for("users.index"))

    is_removing_admin = user.role == "admin" and user.is_active_account and (new_role != "admin" or not active)
    if is_removing_admin:
        active_admins = User.query.filter_by(role="admin", is_active_account=True).count()
        if active_admins <= 1:
            flash("The system must retain at least one active administrator.", "danger")
            return redirect(url_for("users.index"))

    old_role = user.role
    old_active = user.is_active_account
    user.role = new_role
    user.is_active_account = active
    if old_role != new_role or old_active != active:
        # Role or account-state changes invalidate any previously authenticated session.
        user.session_version += 1
        db.session.add(AuditLog(
            user_id=current_user.id,
            action="USER_ACCESS_UPDATED",
            entity_type="User",
            entity_id=user.id,
            details=f"Access changed: role {old_role} → {new_role}; active {old_active} → {active}.",
        ))
        db.session.commit()
        flash("User account updated. Existing sessions for this account were invalidated.", "success")
    else:
        flash("No account changes were made.", "info")
    return redirect(url_for("users.index"))
