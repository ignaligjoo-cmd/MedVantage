from datetime import datetime, timezone
from sqlalchemy import false

from app.extensions import db


class Batch(db.Model):
    __tablename__ = "batches"

    id = db.Column(db.Integer, primary_key=True)
    medicine_id = db.Column(db.Integer, db.ForeignKey("medicines.id"), nullable=False, index=True)
    batch_number = db.Column(db.String(100), nullable=False)
    expiry_date = db.Column(db.Date, nullable=True, index=True)
    quantity = db.Column(db.Integer, nullable=False, default=0)
    purchase_price = db.Column(db.Numeric(12, 2), nullable=True)
    selling_price = db.Column(db.Numeric(12, 2), nullable=True)
    storage_location = db.Column(db.String(120))
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=True, index=True)
    is_quarantined = db.Column(db.Boolean, nullable=False, default=False, server_default=false(), index=True)
    quarantine_reason = db.Column(db.String(500))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    medicine = db.relationship("Medicine", back_populates="batches")
    supplier = db.relationship("Supplier", back_populates="batches")

    __table_args__ = (
        db.UniqueConstraint("medicine_id", "batch_number", name="uq_medicine_batch"),
        db.CheckConstraint("quantity >= 0", name="ck_batch_quantity_nonnegative"),
    )
