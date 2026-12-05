# Milestone 2 change log — Inventory Intelligence

## Functional additions

- Batch receiving creates or updates a matching medicine + lot + expiry batch and records the stock-in movement.
- Physical-count adjustment changes the batch to the counted quantity and records the signed difference plus reason.
- Quarantine/release toggles availability without silently altering on-hand quantities.
- Dispensing allocates across eligible batches in FEFO order and records a dispensing header, allocation rows, stock movements and audit event in one transaction.
- Expired and quarantined quantities remain visible as on-hand stock but are excluded from eligible stock and dispensing.
- Inventory page provides search/status filters, expiry summary counts, batch actions and movement history.
- Dashboard low-stock checks use eligible stock rather than counting expired/quarantined units as available.

## Schema changes

The included Alembic chain has a Milestone 1 baseline and a Milestone 2 upgrade. The upgrade adds `batches.supplier_id`, `batches.is_quarantined`, `batches.quarantine_reason`, related indexes/foreign key, a movement-reference index, and a positive-quantity check for dispensing allocation rows.

## Verification

- Python AST/bytecode compilation: passed.
- Jinja template parsing: passed (18 templates).
- JavaScript syntax check: passed.
- Alembic revision graph: passed (two linked revisions).
- Runtime pytest against Flask/SQLite and integration tests against PostgreSQL: not run in the build environment because Flask/Flask-SQLAlchemy/Flask-Migrate/psycopg were not installed and package index access was unavailable.

Run the automated tests on the local development computer after installing `requirements.txt`:

```powershell
pytest -q
```

For confidence before real deployment, also test the receipt, adjustment, quarantine and FEFO dispensing flows against PostgreSQL with sample data.
