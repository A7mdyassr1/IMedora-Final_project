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

| Part | Status |
|---|---|
| 1. Part data and photos | not started |
| 2. Prices | not started |
| 3. Stock movements | not started |
| 4. Totals | not started |
| 5. Pages | not started |
| Demo data | not started |
| Verification and report | not started |
