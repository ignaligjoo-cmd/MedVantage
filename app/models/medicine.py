from datetime import datetime, timezone
from app.extensions import db


class Medicine(db.Model):
    __tablename__ = "medicines"

    id = db.Column(db.Integer, primary_key=True)
    generic_name = db.Column(db.String(160), nullable=False, index=True)
    brand_name = db.Column(db.String(160))
    strength = db.Column(db.String(80))
    dosage_form = db.Column(db.String(80))
    category = db.Column(db.String(100))
    manufacturer = db.Column(db.String(160))
    description = db.Column(db.Text)
    minimum_stock = db.Column(db.Integer, nullable=False, default=10)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    barcodes = db.relationship("Barcode", back_populates="medicine", cascade="all, delete-orphan")
    batches = db.relationship("Batch", back_populates="medicine")

    @property
    def total_stock(self):
        """All on-hand units, including expired or quarantined stock."""
        return sum(batch.quantity for batch in self.batches if batch.quantity > 0)

    @property
    def available_stock(self):
        """Units eligible for dispensing today (not expired or quarantined)."""
        from app.services.inventory_service import local_today
        today = local_today()
        return sum(
            batch.quantity
            for batch in self.batches
            if batch.quantity > 0
            and not batch.is_quarantined
            and (batch.expiry_date is None or batch.expiry_date >= today)
        )
