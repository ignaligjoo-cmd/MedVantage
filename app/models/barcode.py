from datetime import datetime, timezone
from app.extensions import db

class Barcode(db.Model):
    __tablename__ = "barcodes"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(64), unique=True, nullable=False, index=True)
    symbology = db.Column(db.String(30), nullable=False, default="UNKNOWN")
    is_internal = db.Column(db.Boolean, nullable=False, default=False)
    medicine_id = db.Column(db.Integer, db.ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    medicine = db.relationship("Medicine", back_populates="barcodes")
