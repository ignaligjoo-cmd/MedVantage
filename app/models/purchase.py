from datetime import datetime, timezone
from app.extensions import db


class Purchase(db.Model):
    __tablename__ = "purchases"

    id = db.Column(db.Integer, primary_key=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=True, index=True)
    reference_number = db.Column(db.String(100), unique=True, nullable=True)
    status = db.Column(db.String(30), nullable=False, default="DRAFT", index=True)
    notes = db.Column(db.Text)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    ordered_at = db.Column(db.DateTime(timezone=True))
    items = db.relationship("PurchaseItem", back_populates="purchase", cascade="all, delete-orphan")
    supplier = db.relationship("Supplier", back_populates="purchases")
    creator = db.relationship("User", foreign_keys=[created_by])
    receipts = db.relationship("PurchaseReceipt", back_populates="purchase", cascade="all, delete-orphan",
                               order_by="PurchaseReceipt.received_at.desc()")

    @property
    def total_ordered_units(self):
        return sum(item.quantity for item in self.items)

    @property
    def total_received_units(self):
        return sum(item.received_quantity for item in self.items)

    @property
    def outstanding_units(self):
        return sum(item.outstanding_quantity for item in self.items)


class PurchaseItem(db.Model):
    __tablename__ = "purchase_items"

    id = db.Column(db.Integer, primary_key=True)
    purchase_id = db.Column(db.Integer, db.ForeignKey("purchases.id", ondelete="CASCADE"), nullable=False, index=True)
    medicine_id = db.Column(db.Integer, db.ForeignKey("medicines.id"), nullable=False)
    # A lot is not always known when an order is placed; it is captured on receipt.
    batch_number = db.Column(db.String(100), nullable=True)
    expiry_date = db.Column(db.Date)
    quantity = db.Column(db.Integer, nullable=False)
    received_quantity = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    unit_cost = db.Column(db.Numeric(12, 2))
    purchase = db.relationship("Purchase", back_populates="items")
    medicine = db.relationship("Medicine")
    receipt_items = db.relationship("PurchaseReceiptItem", back_populates="purchase_item")

    @property
    def outstanding_quantity(self):
        return max(0, self.quantity - self.received_quantity)

    @property
    def line_total(self):
        from decimal import Decimal
        return (self.unit_cost or Decimal("0.00")) * self.quantity


class PurchaseReceipt(db.Model):
    __tablename__ = "purchase_receipts"

    id = db.Column(db.Integer, primary_key=True)
    purchase_id = db.Column(db.Integer, db.ForeignKey("purchases.id", ondelete="CASCADE"), nullable=False, index=True)
    reference_number = db.Column(db.String(100), nullable=False)
    received_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    notes = db.Column(db.Text)
    received_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    purchase = db.relationship("Purchase", back_populates="receipts")
    receiver = db.relationship("User", foreign_keys=[received_by])
    items = db.relationship("PurchaseReceiptItem", back_populates="receipt", cascade="all, delete-orphan")

    __table_args__ = (db.UniqueConstraint("reference_number", name="uq_purchase_receipts_reference_number"),)


class PurchaseReceiptItem(db.Model):
    __tablename__ = "purchase_receipt_items"

    id = db.Column(db.Integer, primary_key=True)
    receipt_id = db.Column(db.Integer, db.ForeignKey("purchase_receipts.id", ondelete="CASCADE"), nullable=False, index=True)
    purchase_item_id = db.Column(db.Integer, db.ForeignKey("purchase_items.id"), nullable=False, index=True)
    batch_id = db.Column(db.Integer, db.ForeignKey("batches.id"), nullable=False, index=True)
    quantity = db.Column(db.Integer, nullable=False)
    unit_cost = db.Column(db.Numeric(12, 2))
    receipt = db.relationship("PurchaseReceipt", back_populates="items")
    purchase_item = db.relationship("PurchaseItem", back_populates="receipt_items")
    batch = db.relationship("Batch")

    __table_args__ = (db.CheckConstraint("quantity > 0", name="ck_purchase_receipt_item_quantity_positive"),)
