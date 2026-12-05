from flask import Blueprint, render_template, request
from sqlalchemy import or_
from sqlalchemy.orm import joinedload

from app.models import AuditLog
from app.security import roles_required

admin_bp = Blueprint("admin", __name__)


@admin_bp.get("/audit-logs")
@roles_required("admin")
def audit_logs():
    search = (request.args.get("q") or "").strip()[:100]
    query = AuditLog.query.options(joinedload(AuditLog.actor))
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(
            AuditLog.action.ilike(pattern),
            AuditLog.entity_type.ilike(pattern),
            AuditLog.details.ilike(pattern),
        ))
    pagination = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).paginate(
        page=max(1, request.args.get("page", 1, type=int) or 1),
        per_page=50,
        error_out=False,
    )
    return render_template("admin/audit_logs.html", pagination=pagination, search=search)
