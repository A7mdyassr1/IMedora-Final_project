# IMedora Mobile: pre-implementation audit (Checkpoint 0)

Date: 2026-12-08. Read-only audit: no project file was changed, and no branch was switched, committed or pushed. The only repository action was `git fetch`, which updates remote-tracking refs and leaves the working tree as it was. Code was read from a `git archive` export of the latest remote branch, made into a temporary folder outside the repository.

---

## 1. Repository snapshot

| Item | Value |
|---|---|
| Repository | `https://github.com/A7mdyassr1/IMedora-Final_project` (monorepo: `ai/`, `backend/`, `database/`, `docs/`, `frontend/`, `mobile/`, `tests/`) |
| Local clone | `D:\IMedora-Final_project-main` |
| Local checkout | branch `main` at `a4cfae3` ("ai phase", 2026-10-04). **Behind `origin/main`** (`7d6d233`). Its `mobile/` is an **older Flutter scaffold** (141 files differ from the current mobile code) |
| Local working tree | 7 modified, uncommitted files, all generated desktop plugin registrants (`mobile/{linux,macos,windows}/flutter/generated_plugin*`). Left untouched |
| Mobile development branch | `origin/feature/mobile-app` at `ddc217f` (merge of main, 2026-10-04) |
| Last mobile code commit | `b3abe16` "Add Flutter mobile app MVP (mock data)", 2026-10-04, by `rs2492004-ux` |
| Mobile code on other branches | `mobile/` is **byte-identical** on `origin/main`, `origin/feature/mobile-app` and `origin/feature/backend-final-jana` (`8193616`, 2026-12-06). **No mobile commits have been made since 2026-10-04** on any branch |
| Authoritative backend | `origin/feature/backend-final-jana` @ `8193616`: the same commit the approved prompt cites |
| Toolchain | Flutter 3.47.5 (local), Dart SDK constraint `^3.13.4` |
| Baseline (run on the exported copy) | `flutter analyze`: **No issues found**. `flutter test`: **47/47 passed** |
| Live `/openapi.json` | **Not fetched.** No backend is running and Python is not installed on this machine. Instead, the routes were checked against the backend source at `8193616` (§5). |

Other refs: `refs/agents/*` checkpoint refs from 2026-10-03 (old agent sessions). Their content was later committed as `b3abe16`, so they hold no newer work.

---

## 2. Completed work inventory (preserve, don't rebuild)

| Area | What exists and works (on mocks) | Files |
|---|---|---|
| Architecture | Feature folders `domain/data/presentation`, abstract repositories, `Mock*` implementations, a single composition root, Provider + ChangeNotifier, go_router | `lib/main.dart`, `lib/app.dart`, `lib/features/*` |
| Secure token storage | `TokenStorage` interface + `SecureTokenStorage` (flutter_secure_storage, token only) | `core/storage/token_storage.dart` |
| Auth state | `AuthController` login / restore / logout, loading and error state, router refresh | `features/auth/presentation/auth_controller.dart` |
| Auth guard | go_router redirect: signed out → `/login`, signed in → away from auth pages | `core/routing/app_router.dart` |
| App shell | Responsive bottom bar / NavigationRail. Scan is an action, with 4 shell branches | `core/widgets/main_scaffold.dart` |
| Shared states | `LoadingView`, `ErrorView` (retry), `EmptyView` | `core/widgets/state_views.dart` |
| Login UI | Form, validation, in-flight guard, link to forgot password | `auth/presentation/login_screen.dart` |
| QR scanner | `mobile_scanner` with manual entry, resolves to the device screen | `qr_scanner/presentation/qr_scanner_screen.dart` |
| Device overview | Status, criticality and warranty chips; Report / Ticket history / Ask AI actions | `devices/presentation/device_overview_screen.dart`, `device_badges.dart` |
| Report problem | Device picker, the 6 categories (labels match the backend **exactly**), priority, up to 3 photos (`image_picker`, `maxWidth 1600`, `imageQuality 80`), submit guard, success view | `tickets/presentation/report_problem_screen.dart` |
| My tickets | Shared `TicketsController` (race-safe loads, silent refresh, reset on logout), list, tiles, badges | `tickets/presentation/*` |
| Device tickets | List screen | `device_tickets_screen.dart` |
| Ticket details | Header, timeline (`updates`), photo gallery | `ticket_details_screen.dart` |
| Notifications | `NotificationsController` (optimistic mark read / all, resync on failure), screen, tile that opens the related ticket, Home badge | `notifications/*` |
| AI assistant | Chat screen, `AiChatController` (retry without duplication, new chat, follow-ups, device context) | `ai_assistant/*` |
| Profile & settings | User info, role label, theme, local notification switches, logout with confirmation | `profile/*` |
| Tests | 10 files, 47 tests: mocks, controllers, settings, profile widget, app smoke test | `test/*` |

The mock repositories (`Mock*`, `LocalSettingsRepository`) stay for tests and demo mode.

---

## 3. Partial work and needed corrections (smallest change)

| # | Issue (verified in code) | Contract | Minimum change |
|---|---|---|---|
| P1 | `AppConfig.apiBaseUrl` default `http://10.0.2.2:8000` (no `/api/v1`); `useMock` is a `const true` that cannot be switched | §3.1, §10 | Default `…:8000/api/v1`; `USE_MOCK` via `bool.fromEnvironment`; `main.dart` picks Mock or Api |
| P2 | `AuthUser.departmentName` is non-nullable; `hospitalId`, `organizationId`, `departmentId`, `isActive`, `avatarUrl` and `createdAt` are missing (`hospitalId` is needed for §6.2) | §3.2 | Make `departmentName` nullable, add the fields (named and optional, so the mock and tests keep compiling); the Profile screen hides an empty department |
| P3 | Login field says "email or username"; the mock accepts `demo` | §3.2 (email only) | Change label and validator text only |
| P4 | The forgot-password screen calls nothing and promises "reset instructions have been sent" | §3.2 | Add `AuthRepository.forgotPassword(email)`; show the server's `message`; change the text to "we will ask your administrator…" |
| P5 | `Failure` has only Auth / Network / NotFound. There is no HTTP status, `code` or `details`, and no Forbidden / Conflict / Validation / RateLimited / SessionExpired | §3.4, §10 | Add `ApiFailure(status, code, message, details)` plus subclasses. **Existing subclasses stay**, so screens that catch `Failure` still work |
| P6 | `AuthController.restoreSession` treats any error as "signed out" without clearing the token. A network error at start would show the login screen; there is no mid-session 401 handling | §3.2 | Return to login only on a 401 (clear the token). On a network error keep the token and show a retry. Listen to an `ApiClient` "session ended" signal and call `logout()` |
| P7 | `Device` has no limited-view flag; `criticality` is non-nullable; `hospitalId`, `departmentId`, `serialNumber`, `currentRiskLevel`, `nextMaintenanceDueDate`, `isArchived` and `hospitalName` are missing | §5.1, §5.5 | Add the fields (nullable), `bool isLimited`, nullable criticality. Device overview hides Ticket history, criticality and warranty when limited |
| P8 | `DeviceRepository.listDevices()` returns everything. The report screen's device picker loads the whole list. There is no browse screen | §5.1 | Add `searchDevices({q, filters, page, pageSize})` returning a `Page<Device>`; keep `listDevices()` for the mock and the AI mock |
| P9 | `Ticket` lacks `reportedBy`, `assignees`, `hospitalId`, `updatedAt`, `isDeleted`; `TicketUpdate` lacks `kind` and `actor` | §5.5, §6.2 | Add them as optional fields. `ProblemDescription` stays for the mock; the API maps `category` (the label) directly |
| P10 | `createTicket` sends photos inside one call. With the API, if a photo upload fails after the ticket was created, the screen shows an error and the user can press Submit again, **creating a duplicate ticket** | §10 (never retry `POST /tickets`) | Split into `createTicket` + `uploadTicketPhoto(ticketId, path)`. Once the ticket exists, the screen shows per-photo progress and retry and never posts the ticket again |
| P11 | `_AttachmentImage` loads `http…` without an `Authorization` header, and treats any other value as a local file. The API's `file_url` is `/api/v1/attachments/{id}`, so it would be read as a local path | §5.1 | The API repository makes `file_url` absolute (host + path); the widget passes Bearer headers. The token comes through a small provider, not the screen |
| P12 | Image handling: already downscaled (1600 px, q80). PNGs are not re-encoded to JPEG, and size is not checked before upload | §10 | Keep it. Add a size check before upload and map 413/415 |
| P13 | `NotificationType` lacks `risk_level_changed`, `maintenance_due`, `qa_due`, `password_reset_requested`; `ticketNumber` is missing; the unread count is computed from the loaded page; there is no polling | §5.5, §5.1 | Add the enum values and the field; use the server's `unread_count`; poll every 60 s in the foreground, on resume and on open |
| P14 | `AiReply` lacks `sourceType` and `dataAvailable`; 502 and 503 are not shown as "assistant unavailable" | §8 | Add the optional fields; map `ai_unavailable` and `ai_bad_response` to an unavailable state. The mock stays available through configuration |
| P15 | Home, the shell and the router are clinical-only; there are no role guards | §4, §10 | Make the Home sections and tabs depend on `user.role`; add a role redirect for technical routes |
| P16 | The notification-settings switches mention future push alerts | §7 (no push) | Text change only (they filter in-app notifications, or are labelled as local preferences) |
| P17 | The mobile README lists outdated endpoints (`GET /devices/{qr_identifier}`) and says "Technical features live in the web app" | — | Update the README at Checkpoint 5 |

---

## 4. Missing work inventory

**Foundation (Checkpoint 1):** `http` dependency, `core/network/api_client.dart` (base URL, Bearer header, JSON, error envelope → failures, timeouts 10/30/60/90 s, GET-only retry with backoff, `Retry-After`, session-ended stream), `Page<T>` model, `ApiAuthRepository`, change password (`POST /auth/change-password`, then sign in again), and role-based navigation.

**Clinical and shared (Checkpoint 2):** `ApiDeviceRepository` (QR with both shapes, details, paged search), `ApiTicketRepository` (create, photos, mine, device tickets, details, delete photo), the reporter's **cancel own open ticket**, a devices browse/search screen with infinite scroll, and preserving unsent report drafts.

**Technical staff (Checkpoint 3), nothing exists yet:**
- Repositories: `TicketWorkflowRepository` (queue, assigned, triage list, assign/unassign, status, priority, staff lookup), `MaintenanceRepository` (types, records CRUD, part lines, record documents, schedules due), `InventoryRepository` (inventory, parts; read only), `QualityRepository` (QA due/list/create/result, risk list/create/correct), and `DeviceRepository` extensions (status update, device documents, history, tabs).
- Screens: ticket queue, my assigned, triage, a ticket action bar (§6.2), record-work form with a parts picker, record details and corrections, due maintenance, due QA, device tabs (history / maintenance / schedules / risk / QA / documents), device status sheet, QA form and result, risk form, staff picker.
- A PDF picker for record and device documents needs a **new dependency** (e.g. `file_picker`), which needs team approval. Without it, documents are limited to photos.

**Remaining (Checkpoint 4):** avatar view / upload / remove, password change UI, device history screen, notification polling and the new types, the real AI client and its unavailable state, an offline banner, and accessibility checks.

**Tests:** `MockClient` repository tests with JSON fixtures for every error code, widget tests for role navigation and ticket action visibility (including the technician cancel cases), and integration runs per role.

---

## 5. Backend integration gap analysis

- **Current integration: none.** Every repository is a `Mock*`, and there is no HTTP package or API client.
- **Routes verified in the backend source at `8193616`:** every endpoint listed in prompt §5.1–§5.4 exists with the stated method and path. That covers `/auth/{login,me,me/avatar,change-password,forgot-password}`, `/devices{,/qr/{qr},/{id},/{id}/tickets,/{id}/history,/{id}/attachments,/{id}/maintenance-*,/{id}/qa-records,/{id}/risk-assessments}`, `/tickets{,/mine,/{id},/{id}/status,/{id}/assignments,/{id}/assignments/{user_id},/{id}/attachments}`, `/attachments/{id}`, `/maintenance-types`, `/maintenance-records{,/{id},/{id}/parts,/{id}/parts/{part_id},/{id}/attachments}`, `/maintenance-schedules`, `/inventory`, `/parts`, `/qa-records{,/due,/{id}}`, `/risk-assessments{,/{id}}`, `/staff`, `/notifications{,/{id}/read,/read-all}`, `/ai/chat`.
- Spot checks that match the prompt: `page_size` max 100 (`deps.py`); `assigned_to=me` (`tickets.py`); the reporter cancel rule `open && no assignees` (`ticket_workflow.py`); the devices `sort` set and `q` fields; AI `history` "may end with the new question", which matches what the app sends today.

**Contract mismatch report (initial, from source; a live check is still pending):**

| # | Where | Finding | Impact | Proposed resolution |
|---|---|---|---|---|
| M1 | Mobile README | Expects `GET /devices/{qr_identifier}`; the backend uses `/devices/qr/{qr}` | Docs only | Use `/devices/qr/{qr}` and fix the README |
| M2 | Mobile `AppConfig` | Base URL lacks `/api/v1` | Every call would 404 | P1 |
| M3 | Mobile `AuthUser` | `department_name` is nullable in the API | Parse crash for staff | P2 |
| M4 | Mobile `_AttachmentImage` | `file_url` is a relative path that needs Bearer auth | Photos would not show | P11 |
| — | Backend vs prompt | **No contradiction found in source.** Confirm against live `/openapi.json` at the start of Checkpoint 1 | — | Start the backend (`docker compose up`) and diff the schemas |

**Blocked / backend dependencies (no workaround will be invented):**
1. `POST /ai/chat` answers 503/502 until the backend↔AI link is fixed (prompt §8). Mobile builds the real client plus the unavailable state.
2. A live OpenAPI comparison needs a running backend (Docker or Python), which is not available on this machine right now.
3. Integration runs need one account per role, a maintenance type, a stocked part and a preventive schedule, created by an admin (`POST /users` or `scripts/create_user.py`).
4. `maintenance_due` / `qa_due` notifications only appear when the backend's `reminders` job runs.
5. Push notifications, refresh tokens and offline sync are not supported by the backend (§7): polling only, sign in again when the session ends.

---

## 6. Preservation and change plan

**Preserved unchanged:** the architecture and folder layout, `SecureTokenStorage`, the shared state views, the theme, `MainScaffold` (extended, not replaced), the QR scanner, the AI chat UI and controller, `NotificationsController`, `TicketsController`, `SettingsController` / `LocalSettingsRepository`, every `Mock*` (still used by tests and by `USE_MOCK=true`), and all 47 existing tests (updated only where a model gains a field).

**Modified (minimum):** the config, the composition root, the failures, `AuthController`, the router, the domain models (fields added as optional so mocks keep compiling), the report-problem submit flow, attachment image auth, notification types and badge, the AI reply mapping, Home and the shell per role, and screen text (login, forgot password, notification settings).

**Added:** the network layer, `Api*` repositories behind the existing interfaces, the new interfaces and repositories for technical workflows, the new screens, and tests.

**Deleted:** nothing.

**Order:** checkpoints 1 → 5 as in the approved prompt. Each one starts by re-checking `git fetch` / `git log` for new mobile work.

---

## 7. File impact matrix

Paths are under `mobile/`. N = new, M = modified, D = deleted (none).

| Cp | File | N/M | Why |
|---|---|---|---|
| 1 | `pubspec.yaml` | M | Add `http` (official). `file_picker` waits for approval (Cp3) |
| 1 | `lib/core/constants/app_config.dart` | M | `/api/v1` default, `USE_MOCK` define, timeouts |
| 1 | `lib/core/errors/failures.dart` | M | `ApiFailure` with status, code and details; Forbidden / Conflict / Validation / RateLimited / SessionExpired (existing classes kept) |
| 1 | `lib/core/network/api_client.dart` | N | HTTP, auth header, envelope mapping, retries, session-ended signal |
| 1 | `lib/core/network/page.dart` | N | `Page<T>` for `{items,total,page,page_size}` |
| 1 | `lib/core/network/json_utils.dart` | N | Date and enum parsing helpers |
| 1 | `lib/features/auth/domain/auth_user.dart` | M | Nullable department plus the new fields |
| 1 | `lib/features/auth/domain/auth_repository.dart` | M | `forgotPassword`, `changePassword` |
| 1 | `lib/features/auth/data/api_auth_repository.dart` | N | Real auth |
| 1 | `lib/features/auth/data/mock_auth_repository.dart` | M | Implement the new methods; demo accounts per role for demo mode |
| 1 | `lib/features/auth/presentation/auth_controller.dart` | M | 401 vs network at restore; session-ended → logout |
| 1 | `lib/features/auth/presentation/{login,forgot_password}_screen.dart` | M | Email-only text; real forgot-password call |
| 1 | `lib/core/auth/role.dart` | N | Role enum plus §6.2 permission hints (pure functions, unit-tested) |
| 1 | `lib/core/routing/app_router.dart` | M | Role guards, new routes |
| 1 | `lib/core/widgets/main_scaffold.dart` | M | Destinations per role |
| 1 | `lib/features/home/presentation/home_screen.dart` | M | Sections per role (clinical layout unchanged) |
| 1 | `lib/main.dart` | M | Mock or API by configuration |
| 2 | `lib/features/devices/domain/{device,device_repository}.dart` | M | Limited view, extra fields, paged search |
| 2 | `lib/features/devices/data/api_device_repository.dart` | N | QR (both shapes), details, search |
| 2 | `lib/features/devices/presentation/devices_screen.dart` | N | Browse/search with infinite scroll |
| 2 | `lib/features/devices/presentation/device_overview_screen.dart` | M | Limited view; staff tabs entry |
| 2 | `lib/features/tickets/domain/{ticket,ticket_repository}.dart` | M | People, assignees, timeline kind; `uploadTicketPhoto`, `deleteAttachment`, `cancelTicket` |
| 2 | `lib/features/tickets/data/api_ticket_repository.dart` | N | Real tickets and photos |
| 2 | `lib/features/tickets/data/mock_ticket_repository.dart` | M | New interface methods |
| 2 | `lib/features/tickets/presentation/report_problem_screen.dart` | M | Two-step create + per-photo upload/retry; draft kept |
| 2 | `lib/features/tickets/presentation/ticket_details_screen.dart` | M | Authenticated images, cancel action, reload on 403/409 |
| 2 | `lib/core/widgets/authenticated_image.dart` | N | `Image.network` with the Bearer header |
| 3 | `lib/features/tickets/domain/ticket_workflow_repository.dart` + `data/{api,mock}_ticket_workflow_repository.dart` | N | Queue, assign, status, priority, staff |
| 3 | `lib/features/tickets/presentation/{ticket_queue_screen,triage_screen,ticket_actions_bar,staff_picker_sheet}.dart` + controller | N | Technical ticket workflows |
| 3 | `lib/features/maintenance/{domain,data,presentation}/…` | N | Types, records, parts lines, documents, due schedules, record-work form |
| 3 | `lib/features/inventory/{domain,data,presentation}/…` | N | Inventory and parts picker (read only) |
| 3 | `lib/features/quality/{domain,data,presentation}/…` | N | QA due/list/forms, risk list/forms |
| 3 | `lib/features/devices/presentation/device_tabs/…`, `device_status_sheet.dart`, `device_documents_screen.dart` | N | Staff device tabs, status, documents |
| 4 | `lib/features/notifications/{domain/notification.dart,data/api_notification_repository.dart,presentation/notifications_controller.dart}` | M/N | New types, `unread_count`, polling |
| 4 | `lib/features/ai_assistant/{domain/ai_assistant_service.dart,data/backend_ai_assistant_service.dart,presentation/ai_assistant_screen.dart}` | M/N | Real client, unavailable state |
| 4 | `lib/features/profile/{data/api_profile_repository.dart,presentation/{profile_screen,change_password_screen}.dart}` | N/M | Avatar, password change |
| 4 | `lib/features/devices/presentation/device_history_screen.dart` | N | History with type filter |
| 1–4 | `test/core/api_client_test.dart`, `test/data/*_api_test.dart`, `test/fixtures/*.json`, `test/widgets/role_nav_test.dart`, `test/widgets/ticket_actions_test.dart` | N | Contract and role tests |
| 1–4 | `test/test_fakes.dart`, existing tests | M | Only where interfaces gain methods |
| 5 | `README.md` | M | Roles, setup, configuration, limitations |

---

## 8. Environment and configuration

| Setting | How | Values |
|---|---|---|
| `API_BASE_URL` | `--dart-define` | Emulator `http://10.0.2.2:8000/api/v1`; LAN device `http://<pc-ip>:8000/api/v1`; production `https://<server>/api/v1` (HTTPS only) |
| `USE_MOCK` | `--dart-define` | `true` = demo/mocks, `false` = backend (default `false` once Cp1 is approved) |
| `AI_MOCK` | `--dart-define` | `true` keeps `MockAiAssistantService` for demos while `/ai/chat` is down |
| Android cleartext | `network_security_config` (debug only) | Needed for `http://10.0.2.2` / LAN in debug builds |

---

## 9. Decisions needed from the team before Checkpoint 1

1. **Working branch.** Recommended: a new branch `feature/mobile-api-integration` cut from `origin/feature/mobile-app` (the mobile code is identical everywhere). Your local `D:\` checkout is on an old `main` with 7 uncommitted generated files, so tell me whether to keep or discard them before I switch.
2. **Dependencies:** approve `http` (required). Approve `file_picker` for PDF documents (optional).
3. **Backend for verification:** can the team run the backend (`docker compose up` on `feature/backend-final-jana`) and create one test account per role, so `/openapi.json` can be compared and each role tested?

No implementation will start until this audit is approved.
