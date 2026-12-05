from functools import wraps
import re

from flask import abort
from flask_login import current_user, login_required

ROLES = {
    "admin": "Administrator",
    "pharmacist": "Pharmacist",
    "inventory": "Inventory Staff",
    "cashier": "Cashier",
    "viewer": "Read-only Viewer",
}


def roles_required(*allowed_roles):
    """Require an authenticated user whose role is explicitly allowed."""
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in allowed_roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def password_policy_error(password: str) -> str | None:
    """Return a useful policy error, or None when the password is acceptable."""
    if len(password or "") < 12:
        return "Password must contain at least 12 characters."
    if not any(character.isalpha() for character in password) or not any(character.isdigit() for character in password):
        return "Password must contain both letters and numbers."
    return None


def valid_email(email: str) -> bool:
    """Conservative server-side email shape check for account registration."""
    value = (email or "").strip()
    return len(value) <= 255 and bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value))
