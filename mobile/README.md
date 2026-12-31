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
- For the real backend: the IMedora backend of this repository running (see
  "Run locally" in the root `README.md`), reachable from the phone or emulator.

## Run

```bash
cd mobile
flutter pub get

# Real backend on the Android emulator (default; host machine = 10.0.2.2).
flutter run

# Demo mode: mock data, no backend needed. Must be asked for explicitly,
# and works in debug builds only.
flutter run --dart-define=USE_MOCK=true

# Real backend from a phone on the same Wi-Fi as the PC.
flutter run --dart-define=API_BASE_URL=http://192.168.1.10:8000/api/v1

# Real backend from a phone connected by USB (first: adb reverse tcp:8000 tcp:8000).
flutter run --dart-define=API_BASE_URL=http://127.0.0.1:8000/api/v1

# The Docker installation, phone connected by USB (first: adb reverse tcp:13000 tcp:13000).
flutter build apk --debug --target-platform android-arm64 --dart-define=API_BASE_URL=http://127.0.0.1:13000/api/v1
adb install build/app/outputs/flutter-apk/app-debug.apk

# Real backend, but the demo AI assistant (while /ai/chat answers 503).
# Debug builds only.
flutter run --dart-define=AI_MOCK=true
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
| `USE_MOCK` | `false` | `false`: everything goes through the REST API. `true`: demo data (debug builds only) |
| `API_BASE_URL` | `http://10.0.2.2:8000/api/v1` | Base URL **including `/api/v1`**. Emulator `10.0.2.2`; phone `http://<pc-ip>:8000/api/v1`; staging / production `https://<server>/api/v1` |
| `AI_MOCK` | `false` | `true` keeps the demo AI assistant even with `USE_MOCK=false` (debug builds only) |

- **Profile and release builds fail closed.** At startup
  `AppConfig.problems()` is checked before anything else is created. A
  profile or release build does not start when it has `USE_MOCK=true`,
  `AI_MOCK=true`, no `API_BASE_URL` (the emulator default), or a
  non-`https://` `API_BASE_URL`. It shows a "cannot start" screen that
  lists the problems. No sign-in screen, demo account or demo data is ever
  created.
- In every build `API_BASE_URL` must be an absolute `http(s)://` URL. Its
  host must be a host name or IP address, and it must have no query,
  fragment, user name or password. An unedited `<server>` placeholder is
  refused.
- Plain `http://` and demo mode are for **debug builds only**. The network
  permission for HTTP is in `android/app/src/debug/AndroidManifest.xml`.
- **No secrets in dart-defines.** They are compiled into the app and can be
  read from it. The app needs none: it holds no AI or provider key, and the
  backend issues the session token at sign-in.
- Timeouts: connect 10 s, requests 30 s, uploads 60 s, AI 90 s.
- Startup: the first screen is drawn at once, and the stored session is
  checked in the background. That check is one `GET /auth/me` attempt, with
  no retries, limited to 8 s, and 10 s in all. Until it ends only a start
  screen is shown. Then Home opens (valid session) or the sign-in screen
  (no session; an invalid token is deleted). If the server cannot be
  reached or is too slow, the sign-in screen offers "Try again" and the
  token is kept.
- The session token is kept only in `flutter_secure_storage`. Tokens,
  passwords and AI questions / answers are never logged.

### Environments

Each environment is one define file passed with `--dart-define-from-file`.
The real files stay out of Git: `env/*.json` is ignored, and only the
`env/*.example.json` templates are tracked. Those templates contain
placeholders only.

```bash
cp env/staging.example.json env/staging.json   # then edit API_BASE_URL
flutter build apk --release --dart-define-from-file=env/staging.json
```

| Environment | Template | Build | `API_BASE_URL` | `USE_MOCK` / `AI_MOCK` |
|---|---|---|---|---|
| Local development | `env/dev.example.json` | debug | `http://10.0.2.2:8000/api/v1` (emulator) or `http://<pc-ip>:8000/api/v1` | `false` (or `true` for a demo) |
| Staging | `env/staging.example.json` | profile / release | `https://<staging-server>/api/v1` | `false` (enforced) |
| Production | `env/production.example.json` | release | `https://<production-server>/api/v1` | `false` (enforced) |

An unedited template still holds `<...>` and is refused at startup.

## Test

```bash
flutter analyze
flutter test
```

339 tests: API repositories against JSON shaped like the backend's responses
(`package:http/testing`), mock workflows per role, widget tests for role-based
navigation and ticket actions, and a smoke test that opens every screen for
every role at normal and 200 % text size and checks the accessibility
guidelines (touch targets, labels, contrast).

## Build

```bash
# Android APK against a production backend (HTTPS is required; without
# API_BASE_URL the release app refuses to start).
flutter build apk --release \
  --dart-define=API_BASE_URL=https://<server>/api/v1

# Android App Bundle for the Play Store.
flutter build appbundle --release \
  --dart-define=API_BASE_URL=https://<server>/api/v1
```

### Release APK

Three things are the owner's: the HTTPS address, the final `applicationId` (now
`com.example.imedora_final_project_main` in `android/app/build.gradle.kts`; it
cannot change after the first published version) and the signing key.

1. Create the key once and keep a copy in a safe place. Without it no update
   of an installed app is possible. `keytool` asks for the passwords:

   ```bash
   keytool -genkeypair -v -keystore D:/keys/imedora.jks -alias imedora -keyalg RSA -keysize 4096 -validity 10000
   ```
2. Write `android/key.properties` (git-ignored, never share it):

   ```properties
   storeFile=D:/keys/imedora.jks
   storePassword=...
   keyAlias=imedora
   keyPassword=...
   ```
3. Build as above, then check the signer: `apksigner verify --print-certs app-release.apk`.

Without `key.properties` a release build is signed with the debug key: for
trying only. There is no iOS project yet.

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
