# Spare parts inventory: final report

Branch `feature/landing-page` contains the work (commits `c9ad042` to `b86b7a2`); later fixes are on `release/graduation`. Date: 2026-12-25.
Nothing was pushed, and the main database was not migrated or seeded.

## What was built

| Area | Result |
|---|---|
| Parts | Arabic and English name, category, manufacturer, compatible device models, archive, photos with one main photo |
| Stock | Per hospital: quantity, minimum, target, store, shelf, bin, status (available, low, out of stock) |
| Prices | Receipts with price, supplier and invoice; weighted average cost; target price warning; cost of old stock entered once |
| Movements | Every change is one ledger row: opening, receipt, use, return, loss, correction, transfer, stock count |
| Stock count | Count sheet, differences, approval; the approval writes the corrections |
| Purchase list | Parts at or below the minimum, with the amount up to the target |
| Costs | Parts cost on the maintenance record and on the device page |
| Reports | Stock, movements, parts used, purchase list, stock count: PDF and Excel, Arabic and English |
| Demo data | `scripts.demo.seed_inventory`: 20 fictional parts |

## Rules

- A missing price is never shown as zero.
- Stock cannot go below zero: a row lock in the backend and a CHECK in the database.
- The ledger only grows. The restricted database role (`scripts/setup_db_roles.py`) may not change or delete its rows.
- Technicians see quantities but no prices. Department users see no inventory. Engineers see their own hospital, administrators the organization.
- Only administrators transfer stock between hospitals. Both sides change in one transaction, or neither.

## Database

Migrations `0011_part_catalog` and `0012_stock_ledger`. New tables: `part_device_models`, `part_photos`, `stock_movements`, `stock_counts`, `stock_count_lines`.
Measured after `0012` (without `alembic_version`): 34 tables, 34 primary keys, 91 foreign keys, 32 unique and 37 check constraints.
Existing stock gets one opening movement with its quantity and no price.

## Verified on 2026-12-25

- Upgrade on a copy of the demo database: every earlier row unchanged.
- Using 2 parts in a maintenance record: stock 10 to 8, one ledger row of -2, and the Excel stock report shows 8. Using more than the stock: refused (409).
- Demo records on that copy: 20 parts, 25 receipts, 20 repairs that use parts. A second run adds nothing.
- All inventory pages opened for four roles in Arabic and English.
- Automated tests: `test_inventory_api`, `test_stock_ledger_api`, `test_part_photos_api`, `test_part_usage_api`, `test_parts_unit`, `test_demo_inventory` and `frontend/tests/inventory.test.mjs`.

## The `/inventory` page crash

The running demo backend was an older version whose stock rows had no `status`, and the page needed it. The page now shows such a row without a status, one definition of each status is used everywhere, and an error page appears instead of a blank one.

## Not verified and limits

- The new web page against the old running demo backend itself.
- The main database is still at `0006`: the new pages need the upgrade first.
- The parts catalogue is shared by all hospitals: an engineer of one hospital can change a part for all.
- Flutter shows stock but has no pages for prices, movements or counts.
- Sample reports are in `docs/samples`; they contain fictional data only.
