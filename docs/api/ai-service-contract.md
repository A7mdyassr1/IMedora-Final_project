# IMedora — Backend ↔ AI Service Contract (B9 × AI-11.2)

**Status: IMPLEMENTED on both sides** (integration of backend B9 with the AI service of AI-11.2).
The B9 draft of this document proposed a shared `X-API-Key`; it was replaced by the AI service's existing
signed-context contract, which also carries the caller's scope and is single-use. Decision 7 (the AI reading
hospital data back through this API with a read-only data token) is implemented on both sides - see §5.

| Side | Code | Tests |
|---|---|---|
| Backend | `backend/app/core/ai_context.py` (signing, scope), `backend/app/services/ai_client.py` (call, mapping), `ai_chat_service.py`, `api/endpoints/ai.py`; Decision 7: `app/core/ai_data_access.py` (allowlist, ledger), `app/core/security.py` (`create_ai_token`), `app/api/deps.py` (`check_ai_data_callback`) | `backend/tests/test_ai_context.py`, `test_ai_client_unit.py`, `test_ai_token.py`, `test_ai_chat_api.py` (PostgreSQL parts) |
| AI service | `ai/service/app.py`, `ai/runtime/trust.py`, `ai/security/verification.py`; Decision 7: `ai/services/data/backend_provider.py` | `ai/tests/test_backend_context_contract.py` (backend-signed contexts against the real verifier and service), `test_backend_data_provider.py` (against the backend's real allowlist), `test_http_service.py`, `test_trust.py` |

---

## 1. Who talks to whom

```
mobile ──POST /api/v1/ai/chat (user JWT)──▶ backend ──POST {AI_SERVICE_URL}/internal/v1/chat (X-IMedora-Context)──▶ AI service
```

- The AI service is on the internal network only (`ai_internal`; no published port). Clients never reach it.
- The mobile app never holds an AI or provider key. Provider keys live only in the AI service's environment.
- The backend holds the Ed25519 **private** signing key; the AI service holds only the **public** key.

## 2. The call: backend → AI service

`POST {AI_SERVICE_URL}/internal/v1/chat`

| Header | Value |
|---|---|
| `X-IMedora-Context` | A signed context for this ONE request (§3). Exactly one header. |
| `Content-Type` | `application/json` |

**Body** - these fields only; the AI service answers 400 to any other field (scope comes only from the
signed context, so a body can never even try to set it):

```json
{
  "question": "Is this device OK?",
  "device_id": "3f9a1c2b-…",
  "history": [{"role": "user", "content": "Hello"}, {"role": "assistant", "content": "Hi, how can I help?"}]
}
```

| Field | Meaning |
|---|---|
| `question` | The new question, trimmed. Backend limit `AI_QUESTION_MAX_CHARS` (default 2,000; the AI accepts 4,000). |
| `device_id` | Optional. Set when the chat was opened from a device; the backend has already checked that the caller can see it. Omitted when null. |
| `history` | Optional. Earlier messages, oldest first, `role` `user`/`assistant`, `content` text. Backend limits 20 × 4,000 characters (the AI accepts 50). |

**Size:** the AI service refuses bodies over 256 KiB (`AI_HTTP_MAX_BODY_BYTES`). The backend drops the
OLDEST history messages until the body fits; the question is never cut.

**Timeout:** the backend waits at most `AI_SERVICE_TIMEOUT_SECONDS` (default 30) per phase. Keep the AI's
`AI_HTTP_AGENT_TIMEOUT_SECONDS` / `AI_HTTP_REQUEST_TIMEOUT_SECONDS` in line with it.

## 3. The signed context (`X-IMedora-Context`)

Format (AI-9 v1, the only representation the AI accepts):
`"v1." + base64url(JSON payload) + "." + base64url(Ed25519 signature over "v1." + payload)`, base64url
**without padding**, nothing around it.

- **Single use:** the AI records each context until it expires and refuses a second use (401). The backend
  signs a new one for every HTTP request, retries included.
- **Lifetime:** `AI_CONTEXT_TTL_SECONDS` (default 60; 5–300; the AI refuses lifetimes over 900).
- **Issuer / audience:** `AI_CONTEXT_ISSUER` / `AI_CONTEXT_AUDIENCE` (defaults `imedora-backend` /
  `imedora-ai`) must equal the AI's `AI_AUTH_ISSUER` / `AI_AUTH_AUDIENCE`.
- **Payload** (`ai/security/context.py` `AuthContext`; unknown fields are refused): `context_version "1"`,
  `issuer`, `audience`, `correlation_id` (`bk-<hex>`, returned by the AI as `X-Correlation-ID`), `issued_at`,
  `expires_at`, `user_id`, `user_status`, `platform_role "none"`, `organization_id`, `organization_status`,
  `organization_permissions`, `hospitals` (`hospital_id`, `organization_id`, `permissions`), `active_hospital_id`.

**Scope** - never wider than what the backend lets the user read (`app/core/access.py` and the services'
read rules). All permissions are read permissions; the AI has no write tool.

| Role | Hospitals in the context | Hospital permissions | Organization permissions |
|---|---|---|---|
| `admin` | every active hospital of the organization | all 7 read permissions | `knowledge:read`, `documents:read`, `cross_hospital:read` |
| `biomedical_engineer` | own hospital | all 7 read permissions | `knowledge:read`, `documents:read` |
| `technician` | own hospital | all 7 read permissions | `knowledge:read`, `documents:read` |
| `department_user` | none | none | `knowledge:read`, `documents:read` |

The 7 hospital permissions: `device:read`, `maintenance:read`, `ticket:read`, `risk:read`, `qa:read`,
`inventory:read`, `analytics:read`. The AI scopes hospital data by hospital only; a department user's
backend scope (own department's devices, own tickets) is narrower than any hospital grant, so they get no
hospital data from the assistant - general device knowledge and documents only. If an administrator's
organization is so large that the context would exceed the AI's 16 KiB token limit, it is narrowed to their
own hospital (never widened).

## 4. The reply: AI service → backend

`200` with the AI's `OrchestrationResult.public_dict()`:

```json
{
  "correlation_id": "bk-3f…",
  "status": "SUCCESS",
  "agent_name": "chatbot",
  "message": "The ICU ventilator is active. It was last serviced on 2026-10-02.",
  "response": {"message": "…", "source_type": "structured_data", "sources": ["get_device"],
               "data_available": true, "issues": []},
  "error_code": null,
  "error_message": null
}
```

`status` may also be `NOT_FOUND` or `DATA_CONFLICT` with HTTP 200 (an answer that says so). Extra fields are
ignored. The reply is read up to 256 KiB.

**What the backend makes of it** (the app contract of `POST /api/v1/ai/chat` is unchanged):

| AI service | Backend → app |
|---|---|
| `200` with `response` | `200 {text: response.message, follow_ups: [], source_type, data_available}` |
| `200` with only `message` | `200 {text: message, follow_ups: [], source_type: "unavailable", data_available: false}` |
| `403` (`DENIED`: a data access outside the signed scope) | `200` with a fixed backend text ("outside the data your account may see"), `source_type: "unavailable"`, `data_available: false` |
| unreachable, timeout, or any `5xx` (`502` tool error, `503` busy / timeout / not ready / replay storage full) | `503 ai_unavailable` |
| `401` (context refused: keys, issuer, audience, expiry or replay) | `502 ai_bad_response`, logged as a configuration error |
| any other status (`400`, `404`, `413`, `415`, `3xx`; redirects are not followed) or an unusable reply | `502 ai_bad_response` |

The AI service's body and error text never reach the app (the 403 text is the backend's own). The backend
logs only the status code, the error type and which reply fields were invalid - never their values, the
question, the history, the answer or the signed context. `follow_ups` stays `[]`: the AI does not suggest
follow-up questions yet.

### 4.1 AI side only: the Arabic Proofreading Agent (not used by the backend)

The AI service also accepts `"agent": "arabic_proofreader"` in the body (the `agent` field is part of the AI-side
payload, §2 lists what the backend sends today). It needs the organization permission `instructions:proofread` in the
signed context, which the backend does **not** grant, so a backend request for it is `DENIED` (403). Its `200` reply
is the same `OrchestrationResult` with `response: null` and an extra `proofreading` object (a `ProofreadingReport`,
`ai/models/proofreading.py`). Chatbot replies never contain `proofreading`, so the shape above is unchanged.
Integrating it later needs a backend change (grant mapping, `agent` field, passing the report through) and a contract
test; see `docs/ai/arabic-proofreading-agent.md`.

## 5. Decision 7: the AI reads hospital data back through this API

The AI service never connects to PostgreSQL. It reads hospital data only by calling this API back **as the
requesting user**, with a read-only data token the backend minted for that one chat request. The backend stays the
only authority: every callback passes the user's normal scope rules (`app/core/access.py`). The AI's
`ScopedDataProvider` still filters every record by the signed context's hospitals (defence in depth only).

```
backend ──POST /internal/v1/chat  X-IMedora-Context + X-IMedora-Data-Token──▶ AI service
AI ──GET {BACKEND_API_BASE_URL}/api/v1/<allowed route>  Authorization: Bearer <data token>, X-Correlation-ID: <cid>──▶ backend
```

**Off by default.** The backend sends a data token only with `AI_DATA_CALLBACKS_ENABLED=true`, and never for a
department user (their context grants no hospital data). The AI uses it only with `DATA_PROVIDER=backend`;
without a token its data tools report "could not retrieve" - never guessed data.

**The data token** (`create_ai_token`, HS256 with the backend's JWT secret): the user's `sub` and password stamp
(a password change or reset ends it; so does deactivation), `scp: "read"`, `aud: "imedora-ai-data"`, a unique
`jti`, `cid` = the signed context's `correlation_id`, lifetime `AI_DATA_TOKEN_TTL_SECONDS` (default 60) but never
longer than `AI_SERVICE_TIMEOUT_SECONDS`. Login tokens carry none of `scp`/`aud`/`jti`/`cid`; a token mixing the two
kinds is 401.

**Every callback** (`get_current_user` → `check_ai_data_callback`), in order:

| Check | Refusal |
|---|---|
| signature, expiry, `aud`, `jti`/`cid` form, password stamp, active user/organization/hospital | 401 |
| method is `GET` | 403 `read_only_token` |
| caller is not a department user | 403 `ai_route_not_allowed` |
| route template on the allowlist below, request path exactly that route, every query parameter name on its list | 403 `ai_route_not_allowed` |
| exactly one `X-Correlation-ID`, equal to the token's `cid` | 401 |
| `jti` issued by this process, not revoked, bound to this user and `cid` | 401 |
| call budget left (`AI_DATA_TOKEN_MAX_CALLS`, default 60; checked and counted atomically) | 429 `ai_budget_exceeded` |
| the endpoint's own scope rules | 404 for anything outside the user's scope |

The token is **revoked when the chat request that minted it ends** (answer or failure). The ledger is in the
backend process: run **one** backend worker while callbacks are on (another worker would refuse the token -
fail closed, never open).

**Allowlist** (`app/core/ai_data_access.py`; every route and parameter is checked against the real API by
`test_ai_token.py`, and every request the AI makes against this list by `ai/tests/test_backend_data_provider.py`):

| Route (`GET /api/v1…`) | Query parameters | AI data methods |
|---|---|---|
| `/devices` | `q`, `status`, `risk_level`, `category_id`, `page`, `page_size` | search, by status / risk / department / category, high / critical risk |
| `/devices/{device_id}` | - | `get_device`, `get_device_profile` |
| `/device-categories` | `q`, `page`, `page_size` | by category (name → id) |
| `/maintenance-records` | `device_id`, `hospital_id`, `performed_from`, `performed_to`, `page`, `page_size` | history, last, corrective, statistics, part usage details |
| `/devices/{device_id}/maintenance-schedules` | `page`, `page_size` | next maintenance, preventive status |
| `/tickets` | `q`, `status`, `priority`, `hospital_id`, `created_from`, `created_to`, `page`, `page_size` | search, open, resolved, statistics |
| `/tickets/{ticket_id}` | - | `get_ticket` |
| `/devices/{device_id}/tickets` | `page`, `page_size` | device tickets |
| `/devices/{device_id}/risk-assessments` | `page`, `page_size` | current risk, risk history |
| `/risk-assessments/summary` | `hospital_id` | risk statistics |
| `/devices/{device_id}/qa-records` | `record_type`, `page`, `page_size` | QA history, calibration history |
| `/qa-records` | `status`, `hospital_id`, `page`, `page_size` | failed QA records |
| `/qa-records/due` | `within_days`, `record_type`, `include_overdue`, `page`, `page_size` | upcoming calibrations |
| `/qa-records/summary` | `hospital_id` | QA statistics |
| `/inventory` | `hospital_id`, `q`, `low_stock`, `page`, `page_size` | inventory, low stock, inventory statistics |
| `/part-usage` | `part_id`, `performed_from`, `page`, `page_size` | part usage |

Everything else is refused, notably `/users*`, `/auth/*`, `/notifications*`, `/attachments/*`,
`/tickets/{id}/attachments`, `/tickets/mine`, `/parts*`, `/inventory/{id}*`, `/devices/qr/*`, `/ai/chat`, the
`include_archived` / `include_deleted` / `assigned_to` filters, and every non-GET method. Approved in the proposal
but not enabled because no AI method uses them: `/devices/{id}/history`, `/devices/{id}/maintenance-records`,
`/maintenance-types`, `/maintenance-schedules`. `get_devices_by_location` has no endpoint and reports "not
available".

**AI side** (`BackendDataProvider`): only `BACKEND_API_BASE_URL` (scheme://host[:port]; the production guard
refuses anything else), only the routes above, path ids must be UUIDs (others are "not found" without a call),
timeout `BACKEND_API_TIMEOUT_SECONDS` (5), replies at most `BACKEND_API_MAX_RESPONSE_BYTES` (1 MiB), pages of 100 up
to `BACKEND_API_MAX_PAGES` (10), its own budget `BACKEND_API_MAX_CALLS` (60) per request, one retry only when the
connection was never made, no redirects, no proxy from the environment. Statistics that would come from a
truncated list are an error, never a wrong number.

| Backend answer | AI tool result |
|---|---|
| 200 | the mapped records |
| 403, 404 | not found (`DATA_NOT_FOUND`; never says whether the record exists) |
| 401, 429, other 4xx, 5xx, redirect, timeout, unreachable, oversized or malformed reply | `SERVICE_UNAVAILABLE` ("could not retrieve") |

**Never logged or echoed:** the data token (both sides) and query values (`q` is free text). Logged per callback:
user, `cid`, route template, query parameter names, outcome; the chat log line adds `ai_data_reads`. Reads are
logs, not `audit_logs` rows (a database read-audit would need a migration - a separate decision).

**Not yet verified end to end:** the callbacks against a real backend with PostgreSQL (the API tests in
`test_ai_token.py` and `test_ai_chat_api.py` need `TEST_DATABASE_URL`).

## 6. Configuration

| Backend setting | Default | Meaning |
|---|---|---|
| `AI_SERVICE_URL` | unset | e.g. `http://ai:8100`. **Unset = assistant off** (`/ai/chat` → 503). |
| `AI_CONTEXT_PRIVATE_KEY_FILE` | unset | Absolute path to the backend's unencrypted PEM Ed25519 private key. Required whenever `AI_SERVICE_URL` is set; an unusable key turns the assistant off (503, logged without key material). |
| `AI_CONTEXT_ISSUER` / `AI_CONTEXT_AUDIENCE` | `imedora-backend` / `imedora-ai` | Must match the AI's `AI_AUTH_ISSUER` / `AI_AUTH_AUDIENCE` |
| `AI_CONTEXT_TTL_SECONDS` | 60 | 5–300 |
| `AI_SERVICE_TIMEOUT_SECONDS` | 30 | 1–120 |
| `AI_QUESTION_MAX_CHARS` / `AI_HISTORY_MAX_MESSAGES` / `AI_HISTORY_MESSAGE_MAX_CHARS` | 2000 / 20 / 4000 | Request limits (422 above them) |
| `AI_DATA_CALLBACKS_ENABLED` | false | Decision 7: send a read-only data token (§5). One backend worker while on. |
| `AI_DATA_TOKEN_TTL_SECONDS` / `AI_DATA_TOKEN_MAX_CALLS` | 60 / 60 | 5–120 (capped by `AI_SERVICE_TIMEOUT_SECONDS`) / 1–200 |

| AI service setting | Value |
|---|---|
| `AI_AUTH_PUBLIC_KEY_FILE` | the backend's PUBLIC key (absolute path; mounted read-only in compose) |
| `AI_AUTH_ISSUER` / `AI_AUTH_AUDIENCE` | the same values as the backend's `AI_CONTEXT_ISSUER` / `AI_CONTEXT_AUDIENCE` |
| `AI_AUTH_PREVIOUS_PUBLIC_KEY_FILES` | during a key rotation: the previous public key(s) |
| `DATA_PROVIDER` / `BACKEND_API_BASE_URL` | `backend` / e.g. `http://backend:8000` (§5) |

**Key pair** (once per deployment; the private key never leaves the backend's host):

```bash
openssl genpkey -algorithm ed25519 -out deploy/backend/keys/backend_context_private.pem
openssl pkey -in deploy/backend/keys/backend_context_private.pem -pubout -out deploy/ai/keys/backend_context_public.pem
```

Both directories are git-ignored and excluded from images. **Rotation:** give the AI the new public key as
`AI_AUTH_PUBLIC_KEY_FILE` and the old one in `AI_AUTH_PREVIOUS_PUBLIC_KEY_FILES`, then switch the backend to the
new private key; remove the old public key once no context signed with it can still be valid (TTL).
