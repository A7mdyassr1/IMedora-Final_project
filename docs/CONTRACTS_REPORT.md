# Maintenance contracts, reports and interface: final report

Branch `feature/contracts-reports-ui`, compared with commit `6d132a3` (the baseline). Date: 2026-12-25. Nothing was pushed, and the main database was not migrated or seeded.

## What was built

| Area | Result |
|---|---|
| Sidebar | The maintenance pages are one collapsible group |
| Settings | Account and photo, security, language and display, notifications, organization and hospital logos; every setting is saved and used |
| Maintenance companies | Bilingual names, contacts, logo, archive (never deleted), their contracts, covered devices and visits |
| Contracts | Draft, signature with locking, cancellation, amendments, covered devices, visits and performance, documents, history, reminders before the end |
| Protocol | Bilingual clauses (organization template, or per contract), draft and final PDF, amendment PDF |
| Reports | Seven reports with one layout, PDF and Excel, Arabic and English, numbered `RPT-YYYY-NNNNNN` and audited |
| Demo data | `scripts.demo.seed_contracts`: fictional companies and contracts in every state |

Hidden from technicians in the API and in PDFs, not only on the screen: contract value, payment terms and penalties.

## Measured totals

| Item | Now | Added by this work |
|---|---|---|
| Tables (without `alembic_version`) | 29 | 6 |
| Foreign keys | 74 | see the table below |
| Primary keys | 29 | 6 |
| Unique constraints | 28 | see below |
| Check constraints | 25 | see below |
| API operations (method + path) | 170 | 40 |

New tables:

| Table | Foreign keys | Unique | Check |
|---|---|---|---|
| `maintenance_companies` | 1 | 2 | 0 |
| `maintenance_contracts` | 3 | 3 | 6 |
| `contract_devices` | 3 | 1 | 0 |
| `contract_amendments` | 3 | 1 | 1 |
| `contract_protocol_templates` | 2 | 1 | 0 |
| `issued_reports` | 2 | 1 | 3 |

Existing tables also received a few new columns. Migrations: `0007` to `0010`, written by hand, each with a downgrade.

## Test results compared with the baseline

| Suite | Baseline | Now |
|---|---|---|
| Backend with PostgreSQL 17.11 (throwaway servers) | 1,596 passed, 54 skipped | 1,694 passed, 54 skipped (see the note) |
| Backend without a database | 1,001 passed, 649 skipped | 1,029 passed, 719 skipped |
| AI service | 3,098 passed, 13 skipped | 3,098 passed, 13 skipped |
| Web | 31 passed; type check, lint and build OK | 31 passed; type check, lint and build OK |
| Flutter | 326 passed, analyzer clean | 326 passed, analyzer clean |

Note on the PostgreSQL run: the full run gave 1,691 passed and 3 failed. The three failures were hard-coded expectations in the tests: the name of the newest migration (2) and the list of notification types (1). After the corrections, and after three small text and layout fixes, the affected test files were run again and all passed. The complete suite was not repeated as one run after them.

Changed expectations in existing tests (none was deleted, skipped or weakened):

- `test_integration_db_check.py`: the newest migration is `0010_issued_reports`. The three refusal checks now compare the full name instead of its first four characters.
- `test_mobile_contract.py`: the notification types `contract_expiring` and `contract_expired` are part of the contract. They were also added to the mobile app and to `docs/api/mobile-contract.md`.
- `test_schema_compat.py`: the new tables and columns are listed.

Other checks:

- Migrations on an empty database: up, down to `0006` and up, down to nothing and up. The schema was identical each time.
- Every page of every PDF type was converted to an image and looked at, in Arabic and English. The amendment and the signed protocol were looked at in Arabic only.
- Browser walk-through with the real backend and a throwaway database, as administrator, engineer, technician and department user.
- 17 new or changed pages opened in Arabic and English at 1440 and 390 px: no console errors, no failed requests, no sideways scrolling.
- Speed: a PDF of 500 rows takes about 13 seconds, Excel 0.2 seconds.

## How to migrate, seed and run

Make a backup first. From the repository root, with `DATABASE_URL` naming the database **owner**:

```
alembic upgrade head
cd backend
python -m scripts.setup_db_roles        # only where the API uses its own database role
python -m scripts.demo.seed_contracts --hospital CODE --admin EMAIL                          # shows the plan only
python -m scripts.demo.seed_contracts --hospital CODE --admin EMAIL --apply --database NAME  # writes it
```

Then restart the backend. The reminders before a contract ends are sent by `python -m scripts.run_reminders`, which must be scheduled once a day. `docker-compose.yml` has **no** `reminders` service, although the script and `docs/api/staff-documents-reminders-audit.md` mention one: nothing sends reminders until it is scheduled.

## Limitations

- The Arabic and English clause texts are a starting template. A lawyer must review them before real use.
- A PDF report holds at most 500 rows and an Excel file 5,000. Beyond that the user is asked to narrow the filters.
- Date format, 12/24 hours and first weekday are not in the settings, because nothing in the application used them.
- A currency is stored per contract; values are not converted between currencies.

## Not verified

- The main database: neither the migration nor the demo data was run there.
- The Docker images were never built, so the new fonts and packages were not tested in a container.
- No physical phone. The app has no contract pages; it only shows the contract notifications.
- PostgreSQL 16 (the version in the compose file). Tests used 17.11.
- Printing on paper, and an external digital signature (only the signed copy is uploaded).

## Screens for the graduation book

1. Contracts list with the summary cards (`/maintenance/contracts`)
2. Contract summary, and its "Visits and performance" tab
3. Protocol tab, next to `docs/samples/protocol-signed-ar.pdf`
4. Company page with logo, contracts and covered devices
5. Settings, organization logos
6. Dashboard with "contracts ending soon"
7. Reports: `docs/samples/contract-performance-ar.pdf` and `device-history-ar.pdf`

Sample PDFs of the protocol and of every report are in `docs/samples`. They contain fictional data only.
