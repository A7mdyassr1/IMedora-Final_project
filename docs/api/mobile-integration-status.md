# Mobile and web clients — integration status and next steps

> **Update 2026-12-24:** both clients are now connected to the backend API, including the AI assistant and its
> verification result. Current status: [`../release/RELEASE_CHECKLIST.md`](../release/RELEASE_CHECKLIST.md). The text
> below is the earlier plan and handoff, kept as a record. The request and response rules in it still apply.

Checked 2026-11-27 on `integration/ai-backend-b9`; the AI chat handoff below was added on 2026-12-10 after a local
end-to-end run. Nothing in `mobile/` or `frontend/` was changed: there is no Flutter/Dart SDK on the integration
machine, so no client change could be compiled or tested.

## AI backend handoff (2026-12-10)

**Status: the backend API is ready for local Flutter integration of sign-in and AI chat, with the limitations below.**
**It is not production-ready.** Evidence and open items: [`../release/AI_BACKEND_LOCAL_VALIDATION.md`](../release/AI_BACKEND_LOCAL_VALIDATION.md).

The flow was verified on 2026-12-10 against a real backend, AI service and local model. The setup was:
- one synthetic `department_user` in a test database;
- callbacks for hospital data switched off.

What was verified:
- Login, then `GET /auth/me`.
- English, Arabic and document-grounded questions on `POST /ai/chat` all returned 200 with the documented shape.
- Missing, garbage and tampered tokens returned 401.
- The AI being unreachable, or slower than the backend's deadline, returned 503 `ai_unavailable`.

Contract: [`mobile-contract.md`](mobile-contract.md) §1–§3 and §4.5. The answer is in **`text`**.

### Authentication

1. `POST /api/v1/auth/login` with `{"identifier": "<email>", "password": "<password>"}`.
   - 200 returns `{token, access_token, token_type: "bearer", expires_in, user}`. `expires_in` is in seconds (8 h by default).
   - Use `token`.
   - Wrong email or password returns 401 with the same message in both cases.
2. Store the token only with `SecureTokenStorage`. Send it as `Authorization: Bearer <token>` on every call except login and forgot-password.
3. `GET /api/v1/auth/me` restores a session. 200 returns `user`, the same object the login returns.
4. Any **401** outside login means the session is over: expired, password changed, account deactivated, or a malformed token.
   - Clear the token and return to sign-in.
   - There is no refresh token. Before `expires_in` runs out, sign in again; or simply react to the 401.
5. Never log the token, the password, request bodies or answers.

### AI chat request

```json
POST /api/v1/ai/chat
Authorization: Bearer <token>
{"question": "According to the LIFEPAK 20e manual, what does the daily auto test check?",
 "device_id": null,
 "history": [{"role": "user", "text": "…"}, {"role": "assistant", "text": "…"}]}
```

- Only `question` is required. It is trimmed, must not be blank, and may be at most 2,000 characters. Check this before sending.
- `history` is the conversation so far, oldest first: at most 20 messages of at most 4,000 characters each.
  - Drop the oldest messages beyond that.
  - The server stores nothing between requests, so the app keeps the conversation.
- `device_id` is set only when the chat was opened from a device.
- **Never send `organization_id`, `hospital_id` or a role.** The server ignores them. Scope comes only from the signed-in user: the backend signs it into a single-use context for the AI service.

### AI chat response and UI

| Field | Show it as |
|---|---|
| `text` | The answer, as **plain text**. Do not interpret it as HTML, Markdown or links; models may emit `**` or lists, so show them literally or strip them, but never render links. It is never empty on a 200. If it ever is, show "No answer, try again". |
| `verification.outcome` | `PASS`: no badge needed. Do not label it "verified by a person". `REVIEW_REQUIRED`: a visible "Not verified — confirm in IMedora before acting" badge. The text already ends with the notice; do not strip it. Never present it as confirmed medical or technical guidance. `BLOCK`: show `text` (a fixed message) with no badge. |
| `source_type` | A small caption: `rag_document` "From manuals/SOPs"; `general_knowledge` "General information"; `structured_data` / `mixed` "From hospital records"; `unavailable` "No records used". |
| `data_available: false` | "General information — no hospital records used" (or "data not available"). |
| `follow_ups` | Currently always `[]`. When it is not empty, show the items as chips that only **fill the input box**. Never send automatically, never open links. |

Document titles are not returned. `source_type: rag_document` is the only sign that documents were used.

**Language and direction.** Arabic questions are answered in Arabic.
- Set `TextDirection` per message: RTL if the text is mainly Arabic script, otherwise LTR.
- Answers can mix Arabic with English device names, so let the platform's bidi handling render the runs.
- In this release **every Arabic answer is `REVIEW_REQUIRED`** (rule `QVL-GRD-010`: Arabic replies are not checked claim by claim). Show the badge.

**States and errors.**

| State | Behaviour |
|---|---|
| Waiting | "Thinking…" with the input disabled. A reply usually takes 1–8 s locally. Use a client timeout of 35 s (the backend gives the AI 30 s). |
| 401 | End the session (above). |
| 403 `department_required` | "Ask your administrator to assign you a department" (only for chats opened from a device). |
| 404 | The device is not visible to this user: "Device not found". |
| 422 | A bug in the app (limits above). Show `error.message`. Do not retry. |
| 503 `ai_data_access_disabled` | The assistant works but has no access to live hospital records. Say so, without **Try again**; general and manual questions still work. |
| 502 `ai_bad_response` / 503 `ai_unavailable` / no response / client timeout | Show `error.message` (or "The assistant is not available right now") with **Try again**. Retry only when the user taps; never auto-retry in a loop. |

When you report a failure, include the `X-Request-ID` header.

### Safe smoke test with curl (placeholders only)

```sh
# Never paste a real password into shell history. Use a disposable test account.
curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login -H 'Content-Type: application/json' \
     -d '{"identifier":"<test-user-email>","password":"<test-password>"}'          # -> {"token": ...}
curl -s -X POST http://127.0.0.1:8000/api/v1/ai/chat -H "Authorization: Bearer $TOKEN" \
     -H 'Content-Type: application/json' -d '{"question":"What is an infusion pump used for?"}'
```

### Not validated yet (do not rely on it)

- **Hospital-record answers** (`structured_data`): the data callbacks were off and the test user was a department user.
- **Isolation between two organizations**: only one synthetic tenant exists.
- **Multi-turn `history`** end to end.
- **Device-opened chats** with a real device.
- **Cold model start**: the first answer after the model is unloaded can exceed the 30 s deadline, which gives a 503. Retry.
- **The Flutter app itself**: nothing has been built or run against the API.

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
   `TextDirection` per message (answers may mix Arabic and English device names). Arabic answers from a real local
   model were verified on 2026-12-10 (AI service directly; through the backend: status, shape and QVL). Every Arabic
   answer is currently `REVIEW_REQUIRED` (see "AI backend handoff" above).

## End-to-end check once steps 1–4 exist

Backend + AI running (`docs/deployment/README.md`), app built with `--dart-define=API_BASE_URL=… USE_MOCK=false`:
sign in as a technician, open a device, "Ask AI" about its last maintenance → the answer cites real records
(`data_available: true`; needs `AI_DATA_CALLBACKS_ENABLED=true` on the backend and devices in the database — not yet
validated); sign in as a department user → general or document answer, no hospital records (validated against the
API on 2026-12-10, not yet from the app).
