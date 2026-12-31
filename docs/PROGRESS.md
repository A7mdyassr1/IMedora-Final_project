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
| Verification and report | done | [INVENTORY_REPORT.md](INVENTORY_REPORT.md) |

## Graduation release

Branch `release/graduation`, created from `0ee3562`. All testing used throwaway databases; the main database is still at migration `0006`.

| Part | Status | Notes |
|---|---|---|
| Web and inventory fixes | done | Password reset, page guard, return to the requested page, ticket message, unknown statuses |
| AI answers | done | One notice, better Arabic, answers per role: [AI_ANSWERS.md](AI_ANSWERS.md) |
| 14 workflows, two-hospital isolation | done | Web, API and Flutter; no phone |
| Upgrade rehearsal and restricted database role | done | On a copy of the main database, with rollback |
| Upgrade of the main database, demo records | waits for approval | Not done |

## Landing page

Branch `feature/landing-page`, created from `b86b7a2`. Only `frontend/` and this file change; the backend, the database and the sign-in code do not.

| Part | Status | Notes |
|---|---|---|
| Integration | done | The original landing page is in `frontend/src/pages/Landing/`, with its texts, order, layout and colours. Its unused parts (3D scene, hero animation) were not taken |
| Routes | done | `/` is public and loaded on demand; signed-in users see it too. `/login`, `/dashboard` and every protected address are unchanged; an unknown address still goes to `/dashboard` |
| Navigation | done | Both Login links open `/login`. Sign Up is not shown: there is no self-registration. Section links stop 100 px below the top, also while the images are still loading |
| Language | done | The application's own setting: a choice made on the landing page or on the login page holds on the other, and after a reload |
| Styles | done | Every rule is limited to `.imedora-landing`; `html`, `body` and `#root` are changed only while the page is shown, because the application does not let the document scroll. Always light, also with the dark theme |
| Images | done | Seven images as WebP in their original dimensions: 10.91 MB to 0.98 MB. The two logos stay PNG |
| Checks | done | 42 web tests (6 new), type check, lint and build. In a browser, Arabic and English: compared with the original at 390, 820, 1050 and 1440 px; 99 checks of links, menu, language, login, logout and protected pages; login, dashboard, inventory, settings and a dialog compared before and after: no difference |

Limits:

- Six icons are 1 px smaller or larger than in the original (17 to 16, 21 to 20, 23 to 24), to keep the application's standard icon sizes.
- "Contact Us" in the footer goes to the footer itself, as in the original: there are no contact details yet.
- Cairo and Inter come from Google Fonts, as in the rest of the application: a slow connection to it delays the first view of any page.
- Checked in a desktop browser at phone width, not on a real phone.

## Confirmed issues of 2026-12-26

Branch `fix/confirmed-issues`, created from `7cc1423`. No migration and no change to roles, permissions or the assistant's data access.

| Part | Notes |
|---|---|
| Assistant | The device count is always looked up; the maintenance history of a device is no longer withheld because it lists several visits; questions about a specific contract get a fixed answer: the assistant cannot look contracts up |
| Archived devices | Figures cover devices in use. Quality assurance and Maintenance records have an "Include archived devices" switch, and archived rows are labelled |
| Texts | The assistant's introduction, who may open the contract form and template pages, and the ticket history in Arabic (web and mobile) |
| Sign-out | `POST /auth/logout` ends the sign-in on the server; the web app calls it |

Limits:

- Sign-outs are kept in the server's memory: a restart of the backend forgets them, and the backend must run with one worker.
- The mobile app does not call `POST /auth/logout` yet.
- The maintenance records report (PDF, Excel) and the Tickets page still include archived devices.
