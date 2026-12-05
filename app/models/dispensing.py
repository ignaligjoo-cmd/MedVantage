from datetime import datetime, timezone
from app.extensions import db


class Dispensing(db.Model):
    __tablename__ = "dispensings"

    id = db.Column(db.Integer, primary_key=True)
    reference_number = db.Column(db.String(100), unique=True, nullable=True)
    processed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    recipient_reference = db.Column(db.String(120))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    items = db.relationship("DispensingItem", back_populates="dispensing", cascade="all, delete-orphan")
    processor = db.relationship("User")


class DispensingItem(db.Model):
    __tablename__ = "dispensing_items"

    id = db.Column(db.Integer, primary_key=True)
    dispensing_id = db.Column(db.Integer, db.ForeignKey("dispensings.id", ondelete="CASCADE"), nullable=False)
    batch_id = db.Column(db.Integer, db.ForeignKey("batches.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)

    dispensing = db.relationship("Dispensing", back_populates="items")
    batch = db.relationship("Batch")

    __table_args__ = (db.CheckConstraint("quantity > 0", name="ck_dispensing_item_quantity_positive"),)
