# IMedora - Graduation status (31 December 2026)

Progress report, module matrix, test evidence and open points for the demonstration on 18 January 2027. Branch
`feature/docker-runtime`. The deployment is **local only** (127.0.0.1). It is not a production release: no hospital has
piloted it.

## How to read the states

| State | Meaning |
|---|---|
| VERIFIED | Implemented, automated tests pass, and the web pages were used in a browser against a temporary backend and PostgreSQL 17 |
| NOT VERIFIED | Implemented, but the part named was not run in this round |
| PARTIAL | A named piece is missing |

"VERIFIED" refers to the source of this branch on temporary servers. The web container was rebuilt from the same source on
31 December and answers; **the new pages have not been opened signed in on the Docker installation yet**.

## Module matrix

| # | Module | State | Evidence and what is missing |
|---|---|---|---|
| 1 | Authentication | VERIFIED | Sign-in through the form, sign-out, password reset by an administrator. Sign-in attempts are not rate limited |
| 2 | Organizations and hospitals | VERIFIED | Hospital name and address can now be edited in the web app. Further hospitals can be created only through the API |
| 3 | Departments and locations | VERIFIED | Created through the forms; also by import |
| 4 | Users | VERIFIED | Three accounts created through the form |
| 5 | Roles and permissions | VERIFIED | 36 requests per role compared; 14 pages refused to a nurse |
| 6 | Device registry | VERIFIED | Device created through the form on an empty installation |
| 7 | Device details and lifecycle | VERIFIED | Status changes, warranty, history, archive (API tests) |
| 8 | QR identification | PARTIAL | Identifier generated, looked up, and scanned by the mobile code. **The web app shows the identifier as text, not as a scannable image**; scanning on a real phone is untested |
| 9 | Preventive maintenance | VERIFIED | Schedules, due dates, overdue. The reminder job is not part of Docker |
| 10 | Corrective maintenance | VERIFIED | Complete workflow, API test and browser |
| 11 | Tickets and assignments | VERIFIED | Complete workflow, with a photo |
| 12 | Maintenance history | VERIFIED | |
| 13 | Parts and inventory | VERIFIED | A part used in the browser reduced the stock |
| 14 | Stock ledger | VERIFIED | Stock equals the sum of its movements in the demo data |
| 15 | Suppliers and service companies | VERIFIED | |
| 16 | Contracts | VERIFIED | Five states in the demo data. The clause texts need a legal review |
| 17 | Risk | VERIFIED | |
| 18 | Quality assurance | VERIFIED | |
| 19 | Calibration | VERIFIED | A type of quality record with a follow-up date, not a module of its own |
| 20 | Analytics and dashboards | VERIFIED | |
| 21 | Import and export | VERIFIED | **Import page is new**: file with an error refused, corrected file imported. Export: PDF and Excel reports (API tests) |
| 22 | Audit log | VERIFIED | **Page is new**. In Docker the database itself does not protect the log (see Security) |
| 23 | AI Copilot | NOT VERIFIED | Automated tests pass. The AI container has never been started, so live answers, citations and response time in Docker are unknown |
| - | Mobile app | NOT VERIFIED | Not tested in this round. Last recorded result: 331 tests on 26 December |

## Completed work

| Problem found | Change |
|---|---|
| A new installation could not record maintenance: the web app had no way to add a maintenance type | Page **Catalog** (`/admin/catalog`) |
| A new installation could not add a device: no way to add a category, manufacturer or model | Same page, for administrators and engineers |
| Import had no page | Page **Data import** (`/admin/import`) |
| The audit log had no page | Page **Audit log** (`/admin/audit`), administrators only, read-only |
| A contract cannot be signed without the hospital's address, which could not be entered | Edit button for the hospital in Organization administration |
| `test_contracts_api` failed at random: it searched for "777", which can be part of a random id | The test looks for a value no id can contain |
| Two moderate advisories in web development packages | Lock file updated: minimatch, brace-expansion, nonrecursive-glob-match |
| No demonstration dataset with the agreed counts | `scripts.demo.seed_graduation`, `scripts.demo.validate_graduation` |
| No single test of the complete workflow | `backend/tests/test_end_to_end_workflow.py` |
| Backup only as loose commands | `deploy/backup.ps1`, `deploy/check-backup.ps1`: run on 31 December, see Tests |

No backend application code, no migration and no permission was changed.

## Tests

All database tests ran on temporary PostgreSQL 17 servers, never on the Docker database or a protected database.

| Suite | Result |
|---|---|
| Web: type check, lint, build | without errors |
| Web: tests | 97 passed, 0 failed |
| Backend with PostgreSQL 17, every test file | 2,238 passed, 0 failed, 12 skipped (Docker parts deferred by owner decision of 8 December). Outside the sign-in and password tests a faster password hash was used to save time |
| Backend without a database (before the new tests were added) | 1,459 passed, 766 skipped (they need PostgreSQL) |
| AI service | 3,487 passed, 23 skipped |
| Database seeds and their validation suites | passed, also when run twice |
| Browser: new installation, from an empty catalog to a closed ticket | 38 checkpoints passed |
| Browser: every page, four roles, two languages, 1440 and 390 px | 332 page views: no console error, no failed request, no horizontal overflow |
| Graduation dataset | all counts and 13 consistency rules hold; a second run is refused |
| Docker backup, restored into a throwaway container | 35 tables with equal row counts; archived files identical to the volumes. The installation was nearly empty, with no uploaded file yet |

**Not run:** the AI container and live answers; a real restore into an installation; files after a container is recreated; the
mobile app; a real phone; the new pages signed in on Docker.

In the 38-checkpoint run, one part and its stock were prepared through the API; everything else went through the forms.

## Security review (local use)

| Topic | Result |
|---|---|
| Passwords and sessions | Argon2id hashes; JWT of 8 hours; sign-out ends the token on the server until the backend restarts |
| Authorization and tenant isolation | Checked on the server on every request; another hospital's ticket answers 404; no token answers 401 |
| Network | Published on 127.0.0.1 only: backend 18000, web 13000. The database is not published |
| Containers | Backend and web: not root, read-only file system, no capabilities |
| API documentation | Off in Docker (`/docs`, `/openapi.json` answer 404) |
| CORS | A foreign origin is not allowed |
| Browser | Content security policy, `nosniff`, no framing |
| Uploads | Type, content and size are checked; files are served only through the API |
| Secrets | No secret file is tracked by Git |

Open points:

1. **The backend connects to the Docker database as its superuser.** The API never changes the audit log or the stock
   ledger, but the database would allow it. `backend/scripts/setup_db_roles.py` creates a restricted role; it is not used in Docker.
2. **No limit on sign-in attempts** and **no TLS**: acceptable only on 127.0.0.1.
3. Known advisories: `pillow` 13.0.0 (CVE-2026-137940, no fixed version listed), `pypdf` 6.21.4 in the AI service
   (CVE-2026-150312, fixed in 7.2.0, a major version that needs its own test) and `pytest` 8.4.2 (tests only).

## Other known limitations

- Fonts come from Google Fonts. Without internet the pages work with substitute fonts.
- A maintenance type cannot be renamed or deleted.
- In the English interface, names of people, places, contracts and companies stay as they were entered.
- The AI service cannot look up maintenance contracts, and its Arabic answers are always marked `REVIEW_REQUIRED`.
- AI access to hospital data is off (`AI_DATA_CALLBACKS_ENABLED=false`).

## Waiting for the owner's approval

1. Load the graduation dataset into the Docker database.
2. Start the AI service, after checking the free memory.
