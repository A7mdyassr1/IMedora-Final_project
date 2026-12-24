# Mobile and web clients — integration status and next steps

Checked 2026-11-27 on `integration/ai-backend-b9`. Nothing in `mobile/` or `frontend/` was changed: there is no
Flutter/Dart SDK on the integration machine, so no client change could be compiled or tested.

## Current state (verified in the code)

| Area | State |
|---|---|
| Web frontend (`frontend/`) | **Empty scaffold**: folders with `.gitkeep`, `package.json` scripts are `echo TODO`; no framework chosen. Nothing to integrate. |
| Mobile app (`mobile/`, Flutter) | Complete UI on **mock repositories** (`AppConfig.useMock = true`; `lib/main.dart` builds `Mock*Repository` / `MockAiAssistantService`). |
| HTTP client | **None**: `pubspec.yaml` has no `http` or `dio` dependency; `lib/core/network/` is empty. |
| Token storage | Ready: `SecureTokenStorage` (flutter_secure_storage), stores only the token. |
| Errors | Ready: `Failure` / `NetworkFailure`, already handled by the screens (retry views). |
| AI chat UI | Ready: loading ("Thinking..."), error + "Try again", follow-up chips; answers rendered as plain `Text` (no HTML, markdown or links are interpreted — safe). |
| Arabic / RTL | **Not present**: no `flutter_localizations`, no `intl`, no ARB files; all strings are English literals. |

The API contract the app must follow is `docs/api/mobile-contract.md` (every repository method → endpoint, field
mapping, error mapping). The backend side of it is implemented and tested.

## Recommended order (each step: implement, `flutter analyze`, `flutter test`, then commit)

1. **API client** (`lib/core/network/api_client.dart`): add the `http` package (`flutter pub add http`, commit the
   updated `pubspec.lock`). Base URL `AppConfig.apiBaseUrl` + `/api/v1`; `Authorization: Bearer` from
   `TokenStorage`; timeouts (connect 10 s, AI chat 35 s — the backend waits up to 30 s for the AI); map errors
   exactly as `mobile-contract.md` §2 (`503` and no response → `NetworkFailure`; other codes → `Failure(message)`
   with the server's `error.message`); on `401` clear the token and return to the login screen. Never log the token,
   request or response bodies.
2. **`HttpAuthRepository`**: `POST /auth/login` (`identifier` = email), `GET /auth/me` for `restoreSession`,
   `POST /auth/forgot-password`. `departmentName` may be null (contract §4.1).
3. **`BackendAiAssistantService`** (`POST /ai/chat`): `question`, `device_id` from `AiRequest.deviceId`,
   `history` as `{"role": "user"|"assistant", "text"}` without the new question, oldest dropped beyond 20 messages,
   question ≤ 2,000 characters checked before sending. Map `text` and `follow_ups`; **extend `AiReply` with
   `sourceType` and `dataAvailable`** and show a small "general information — no hospital records used" note when
   `data_available` is false (contract §4.5). Keep rendering answers as plain text.
4. **Wiring**: choose repositories in `main.dart` from a build flag
   (`--dart-define=USE_MOCK=false`, default true), so demos keep working offline.
5. Devices (`GET /devices/qr/{qr}`, `/devices/{id}`), tickets (+ photo upload, Bearer header on images),
   notifications — per the contract table.
6. **Arabic**: add `flutter_localizations` + `intl`, move the English literals to ARB files, add `ar` with RTL. This
   touches every screen; plan it as its own change with a native Arabic reviewer. Chat bubbles need
   `TextDirection` per message (answers may mix Arabic and English device names). Whether the assistant answers in
   Arabic end to end has not been verified with a real LLM yet.

## End-to-end check once steps 1–4 exist

Backend + AI running (`docs/deployment/README.md`), app built with `--dart-define=API_BASE_URL=… USE_MOCK=false`:
sign in as a technician, open a device, "Ask AI" about its last maintenance → the answer cites real records
(`data_available: true`); sign in as a department user → general answer, no hospital records.
