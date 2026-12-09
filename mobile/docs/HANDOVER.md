# IMedora Mobile: final handover (Checkpoint 5)

Branch `feature/mobile-api-integration`. Backend contract: branch
`feature/backend-final-jana` at `8193616` (read from source). Setup, run,
build and configuration are in the [README](../README.md).

**Status in one line:** every mobile feature of the approved prompt (revision
2) is implemented on the real API and covered by 254 automated tests, but
**no run against a live backend has been done yet**. That run is the
first thing to do (section 6).

## 1. Functionality per role

Navigation follows the backend role (`GET /auth/me` `role`), never a local
setting. Screens a role may not use are not reachable from its UI; when
deep-linked, the server's 403 / 404 is shown.

### All roles
- Sign in, stay signed in (token in `flutter_secure_storage`), sign out. A 401
  on any call (expired token, password changed elsewhere, deactivated user,
  organization or hospital) ends the session with "Your session has ended".
- Forgot password (the administrator is asked to reset it; no e-mail exists).
- Profile: picture (camera / gallery / remove; JPEG, resized under 2 MB),
  change password (10–128 characters; signs out everywhere), theme,
  notification settings.
- Notifications: paged list, unread badge from the server's `unread_count`,
  mark one / all read, every type incl. `maintenance_due`, `qa_due`,
  `risk_level_changed`, `password_reset_requested` (unknown types are shown
  with a generic icon). No push exists (§7): refreshed when opened, when the
  app returns to the foreground, and every 60 s in the foreground.
- QR scan → device (both response shapes: full device, or the limited view a
  clinical user gets for another department's device).
- Report a problem with up to 3 photos. `POST /tickets` is sent once, then
  photos upload one by one with per-photo retry.
- **Unsent forms are kept** (problem report; work record without its parts)
  encrypted on the device, per user, until sent or discarded.
- AI assistant (`POST /ai/chat`): 90 s timeout, "assistant unavailable"
  state on 503 / 502, waits `Retry-After` on 429, shows how far to trust an
  answer (general knowledge / data not available / not verified).

### Clinical staff (`department_user`)
Home, Scan, Tickets (my reported tickets), AI, Profile. Device details and
device tickets, ticket details with timeline and photos, cancel their own
open, unassigned ticket.

### Technician (`technician`)
Home (assigned work, queue preview, due work), Scan, Tickets (queue, assigned
to me, reported by me), Devices, Profile.
- Take / leave a ticket; start, waiting for parts, resolve (resolve needs a
  linked work record: `maintenance_record_required` is explained).
- Record work: maintenance type, ticket or schedule link, date, spare parts
  from stock (`insufficient_stock`, `part_not_stocked` explained), documents
  (photos). Add parts to their own records.
- Due maintenance and due QA lists; device technical file read-only
  (schedules, risk, QA, documents, history).
- Cancel a ticket they reported while it is open and unassigned.

### Biomedical engineer and administrator
Everything a technician has, plus:
- Triage tab (status / priority filters, search) and "Needs triage" on Home.
- Assign / unassign any technician or engineer (staff list sorted by
  workload), change priority, cancel, close, reopen.
- Correct a work record (description, date) and its part lines (quantity,
  remove; stock moves both ways).
- Device status (not "decommissioned", which is web-only), device documents
  (photo upload, delete; 20 max).
- New QA check and its result, new risk assessment and correction.

## 2. Not supported, by design

- **Not in the backend (§7):** push notifications, refresh tokens, e-mail,
  editing one's own name or e-mail, account deletion, offline sync,
  contracts, units, calendar endpoint, labour / time spent, signatures,
  barcode scanning of parts (parts are searched by name or number).
- **Web-only (§5.4):** users, hospitals / departments / locations, catalog,
  device creation and decommissioning, imports, reports, audit logs.
- **No offline writes or queues.** The optional read-only offline cache of
  §10 was not built: without network, screens show the error state with
  "Try again".

## 3. Known limitations and open decisions

| # | Limitation | What is needed |
|---|---|---|
| L1 | No run against a live backend yet; all API tests use JSON shaped like the backend source at `8193616` | Run section 6 on a local backend; replace fixtures with captured responses |
| L2 | `POST /ai/chat` answers 503 / 502 until the backend ↔ AI-service link is fixed (§8) | Backend and AI owners. Meanwhile `AI_MOCK=true` for demos |
| L3 | Record and device documents are photos only (no PDF) | Team approval to add the `file_picker` package |
| L4 | Release identity: `applicationId` is `com.example.imedora_final_project_main`, release builds use the debug signing key | Team decides the id and creates a release keystore |
| L5 | No iOS project | Create with `flutter create --platforms=ios .` and configure camera / photo permissions |
| L6 | `maintenance_due` / `qa_due` notifications appear only when the backend's reminders job runs | Backend deployment |
| L7 | A work-record draft does not keep spare parts (stock changes; they are picked again) | None (by design) |
| L8 | Drafts stay on the device after sign-out (encrypted, per user, never shown to another user) | Decide if sign-out should delete them |
| L9 | Done: the Android launcher icon is the IMedora logo (see §3b). iOS has no icon until the iOS project exists (L5) | Add the iOS icon set from `docs/brand/launcher/launcher_legacy.png` when L5 is done |
| L10 | Messages written by the backend (`error.message`, field errors, notification texts, AI answers) stay in the language the backend sends (English) | Backend localisation, if wanted |
| L11 | Inter / Cairo are downloaded by `google_fonts` on first use and cached; until then (or offline on first start) the system font is shown. The package adds about 8 MB per CPU type to the APK | Bundle the font files as assets if the team prefers offline fonts |
| L12 | "Pending inspection" from the design system has no backend device status (`active`, `under_maintenance`, `out_of_service`, `decommissioned`); its color token exists for later | Backend decision |

## 3b. Design system v1.0 and Arabic

- **Tokens** in `lib/core/theme/app_tokens.dart` (`AppColors`, `AppDarkColors`, `AppSemantic`, `StatusColors`, `AppSpacing`, `AppRadius`, `AppSizes`, `AppTypeScale`, `AppDurations`, `AppShadows`); `AppTheme` builds the light and dark `ThemeData` only from them (ColorScheme, TextTheme, inputs, all buttons, cards, dialogs, bottom sheets, app bar, navigation, chips, snack bars...). Screens use the tokens instead of raw numbers and colors.
- **Contrast (§14):** white text on `color.primary` #149978 is 3.6:1, below WCAG AA. Filled buttons and teal text use `color.primaryHover` #0E7560 (5.6:1); #149978 stays for icons, focus rings and indicators. Secondary text and placeholders use #5B6B80 (`textSecondaryAccessible`, 5.0–5.4:1) because #64748B is 4.45:1 on the off-white background and #94A3B8 is 2.6:1.
- **Status badges** (`StatusBadge`) always show an icon and a text, colors from `StatusColors` / `AppSemantic`.
- **Languages:** English and Arabic (`lib/l10n/app_en.arb`, `app_ar.arb`, about 440 texts, generated `AppLocalizations`). Profile → Language: phone language, English or العربية; saved on the device. Arabic switches the whole app to right to left and the Cairo font; English uses Inter. Dates and numbers stay numeric (2026-10-02), the same in both languages. Status / role labels come from `lib/l10n/labels.dart`; the English domain labels are unchanged because the problem category is sent to the backend inside the ticket description.
- **Logo:** from the designer's Illustrator file (shapes unchanged; its CMYK teal / pink shown as Brand Teal #198478 / Brand Pink #CA6E80). Full logo on the sign-in screen, icon above the version in Profile (`BrandLogo`, `assets/brand/` at 1x / 2x / 3x). SVG sources and a 1024 px icon in `docs/brand/`.
- **Launcher icon (Android):** the logo on white. Android 8+ uses an adaptive icon (`res/mipmap-anydpi-v26/ic_launcher.xml`: white background, logo foreground inside the safe zone, and a one-colour version for Android 13 themed icons); older Android uses `mipmap-*/ic_launcher.png`. The 1024 px sources are in `docs/brand/launcher/`; the PNGs in `res/` are those sources resized to each density (48 dp legacy, 108 dp adaptive layers).

## 4. Contract notes (no backend change was made)

| # | Finding | Status |
|---|---|---|
| M1 | Old README expected `GET /devices/{qr}`; backend is `/devices/qr/{qr}` | Fixed in the app |
| M2 | Base URL lacked `/api/v1` | Fixed (`API_BASE_URL` includes it) |
| M3 | `department_name` is nullable in the API | Fixed (`AuthUser.departmentName` nullable) |
| M4 | `file_url` / `avatar_url` are relative paths that need the Bearer header | Fixed (`AuthenticatedImage`, `ApiClient.resolveUrl`) |
| M5 | Branch `integration/ai-backend-b9` adds an optional `verification` object to the AI reply | Parsed when present (`REVIEW_REQUIRED` → "not verified" note); older replies still work. Confirm with the AI team before merging that branch |
| — | Backend source vs prompt §3–§6 | No contradiction found; to be confirmed against live `/openapi.json` |

## 5. Test results

`flutter analyze`: no issues. `flutter test`: **263 passed, 0 failed**.

| Area | Files |
|---|---|
| API client and errors (401, 403 incl. `department_required`, 404, 409 codes, 413, 415, 422, 429 + `Retry-After`, 503, timeouts, GET-only retries) | `test/core/api_client_test.dart`, `test/data/*` |
| Repositories per checkpoint | `api_auth_repository_test`, `api_device_repository_test`, `api_ticket_repository_test`, `api_staff_repositories_test`, `api_engineer_repositories_test`, `api_checkpoint4_test` |
| Role workflows on the mocks, incl. refusals and two users on one ticket | `staff_workflow_mock_test`, `quality_device_mock_test`, `ticket_cancel_upload_test` |
| Role-based navigation and ticket action visibility | `role_navigation_test`, `ticket_actions_test`, `ticket_actions_widget_test`, `technical_file_widget_test` |
| Every screen for every role, at 100 % and 200 % text, in English and Arabic (right to left), light and dark, with touch-target / label / contrast guidelines | `screens_smoke_test` |
| Translations complete (every English text has Arabic, same placeholders), message translation, language setting | `l10n_test` |
| Notifications (paging, unread, polling), AI states, profile (avatar, password), drafts | `notifications_test`, `ai_assistant_test`, `profile_screen_test`, `drafts_test` |

## 6. Live integration checklist (to run first)

Prepare on the backend (as admin): one account per role in the same hospital
(plus a `department_user` of another department and one without a
department), a maintenance type, a stocked part and a preventive schedule.
Run the app with `--dart-define=USE_MOCK=false` and check:

1. **Auth:** wrong password; sign in per role (correct tabs); restart keeps the
   session; change password → signed out on every device; deactivate a
   user while signed in → next action signs out.
2. **Clinical:** scan own and other-department devices (limited view); report
   with 3 photos (4th refused); cancel own open ticket; no Devices tab, no
   technical routes.
3. **Technician:** take → start → record work with parts → resolve; resolve
   without a record (409); part with too little stock (409); cancel own open
   ticket (200) and someone else's (403); due lists; technical file
   read-only.
4. **Engineer / admin:** triage filters; assign a technician; priority; close
   a resolved ticket and reopen; correct a record and a part line; device
   status; QA check + result; risk assessment; device document upload and
   delete.
5. **Two users:** engineer cancels while the technician has the ticket open →
   the technician's next action shows the server message and reloads.
6. **Cross-cutting:** notifications arrive for each step and the badge
   matches the web; avatar upload / remove; AI shows "unavailable" (or
   answers once the AI link works); airplane mode on each screen; a 413
   with a large file.

Report any difference as a contract mismatch (endpoint, request, response,
expected, impact, proposed resolution); never work around it by changing
the backend.

## 7. Engineering rules kept

- One `ApiClient`; only GETs are retried (max 2, on network errors, 503 and
  504). Ticket creation, work records, part lines, assignments, status
  changes and uploads are never retried automatically, and their buttons
  are disabled while a request runs.
- After every write the returned object is used; on 403 / 404 / 409 the
  screen shows the server's message and reloads.
- Mock and API implementations share the same interfaces; `main.dart` is the
  only place that chooses between them.
- No tokens, passwords, or AI questions / answers are logged anywhere.
