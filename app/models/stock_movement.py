from datetime import datetime, timezone
from app.extensions import db


class StockMovement(db.Model):
    __tablename__ = "stock_movements"

    id = db.Column(db.Integer, primary_key=True)
    batch_id = db.Column(db.Integer, db.ForeignKey("batches.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    movement_type = db.Column(db.String(30), nullable=False)  # RECEIVE, PURCHASE_RECEIPT, DISPENSE, ADJUSTMENT
    quantity_change = db.Column(db.Integer, nullable=False)
    reference = db.Column(db.String(120), index=True)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    batch = db.relationship("Batch")
    user = db.relationship("User")
