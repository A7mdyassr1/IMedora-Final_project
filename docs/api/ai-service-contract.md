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
               "data_available": true, "issues": [],
               "verification": {"outcome": "PASS", "checked": true, "rule_ids": [], "checks_evaluated": 2,
                                "policy_version": "qvl-1.1", "verified_at": "2026-12-08T10:00:00Z"}},
  "error_code": null,
  "error_message": null
}
```

`status` may also be `NOT_FOUND` or `DATA_CONFLICT` with HTTP 200 (an answer that says so). Extra fields are
ignored. The reply is read up to 256 KiB.

**What the backend makes of it** (the app contract of `POST /api/v1/ai/chat` is unchanged apart from the additive `verification` field, §4.2):

| AI service | Backend → app |
|---|---|
| `200` with `response` | `200 {text: response.message, follow_ups: [], source_type, data_available, verification}` - `verification` as the AI sent it, `text` unchanged; none or unreadable → `REVIEW_REQUIRED` / `QVL-SYS-003` and the backend's "has not been verified" notice appended to `text` (§4.2) |
| `200` with only `message` | `200 {text: message + notice, follow_ups: [], source_type: "unavailable", data_available: false, verification: REVIEW_REQUIRED / QVL-SYS-003}` |
| `403` (`DENIED`: a data access outside the signed scope) | `200` with a fixed backend text ("outside the data your account may see"), `source_type: "unavailable"`, `data_available: false`, `verification: PASS, checked: false, QVL-SYS-001` |
| `503` with `error_code: "DATA_ACCESS_DISABLED"`, for a request sent without a data token: the question needs live hospital records and the AI was given no access to them | `503 ai_data_access_disabled` (nothing is broken: asking again gives the same answer) |
| unreachable, timeout, or any other `5xx` (`502` tool error, `503` busy / timeout / not ready / replay storage full) | `503 ai_unavailable` |
| `401` (context refused: keys, issuer, audience, expiry or replay) | `502 ai_bad_response`, logged as a configuration error |
| any other status (`400`, `404`, `413`, `415`, `3xx`; redirects are not followed) or an unusable reply | `502 ai_bad_response` |

The AI service's body and error text never reach the app (the 403 text is the backend's own). The backend
logs only the status code, the error type and which reply fields were invalid - never their values, the
question, the history, the answer or the signed context. `follow_ups` stays `[]`: the AI does not suggest
follow-up questions yet.

### 4.2 Verification (QVL v1, additive)

Every chatbot reply carries `response.verification` - the outcome of the AI's deterministic Quality & Verification
Layer (rules, limits and the future report contract: `docs/ai/quality-verification-layer.md`). It holds codes and
counts only, never answer text or record values:

| Field | Meaning |
|---|---|
| `outcome` | `PASS` - every claim the deterministic checks can evaluate passed (not a guarantee that every statement is correct). `REVIEW_REQUIRED` - the answer is shown marked as not verified (section 4.3); a person must confirm it. `BLOCK` - the generated answer was withheld: `message` is a fixed text, `sources` and `issues` are empty, `source_type: "unavailable"`, `data_available: false`. |
| `checked` | `true` when the claim-by-claim check ran on the model's reply and completed. A fixed message is `PASS` with `checked: false` (`QVL-SYS-001`); an Arabic or mixed reply is `REVIEW_REQUIRED` with `checked: false` (`QVL-GRD-010`). |
| `rule_ids` | The rules that applied (`QVL-SCP-*` scope, `QVL-GRD-*` grounding, `QVL-DAT-*` data, `QVL-OUT-*` output, `QVL-SYS-*` system). |
| `reason_code` | Name of the rule that decided the outcome, for example `CLAIM_UNSUPPORTED`; `null` when no rule applied. |
| `checks_evaluated` | Number of claim checks evaluated. |
| `policy_version` | `qvl-1.1`. |
| `verified_at` | UTC time of the decision (the backend's own fallbacks have none). |

Compatibility: the field is optional in the AI's schema and additive in the app's (`AiChatResponse.verification`);
every other field keeps its meaning. A client of the app that ignores it still sees one notice at the end of `text`
(section 4.3).

**Which responses carry `verification`.**

| Response | `verification` |
|---|---|
| AI service `200` with `response` (a chatbot answer: `status` `SUCCESS` or `DATA_CONFLICT`) | **Required.** The current AI service always sets it. |
| App `200 /ai/chat` answer (`AiChatResponse`) | **Always present**: the AI's, or one set by the backend (rows below). |
| AI `403` → the backend's fixed "outside the data your account may see" answer | Set by the backend: `PASS`, `checked: false`, `QVL-SYS-001` (a fixed text written in code). |
| Any HTTP error - AI `400`/`401`/`408`/`413`/`415`/`502`/`503`/timeout and the backend's `401`/`403 department_required`/`404`/`422`/`502 ai_bad_response`/`503 ai_unavailable` | **Exempt.** An error body (`{"error": {"code", "message"}}`, `app/core/exceptions.py` `error_body`) holds no answer, so there is nothing to verify; it has no `text` and no `verification` and can never be read as a `PASS` answer. |

Orchestrator refusals, timeouts and exceptions, request validation and context failures, and chatbot failures
(including its fixed "will not guess" message) are always HTTP errors from the AI service, never `200`
(`ai/service/app.py` `_STATUS_HTTP`: `200` only for `SUCCESS`, `NOT_FOUND`, `DATA_CONFLICT`); the backend can reach
only the chatbot, as it never sends `agent`.

**Missing or unreadable verification (backend fallback).** A `200` answer without a readable verification - an AI
service older than QVL v1, a `200` with only `message`, or a verification the backend cannot read (unknown outcome
such as the reserved `CORRECT`, non-strict types such as `"checked": "yes"`, malformed rule ids, a policy version
over 32 characters, an invalid time) - is reported as `REVIEW_REQUIRED` / `QVL-SYS-003`, never `PASS`. The answer
is still delivered, with `reason_code: "VERIFICATION_MISSING"`. All other fields keep their values.

**Error body vs. `REVIEW_REQUIRED` answer.** A `REVIEW_REQUIRED` answer is a `200` with `text`
and `verification.outcome: "REVIEW_REQUIRED"`: show it, marked unverified. An error body is a non-`200` with
`error.code` and `error.message` and no `text`: there is no answer to show. A client must not treat a missing
`verification` on a `200` as `PASS` (the backend never sends one), nor an error as an answer.

The backend logs only the outcome (`verification=<OUTCOME>` on the `AI chat` line) and, for an unreadable
verification, which fields were invalid - never their values or the answer.

### 4.3 One notice (additive)

No warning is part of the AI's `message`. The answer carries these fields, in the AI's reply and in `AiChatResponse`:

| Field | Meaning |
|---|---|
| `answer_type` | `hospital_records`, `documents` or `general_knowledge`. |
| `references` | The sources: `{kind, name, pages}`; `kind` is `records` (a record area), `document`, or `see_also` (a manual to read, not used for the answer). |
| `details` | What the data, fact and document checks found, for a "Details" button. Empty for a withheld answer. |

A client that shows the notice itself sends `"structured_notice": true` in `POST /ai/chat`. Without it the backend appends
one notice to `text`, in the language of the question. The rule (backend `ai_notice.py`, web `answerNotice.ts`, mobile
`AiReply.notice`; a web test compares the texts):

| Case | Notice |
|---|---|
| `BLOCK` | none: the fixed text is the notice |
| `general_knowledge` | General information, not from the hospital's records |
| `documents`, passed the check | From the reference documents |
| `documents`, anything else | This answer has not been verified. Check the document before relying on it |
| `hospital_records`, `PASS`, `checked`, not `NO_CHECKABLE_CLAIMS`, not `mixed` | Verified against IMedora records |
| `hospital_records`, anything else, or no status | This answer has not been verified. Check the record before relying on it |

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
without a token its data tools report "could not retrieve" - never guessed data - and the reply is `503` with
`error_code: "DATA_ACCESS_DISABLED"`.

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
`/maintenance-types`, `/maintenance-schedules`. `get_devices_by_location` has no endpoint, so the model is not
offered it (`BackendDataProvider.unsupported_tools`).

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

## 7. AI service HTTP reference (AI side)

What the AI service itself exposes and answers (`ai/service/app.py`). §2–§5 describe how the backend uses it.
The examples are real responses of the service, produced in-process on 2026-11-29 with a temporary key, a scripted
mock model and the mock data set (synthetic ids such as `dev-001`, `h1`; the test issuer's `req-…` correlation ids,
where the backend sends `bk-<32 hex>`). `/docs` and `/openapi.json` are disabled.

### 7.1 Endpoints

| Method and path | Auth | Answer |
|---|---|---|
| `POST /internal/v1/chat` | `X-IMedora-Context` (exactly one); optional `X-IMedora-Data-Token` (at most one, 1–4,096 characters) | `OrchestrationResult.public_dict()`; HTTP status per §7.3 |
| `GET /health/live` | none | `200 {"status": "alive"}` while the process answers |
| `GET /health/ready` | none | `200 {"status": "ready"}`, or `503 {"status": "not_ready"}` before startup finished, during shutdown, or when the replay storage is full |
| `GET /health/provider` | none | always `200`: the model provider as observed from recent calls (never a model call; never affects readiness) |

`/health/provider` before the first chat:
`{"status": "unknown", "provider": null, "calls": 0, "availability_failures": 0, "consecutive_failures": 0,
"last_success_seconds_ago": null, "last_failure_cause": null, "last_failure_seconds_ago": null}`. `status` becomes
`available` or `degraded`; `last_failure_cause` is one of the fixed causes in `ai/services/llm/errors.py`.

### 7.2 Request

Body fields: `question` (text, required; the chatbot accepts at most 4,000 characters, the proofreader 500),
`device_id` (text, optional), `history` (at most 50 messages, each exactly `{"role": "user"|"assistant",
"content": text}`), `agent` (optional: `chatbot`, the default, or `arabic_proofreader`). Any other field is refused
before any agent runs. Order of checks: readiness → context header count → context verification and single-use
admission (401) → data-token header form (400) → concurrency slot (503 busy) → the context is consumed →
`Content-Type: application/json` (415) → body size (413) within the body read deadline (408) → JSON (400) → payload
fields (400) → orchestration.

### 7.3 Statuses, error codes and HTTP status

| `status` | HTTP | Typical `error_code` |
|---|---|---|
| `SUCCESS`, `NOT_FOUND`, `DATA_CONFLICT` | 200 | `null` (an answer that says what it found, or that records disagree) |
| `INVALID_INPUT` | 400 | `INVALID_TOOL_ARGUMENTS` (payload), `ORCHESTRATION_FAILED` (unknown agent), none (the agent's own validation, e.g. question too long) |
| `DENIED` with an `AUTH_CONTEXT_*` code | 401 | `AUTH_CONTEXT_MISSING`, `AUTH_CONTEXT_INVALID` (signature, issuer, audience, format, replay, inactive user), `AUTH_CONTEXT_EXPIRED` |
| `DENIED`, any other code | 403 | `PERMISSION_DENIED`, `HOSPITAL_SCOPE_DENIED`, `CROSS_HOSPITAL_ACCESS_DENIED`, `ORGANIZATION_SCOPE_MISMATCH`, `TOOL_NOT_AUTHORIZED` |
| `TOOL_ERROR` | 502 | `AGENT_EXECUTION_FAILED`, `ORCHESTRATION_FAILED` |
| `SERVICE_UNAVAILABLE` | 503 | `AGENT_EXECUTION_FAILED` (model unavailable, agent timeout) |

HTTP-level refusals use the same body shape with these codes: `SERVICE_NOT_READY` (503), `INVALID_CONTEXT_HEADER`
(400), `INVALID_DATA_TOKEN_HEADER` (400), `SERVICE_BUSY` (503, `Retry-After: 1`; `Retry-After: 5` when the replay
storage is full), `UNSUPPORTED_MEDIA_TYPE` (415), `PAYLOAD_TOO_LARGE` (413), `REQUEST_BODY_TIMEOUT` (408),
`CLIENT_DISCONNECTED` (400), `INVALID_JSON` (400), `REQUEST_TIMEOUT` (503), `NOT_FOUND` (404), `METHOD_NOT_ALLOWED`
(405), `INTERNAL_ERROR` (500). `error_message` is always a fixed text written by IMedora (`PUBLIC_MESSAGES` in
`ai/security/errors.py`, `ai/service/app.py`); only `INVALID_INPUT` messages describe the caller's own input. No
traceback, setting, token, provider text or document text is ever returned.

### 7.4 Correlation and request ids

- `X-Request-ID`: generated by the service for **every** response (32 hex); a client-supplied value is never echoed.
  Every log line of the request carries it.
- `X-Correlation-ID`: the **verified** context's `correlation_id`, returned whenever the context was verified (also
  on 400 / 403 after verification); absent on 401 and on refusals before verification. The data token is bound to
  it (§5), and the backend refuses a callback with any other value.

### 7.5 Timeouts and cancellation

| Layer | Setting (compose value, else default) | On expiry |
|---|---|---|
| backend waiting for the AI | `AI_SERVICE_TIMEOUT_SECONDS` (30) | backend → app `503 ai_unavailable` |
| HTTP ceiling | `AI_HTTP_REQUEST_TIMEOUT_SECONDS` (29) | `503 REQUEST_TIMEOUT` |
| orchestrator per request | `AI_HTTP_AGENT_TIMEOUT_SECONDS` (28) | `503`, `SERVICE_UNAVAILABLE` / `AGENT_EXECUTION_FAILED`, "The assistant took too long to answer. Please try again." |
| each model call | `LLM_TIMEOUT_SECONDS` (60), bounded by the time left in the request | the request's deadline wins |
| each backend data call | `BACKEND_API_TIMEOUT_SECONDS` (5), bounded by the time left | the tool reports `SERVICE_UNAVAILABLE` |
| request body | `AI_HTTP_BODY_READ_TIMEOUT_SECONDS` (10) | `408 REQUEST_BODY_TIMEOUT` |

When the orchestrator stops waiting, it cancels the request's deadline: the agent starts **no further** model call,
tool call or backend data call. A model or HTTP call already in flight is not interrupted; it ends at its own
deadline-bounded timeout. Retries: at most one bounded retry of a transient model failure inside the deadline, one
retry of a backend data call whose connection was never made, one structured-output repair, and one shorter answer
after a truncated one.

### 7.6 Documents (RAG)

Document tools need the organization permission `documents:read`; hospital grants do not matter for them. Today the
index is shared by every organization (no tenant metadata): only public reference documents may be indexed until the
contract in [`../ai/rag-retrieval.md` §4](../ai/rag-retrieval.md) exists. Behaviour and limitations:
[`../ai/rag-retrieval.md`](../ai/rag-retrieval.md).

### 7.7 Backend responsibilities (summary)

- Sign one fresh context per HTTP request (retries included) from the authenticated session and the membership
  tables; never forward client-supplied scope; keep context lifetimes short (single use is enforced per AI process).
- Send only `question`, `device_id` and `history` (and `agent` once the proofreader is integrated).
- Mint and revoke the Decision 7 data token per chat request, never for department users.
- Keep `AI_SERVICE_TIMEOUT_SECONDS` above the AI's request timeout.
- Map AI statuses to the app as in §4, and never pass AI error text to the app.
- Keep the AI service on the internal network.

### 7.8 Examples (synthetic)

These replies were captured before QVL v1; a current AI service adds `response.verification` to each chatbot reply
(§4.2). Everything else is unchanged.

Signed context payload, before signing (`organization_permissions` here also hold `instructions:proofread`, which
the backend does not grant today):

```json
{"context_version": "1", "issuer": "imedora-backend-local", "audience": "imedora-ai",
 "correlation_id": "req-bdb409e42338", "issued_at": "2026-11-29T14:00:50.133720+00:00",
 "expires_at": "2026-11-29T14:01:50.133720+00:00", "user_id": "user-1", "user_status": "active",
 "platform_role": "none", "platform_permissions": [], "organization_id": "org-1", "organization_status": "active",
 "organization_permissions": ["cross_hospital:read", "documents:read", "instructions:proofread", "knowledge:read"],
 "hospitals": [{"hospital_id": "h1", "organization_id": "org-1", "permissions": ["analytics:read", "device:read",
   "inventory:read", "maintenance:read", "qa:read", "risk:read", "ticket:read"]}, {"hospital_id": "h2", "…": "…"}],
 "active_hospital_id": null}
```

`POST /internal/v1/chat` with `{"question": "What is the status of dev-001?"}` → `200`, headers
`X-Correlation-ID: req-d74343e1dcdc`, `X-Request-ID: 0015cee3a6554d22bcb5a1ac2ddd87ea`. The model planned
`get_device`; the agent added cross-checks in code and found two records that disagree:

```json
{"correlation_id": "req-d74343e1dcdc", "status": "DATA_CONFLICT", "agent_name": "chatbot",
 "message": "The device dev-001 is active.\n\nData check (added automatically): Records disagree about the next maintenance due date of DEV-001: the device record says 2026-12-01, the maintenance schedule says 2027-01-10. Please verify these records before relying on them.",
 "response": {"message": "…same text…", "source_type": "structured_data",
   "sources": ["get_device", "get_next_maintenance", "get_device_risk"], "data_available": true,
   "issues": [{"code": "DATA_CONFLICT", "message": "Records disagree about the next maintenance due date of DEV-001: the device record says 2026-12-01, the maintenance schedule says 2027-01-10.",
     "tool_name": null, "device_id": "dev-001", "details": {"field": "next_maintenance_due_date",
       "values": [{"source": "the device record", "value": "2026-12-01"}, {"source": "the maintenance schedule", "value": "2027-01-10"}]}}]},
 "error_code": null, "error_message": null}
```

The same context sent again → `401` (single use), no `X-Correlation-ID`:

```json
{"correlation_id": null, "status": "DENIED", "agent_name": null, "message": null, "response": null,
 "error_code": "AUTH_CONTEXT_INVALID", "error_message": "The sign-in context could not be verified."}
```

A scope field in the body, `{"question": "hi", "hospital_id": "h2"}` → `400`:

```json
{"correlation_id": "req-e65185440165", "status": "INVALID_INPUT", "agent_name": null, "message": null,
 "response": null, "error_code": "INVALID_TOOL_ARGUMENTS",
 "error_message": "Unsupported request field(s): hospital_id. Access scope comes only from the sign-in."}
```

A context granting only `h1`, and a plan that asks for `h2`'s stock → `403` with an honest reply and no data:

```json
{"correlation_id": "req-05057b9c17ff", "status": "DENIED", "agent_name": "chatbot",
 "message": "I could not retrieve the information needed to answer this, so I will not guess.\n- get_part_inventory: Access to that hospital's data is not permitted.\nPlease try again later. If this keeps happening, contact your system administrator.",
 "response": {"message": "…same text…", "source_type": "unavailable", "sources": [], "data_available": false,
   "issues": [{"code": "PERMISSION_DENIED", "message": "Access to that hospital's data is not permitted.",
     "tool_name": "get_part_inventory", "device_id": null, "details": {}}]},
 "error_code": "HOSPITAL_SCOPE_DENIED", "error_message": "Access to that hospital's data is not permitted."}
```

`{"question": "A1", "agent": "arabic_proofreader"}` without `instructions:proofread` → `403`:

```json
{"correlation_id": "req-1387b006b529", "status": "DENIED", "agent_name": "arabic_proofreader", "message": null,
 "response": null, "error_code": "PERMISSION_DENIED", "error_message": "You do not have permission for this information."}
```

With the permission, the `200` reply has `response: null` and a `proofreading` object (shape only; findings omitted
here): `{"agent": "arabic_proofreader", "document": "…/REVIEWER_INSTRUCTIONS.md", "document_sha256": "<sha256>",
"sections_checked": ["A1"], "findings": […], "sections": [{"section": "A1", "model_review": "completed", …}],
"discarded_proposals": {}, "status": "proposed_for_human_review", "approved": false, "human_signoff_required": true,
"notice": "Proposals only. …"}`.

Local Ollama for development: [`../ai/local-llm-configuration.md`](../ai/local-llm-configuration.md). A local server
needs no key; never put a hosted provider key in the root `.env`.
