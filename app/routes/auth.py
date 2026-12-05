from datetime import datetime, timedelta, timezone
from flask import Blueprint, render_template, redirect, url_for, flash, request, session
from flask_login import login_user, logout_user, login_required, current_user
from sqlalchemy import func
from app.extensions import db
from app.models import User, AuditLog
from app.security import password_policy_error, valid_email

auth_bp = Blueprint("auth", __name__)

@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = db.session.query(User).filter(func.lower(User.email) == email).first()
        now = datetime.now(timezone.utc)
        if user and user.locked_until:
            locked_until = user.locked_until
            if locked_until.tzinfo is None:
                locked_until = locked_until.replace(tzinfo=timezone.utc)
            if locked_until > now:
                flash("Too many failed sign-in attempts. Please try again later.", "danger")
                return render_template("auth/login.html"), 429
            user.locked_until = None
            user.failed_login_attempts = 0
        if user and user.is_active_account and user.check_password(password):
            user.failed_login_attempts = 0
            user.locked_until = None
            db.session.add(AuditLog(user_id=user.id, action="LOGIN_SUCCESS", entity_type="User", entity_id=user.id))
            db.session.commit()
            login_user(user, fresh=True)
            session.permanent = True
            next_url = request.args.get("next", "")
            # Only allow same-site relative paths to prevent open redirects.
            if next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect(url_for("dashboard.index"))
        if user:
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= 5:
                user.locked_until = now + timedelta(minutes=15)
            db.session.add(AuditLog(user_id=user.id, action="LOGIN_FAILED", entity_type="User", entity_id=user.id))
            db.session.commit()
        else:
            # Record a generic event without retaining the submitted email address.
            db.session.add(AuditLog(action="LOGIN_FAILED", entity_type="Authentication",
                                    details="Sign-in attempt for an unrecognized account."))
            db.session.commit()
        flash("Invalid email or password.", "danger")
    return render_template("auth/login.html")

@auth_bp.route("/setup", methods=["GET", "POST"])
def setup():
    if User.query.first():
        flash("Initial setup is already complete. Please sign in.", "info")
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        password_error = password_policy_error(password)
        if not name or len(name) > 120 or not valid_email(email) or password_error:
            flash(password_error or "Enter a name of 120 characters or fewer and a valid email address.", "danger")
        elif User.query.filter_by(email=email).first():
            flash("That email is already registered.", "danger")
        else:
            user = User(full_name=name, email=email, role="admin")
            user.set_password(password)
            db.session.add(user)
            db.session.flush()
            db.session.add(AuditLog(user_id=user.id, action="INITIAL_ADMIN_CREATED", entity_type="User", entity_id=user.id))
            db.session.commit()
            flash("Administrator account created. You can now sign in.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth/setup.html")

@auth_bp.post("/logout")
@login_required
def logout():
    db.session.add(AuditLog(user_id=current_user.id, action="LOGOUT", entity_type="User", entity_id=current_user.id))
    db.session.commit()
    logout_user()
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))


@auth_bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    from app.security import password_policy_error, valid_email

    if request.method == "POST":
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")
        policy_error = password_policy_error(new_password)
        if not current_user.check_password(current_password):
            flash("Your current password is incorrect.", "danger")
        elif policy_error:
            flash(policy_error, "danger")
        elif new_password != confirm_password:
            flash("The new password and confirmation do not match.", "danger")
        elif current_user.check_password(new_password):
            flash("Choose a password different from your current password.", "danger")
        else:
            current_user.set_password(new_password)
            current_user.session_version += 1
            db.session.add(AuditLog(user_id=current_user.id, action="PASSWORD_CHANGED",
                                    entity_type="User", entity_id=current_user.id,
                                    details="User changed their own password; prior sessions invalidated."))
            db.session.commit()
            logout_user()
            session.clear()
            flash("Password changed. Sign in again with your new password.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth/change_password.html")
