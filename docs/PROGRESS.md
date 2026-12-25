# Progress: contracts, reports, interface, inventory

If the work stops, read this file and continue from the first step that is not "done".

- Branch 1: `feature/contracts-reports-ui` (contracts, reports, interface). Branch 2: `feature/inventory-pro`, created from branch 1.
- Nothing is pushed. The main database (`imedora_integration_test` on port 5432) is **not** migrated or seeded without the owner's approval.
- Tests that need a database run only on throwaway PostgreSQL servers.

## Contracts, reports and interface

| Phase | Status | Notes |
|---|---|---|
| 1. Collapsible sidebar group | done | Tested in a browser, Arabic and English, desktop, icons only and 390 px |
| 2. Settings page | done | Tested in a browser with real saving. Date format, 12/24 hours and first weekday were removed: nothing in the app used them |
| 3. Maintenance companies | done | API tests, and a browser walk-through in Arabic (1440 px) and English (390 px) |
| 4. Contracts | done | API tests, and a browser walk-through: draft, missing data, signature, company visit, amendment, every role, other hospital |
| 5. Protocol document | done | PDF tests, every page looked at in Arabic and English, preview checked in a browser. The clause texts need a legal review |
| 6. Branded reports | done | Seven reports, PDF and Excel, Arabic and English; 15 API tests; every report type drawn and looked at; print buttons walked through in a browser (1440 and 390 px) |
| 7. Demo data | done | `python -m scripts.demo.seed_contracts` (shows the plan unless `--apply`); 3 tests; run twice on a test database and looked at in a browser. Not run on the main database |
| 8. Verification and report | done | [CONTRACTS_REPORT.md](CONTRACTS_REPORT.md), with the test results and what was not verified. Sample PDFs in `docs/samples` |

## Inventory

| Part | Status | Notes |
|---|---|---|
| 1. Part data and photos | done | Migration `0011`; photo tests; browser walk-through, including a broken picture |
| 2. Prices | done | Average cost, target price warning, price history with a chart, opening cost once |
| 3. Stock movements | done | Migration `0012`; append-only ledger, receipts, loss, correction, transfer, stock count |
| 4. Totals | done | Totals from the backend for the whole filtered list; cost on the maintenance record and the device page |
| 5. Pages | done | Arabic and English at 1440 and 390 px, dark theme, every role |
| 6. Reports | done | Five reports, PDF and Excel, Arabic and English; every PDF looked at |
| Demo data | done | `python -m scripts.demo.seed_inventory` (shows the plan unless `--apply`); run twice on a test database. Not run on the main database |
| Verification and report | in progress | [INVENTORY_REPORT.md](INVENTORY_REPORT.md) |
