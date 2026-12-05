from datetime import datetime, timezone

from flask import has_request_context, request
from sqlalchemy import event

from app.extensions import db


class AuditLog(db.Model):
    __tablename__ = "audit_logs"
    __table_args__ = (
        db.Index("ix_audit_logs_created_at", "created_at"),
        db.Index("ix_audit_logs_entity_lookup", "entity_type", "entity_id"),
        db.Index("ix_audit_logs_action_created_at", "action", "created_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    action = db.Column(db.String(80), nullable=False)
    entity_type = db.Column(db.String(80))
    entity_id = db.Column(db.Integer)
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
    user_agent = db.Column(db.String(255))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False,
                            default=lambda: datetime.now(timezone.utc))

    actor = db.relationship("User", foreign_keys=[user_id])


@event.listens_for(AuditLog, "before_insert")
def add_request_context(_mapper, _connection, audit_record):
    """Attach request metadata to audit events when created by a web request."""
    if not has_request_context():
        return
    if not audit_record.ip_address:
        audit_record.ip_address = (request.remote_addr or "")[:45] or None
    if not audit_record.user_agent:
        audit_record.user_agent = (request.user_agent.string or "")[:255] or None
