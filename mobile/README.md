# IMedora Mobile (Flutter)

Mobile app of IMedora, the hospital medical-device maintenance system. One app,
four roles: the navigation and the actions follow the role returned by the
backend (`GET /auth/me`).

| Role | What they do in the app |
|---|---|
| Clinical staff (`department_user`) | Scan a device QR code, see the device, report a problem with photos, follow their tickets, notifications, AI assistant |
| Technician (`technician`) | Ticket queue and assigned tickets, take / leave, start / resolve, record maintenance work with spare parts, due maintenance and QA, device technical file (read-only) |
| Biomedical engineer / Admin | Everything a technician does, plus triage, assigning staff, priority, close / reopen, corrections of records and part lines, device status, QA checks and results, risk assessments, device documents |

The full handover (features per role, limits, tests, contract notes) is in
[docs/HANDOVER.md](docs/HANDOVER.md).

## Requirements

- Flutter 3.47 or newer (Dart `^3.13.4`), Android SDK with `minSdk` 23+.
- For the real backend: the IMedora backend running (branch
  `feature/backend-final-jana`), reachable from the phone or emulator.

## Run

```bash
cd mobile
flutter pub get

# Demo mode (default): mock data, no backend needed.
flutter run

# Real backend on the Android emulator (host machine = 10.0.2.2).
flutter run --dart-define=USE_MOCK=false

# Real backend from a phone on the same Wi-Fi as the PC.
flutter run --dart-define=USE_MOCK=false \
  --dart-define=API_BASE_URL=http://192.168.1.10:8000/api/v1

# Real backend, but the demo AI assistant (while /ai/chat answers 503).
flutter run --dart-define=USE_MOCK=false --dart-define=AI_MOCK=true
```

### Demo accounts (demo mode only)

Password for all: `Demo123!`

| Account | Role |
|---|---|
| `demo@imedora.local` (or `demo`) | Clinical staff (ICU) |
| `tech@imedora.local` | Technician |
| `engineer@imedora.local` | Biomedical engineer |
| `admin@imedora.local` | Administrator |

Demo QR codes (type them in the Scan screen): `IMEDORA-DEV-001`,
`IMEDORA-DEV-002`, `IMEDORA-DEV-003` (or `QR-CMC-DEV-001`...).
In the AI chat, `test error` shows the error state.

On the real backend, accounts are created by an administrator
(`POST /users` or the backend's `scripts/create_user.py`).

## Configuration

All settings are compile-time `--dart-define` values (`lib/core/constants/app_config.dart`).

| Setting | Default | Meaning |
|---|---|---|
| `USE_MOCK` | `true` | `true`: demo data. `false`: everything goes through the REST API |
| `API_BASE_URL` | `http://10.0.2.2:8000/api/v1` | Base URL **including `/api/v1`**. Emulator `10.0.2.2`; phone `http://<pc-ip>:8000/api/v1`; production `https://<server>/api/v1` |
| `AI_MOCK` | `false` | `true` keeps the demo AI assistant even with `USE_MOCK=false` |

- Plain `http://` is allowed in **debug builds only**
  (`android/app/src/debug/AndroidManifest.xml`). Release builds are HTTPS only.
- Timeouts: connect 10 s, requests 30 s, uploads 60 s, AI 90 s.
- The session token is kept only in `flutter_secure_storage`. Tokens,
  passwords and AI questions / answers are never logged.

## Test

```bash
flutter analyze
flutter test
```

254 tests: API repositories against JSON shaped like the backend's responses
(`package:http/testing`), mock workflows per role, widget tests for role-based
navigation and ticket actions, and a smoke test that opens every screen for
every role at normal and 200 % text size and checks the accessibility
guidelines (touch targets, labels, contrast).

## Build

```bash
# Android APK against a production backend (HTTPS).
flutter build apk --release --dart-define=USE_MOCK=false \
  --dart-define=API_BASE_URL=https://<server>/api/v1

# Android App Bundle for the Play Store.
flutter build appbundle --release --dart-define=USE_MOCK=false \
  --dart-define=API_BASE_URL=https://<server>/api/v1
```

Before a store release (team decisions, not done yet): set the final
`applicationId` (now `com.example.imedora_final_project_main` in
`android/app/build.gradle.kts`) and a release signing key (release builds
are signed with the debug key for now). There is no iOS project yet.

### Android build notes

- `minSdk` must be 23+ (flutter_secure_storage); install the NDK through
  Android Studio's SDK Manager.
- Keep the project and the Pub cache on the SAME drive, or set
  `kotlin.incremental=false` in `android/gradle.properties` (Kotlin cannot
  compute relative paths across drives).
- Free several GB of disk space before the first build.

## Structure

```
lib/
  main.dart            composition root: the ONLY place choosing Mock vs API
  app.dart             providers, theme, router, app lifecycle hooks
  core/
    auth/              roles
    constants/         AppConfig (dart-defines, timeouts)
    errors/            Failure types (401, 403, 404, 409, 422, 429, network)
    network/           ApiClient (Bearer, JSON, error envelope, GET retries)
    routing/           go_router, role-based navigation and guards
    storage/           secure token storage, unsent-form drafts
    theme/             design tokens (app_tokens.dart) and light / dark themes
    utils/, widgets/
  l10n/                English / Arabic texts (app_en.arb, app_ar.arb) and labels
  features/<name>/
    domain/            entities + abstract repositories
    data/              Api* (backend) and Mock* (demo / tests) implementations
    presentation/      screens, widgets, controllers (Provider / ChangeNotifier)
```

Features: auth, home, devices, qr_scanner, tickets (report, details,
workflow, triage), maintenance (record work, due work, technical file),
inventory (part picker), quality (QA, risk), notifications, ai_assistant,
profile (settings, avatar, password).

## Design and languages

Colors, spacing, radii, sizes and type scale come from
`lib/core/theme/app_tokens.dart` (IMedora Design System v1.0); do not put
raw colors or sizes in screens. Texts live in `lib/l10n/app_en.arb` and
`lib/l10n/app_ar.arb`: add every new text to both files, then
`flutter gen-l10n` (any build also regenerates `lib/l10n/gen/`). Use them
with `context.l10n.<key>`. The user picks the language in Profile.
