# IMedora — Backend ↔ AI Service Contract (B9 × AI-11.2)

**Status: IMPLEMENTED on both sides** (integration of backend B9 with the AI service of AI-11.2).
The B9 draft of this document proposed a shared `X-API-Key`; it was replaced by the AI service's existing
signed-context contract, which also carries the caller's scope and is single-use. Decision 7 (the AI reading
hospital data back through this API) is kept as an open item - see §5.

| Side | Code | Tests |
|---|---|---|
| Backend | `backend/app/core/ai_context.py` (signing, scope), `backend/app/services/ai_client.py` (call, mapping), `ai_chat_service.py`, `api/endpoints/ai.py` | `backend/tests/test_ai_context.py`, `test_ai_client_unit.py`, `test_ai_chat_api.py` (PostgreSQL) |
| AI service | `ai/service/app.py`, `ai/runtime/trust.py`, `ai/security/verification.py` | `ai/tests/test_backend_context_contract.py` (backend-signed contexts against the real verifier and service), `test_http_service.py`, `test_trust.py` |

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

## 5. Open item: Decision 7 (AI reads data through this API)

Decision 7 says the AI service reads hospital data only by calling this API back as the requesting user,
with a short-lived read-only token. The backend side exists (`create_ai_token`, the `scp: "read"` guard in
`api/deps.py`, `test_ai_token.py`), but the AI side does not: it has no `BackendDataProvider` (its production
guard approves no data provider today), and its request contract has no channel for such a token (the body
refuses extra fields; tokens belong in headers). Until the AI owner and the backend agree on that channel and
on the mapping of `DataProvider` methods to endpoints (B9 CP3), **the backend does not send the token**: an
unused credential never leaves the backend. The signed context already limits the AI to the caller's scope.

## 6. Configuration

| Backend setting | Default | Meaning |
|---|---|---|
| `AI_SERVICE_URL` | unset | e.g. `http://ai:8100`. **Unset = assistant off** (`/ai/chat` → 503). |
| `AI_CONTEXT_PRIVATE_KEY_FILE` | unset | Absolute path to the backend's unencrypted PEM Ed25519 private key. Required whenever `AI_SERVICE_URL` is set; an unusable key turns the assistant off (503, logged without key material). |
| `AI_CONTEXT_ISSUER` / `AI_CONTEXT_AUDIENCE` | `imedora-backend` / `imedora-ai` | Must match the AI's `AI_AUTH_ISSUER` / `AI_AUTH_AUDIENCE` |
| `AI_CONTEXT_TTL_SECONDS` | 60 | 5–300 |
| `AI_SERVICE_TIMEOUT_SECONDS` | 30 | 1–120 |
| `AI_QUESTION_MAX_CHARS` / `AI_HISTORY_MAX_MESSAGES` / `AI_HISTORY_MESSAGE_MAX_CHARS` | 2000 / 20 / 4000 | Request limits (422 above them) |

| AI service setting | Value |
|---|---|
| `AI_AUTH_PUBLIC_KEY_FILE` | the backend's PUBLIC key (absolute path; mounted read-only in compose) |
| `AI_AUTH_ISSUER` / `AI_AUTH_AUDIENCE` | the same values as the backend's `AI_CONTEXT_ISSUER` / `AI_CONTEXT_AUDIENCE` |
| `AI_AUTH_PREVIOUS_PUBLIC_KEY_FILES` | during a key rotation: the previous public key(s) |

**Key pair** (once per deployment; the private key never leaves the backend's host):

```bash
openssl genpkey -algorithm ed25519 -out deploy/backend/keys/backend_context_private.pem
openssl pkey -in deploy/backend/keys/backend_context_private.pem -pubout -out deploy/ai/keys/backend_context_public.pem
```

Both directories are git-ignored and excluded from images. **Rotation:** give the AI the new public key as
`AI_AUTH_PUBLIC_KEY_FILE` and the old one in `AI_AUTH_PREVIOUS_PUBLIC_KEY_FILES`, then switch the backend to the
new private key; remove the old public key once no context signed with it can still be valid (TTL).
