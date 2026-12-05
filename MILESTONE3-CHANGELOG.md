# MedVantage 2.0 — Milestone 3: Supplier Management & Purchasing

## Supplier directory
- Create, edit, activate and deactivate suppliers.
- Search-resistant duplicate name check (case-insensitive at the application layer).
- Supplier history is preserved; deletion is intentionally not offered.
- Supplier management is restricted to administrator, pharmacist and inventory roles; all authenticated roles can view the directory.

## Purchase orders
- Create multi-line draft purchase orders with a supplier, quantities, optional unit costs and notes.
- Edit drafts before placement.
- Place an order, track ordered / partially received / received / cancelled states, and cancel open orders without deleting history.
- Unique generated purchase order references.

## Delivery receiving
- Receive a full or partial delivery against an order.
- Capture the actual lot number, expiry date, received quantity, unit cost and storage location at receipt time.
- Each posted receipt writes a receipt header, receipt lines, batch stock quantities, stock movement ledger rows and audit log entries in one database transaction.
- Prevent over-receiving, duplicate form lines, expired incoming batches, inactive medicines, quarantined lot merges and conflicting lot expiry dates.
- Partial delivery is supported. The purchase order remains partially received until all ordered units are received.
- Cancelling a partially received order preserves stock already received and blocks further receipts.

## Database changes
- `purchase_items.received_quantity` tracks cumulative received quantity.
- `purchase_items.batch_number` is nullable because the supplier's lot number is often unknown when the order is created.
- Added `purchase_receipts` and `purchase_receipt_items` to preserve partial-delivery history and connect receipt lines to inventory batches.
- Added migration `20261205_0003` after Milestone 2.

## Railway preparation
- Kept the Dockerfile, Gunicorn entry point and Procfile port-aware.
- Documented dashboard-based pre-deploy migrations and health-check setup.
- Avoided legacy `railway.json` Config-as-Code because Railway now marks that mechanism deprecated and plans to end its legacy support in 2027.

## Verification
- Static Python compilation, JavaScript syntax check, template parsing and ZIP integrity checks were run during packaging.
- Runtime Flask/PostgreSQL tests must still be run in an environment with the project requirements installed. SQLite test coverage is included; PostgreSQL integration/concurrency validation remains a pre-deployment task.
