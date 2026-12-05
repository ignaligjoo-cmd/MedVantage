# Milestone 4 — Reports & Analytics

## Implemented

- Added report center with five report types: inventory valuation, expiry monitoring, stock movement ledger, purchase receipts, and dispensing history.
- Added configurable inclusive date filters (business timezone, default Asia/Manila) for transaction reports.
- Added inventory, expiry, movement-in/out, purchase receipt value, and dispensing summary metrics.
- Added monthly charts for stock movement, dispensing activity, and purchase receipt value, plus current expiry exposure.
- Added CSV, Excel (`.xlsx`), and PDF downloads for the selected report.
- Added report access controls for administrators, pharmacists, inventory staff, and read-only viewers. Cashier role remains excluded from the purchasing/cost report center.
- Added export dependencies to requirements.txt: openpyxl and reportlab.
- No schema changes; the existing Alembic migration chain remains unchanged.

## Data and limits

- Inventory and expiry reports represent the current stock snapshot. Movement, purchase receipt, and dispensing reports use the selected date range.
- Stock valuation uses recorded batch purchase prices. Missing cost values are treated as zero, so this is an estimate, not an accounting valuation.
- Detailed reports cap at 10,000 rows; summary totals are separately aggregated in the database and remain uncapped.
- Monthly chart series use separate scalar queries, independent of the 10,000-row detailed table cap.
- The UI labels amounts in Philippine pesos (PHP).

## Verification

- Python syntax compilation and static Jinja parsing performed in the build environment.
- Report export code uses openpyxl and ReportLab, which are added to requirements.txt.
- Full Flask/PostgreSQL integration tests were not executed in the build environment because Flask and its extensions are not installed and dependency downloads are unavailable.
