# IMedora AI Subsystem — Local Setup

No direct database access: hospital data comes through a `DataProvider`
(`MockDataProvider` offline, or `BackendDataProvider`, which reads the
backend API as the requesting user - Decision 7). Works with zero external
services via `MockDataProvider`. Handover guide (architecture, API,
security, RAG, blockers): [docs/ai/README.md](../docs/ai/README.md).

## 1. Install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
# development + tests; held to the exact tested versions by the lock (ai/constraints.txt)
pip install -r ai/requirements-dev.txt -r ai/requirements-providers.txt -c ai/constraints.txt
```

Python 3.13 is the supported (and only tested) version. Runtime-only installs, local embeddings and the
container image: [docs/deployment/ai-service.md](../docs/deployment/ai-service.md).

## 2. Configure (optional for now)

```bash
cp ai/.env.example ai/.env
```

Every setting defaults to a mock implementation, so this step isn't
required until a real LLM/embedding provider is wired up.

**Which `.env` is read (Phase AI-11.1).**

- `AI_ENV_FILE` (absolute path) if set; otherwise `ai/.env` in
  development; no file at all in `test` and `production` (process
  environment variables only). The working directory never selects a
  file.
- Environment variables always override the file. `AI_ENVIRONMENT`
  (`development` - the default -, `test`, `production`) and
  `AI_ENV_FILE` are read from the process environment, never from a file.
- One rule for every entry point: `ai/runtime/environment.py` decides,
  `ai/config.py` applies it (`get_settings()` / `load_settings()`), and
  the startup, `build_chatbot_agent()`, `build_request_handler()`, the
  provider factories, scripts and tests all go through `get_settings()`.
  `AISettings()` built directly reads no file at all.
- The test suite runs with `AI_ENVIRONMENT=test` by default
  (`ai/tests/conftest.py`), so it never reads `ai/.env` or the root
  `.env`, and provider variables exported in your shell are removed for
  the test process.

The root `.env` is for `DATABASE_URL` (Alembic and the seed scripts load
it with `load_dotenv()`). `docker-compose.yml` also passes the root
`.env` to the `frontend`, `backend` and `ai` services, so an
`LLM_API_KEY` there would reach all three containers. Keep AI settings
(`LLM_*`, `DATA_PROVIDER`, `EMBEDDING_*`...) out of it: the AI layer no
longer reads it, and the guarded startup reports AI settings found there
(a warning in development, a refusal in production).

## 3. Run the tests

```bash
# the accepted full run (2026-11-29: 2785 passed, 12 skipped); the semantic benchmark is frozen and excluded
python -m pytest ai --ignore=ai/tests/test_semantic_rag_benchmark.py
```

More (one component, type check, opt-in local real-model tests): [docs/ai/README.md#testing](../docs/ai/README.md#testing).

## Everyday commands

| Task | Command |
|---|---|
| Run all AI tests (benchmark excluded) | `python -m pytest ai --ignore=ai/tests/test_semantic_rag_benchmark.py` |
| Run just one phase's tests | `python -m pytest ai/tests/test_models.py -v` |
| Get a working DataProvider in a script/REPL | `from ai.services.data.factory import get_data_provider` |
| Call a tool by name | `build_registry(get_data_provider()).call("get_device", device_id="dev-001")` |
| Ask the chatbot | `from ai.agents.chatbot import build_chatbot_agent; build_chatbot_agent().chat("Status of DEV-001?")` |
| Build the backend entry point (guarded) | `from ai.runtime.startup import build_guarded_request_handler; build_guarded_request_handler()` |
| Run the HTTP service (one worker, 127.0.0.1:8100) | `python -m ai.service` |
| Build the AI container (from the repo root) | `docker build -f ai/Dockerfile -t imedora-ai .` |
| Proofread the Arabic reviewer instructions | `from ai.agents.proofreading.agent import ArabicProofreadingAgent` (see `docs/ai/arabic-proofreading-agent.md`) |
| Check the RAG index (no model loaded) | `python -m ai.services.rag.ingest --verify` |
| Retrieval smoke check, EN + AR (not an evaluation) | `python -m ai.evaluation.retrieval_smoke` |
| Check the local LLM connection (refuses hosted providers) | `python -m ai.services.llm.check` |

## Progress

- **Phase AI-1 (done):** full `ai/` folder skeleton; 18 Pydantic models
  in `ai/models/` (status/priority/risk fields typed as `Literal`
  unions matching the real Postgres enums exactly, not invented);
  abstract interfaces `DataProvider` (34 methods), `LLMService`,
  `EmbeddingService`, `VectorStore`; env-driven `AISettings`
  (`ai/config.py`) defaulting entirely to mock. 24 tests.
- **Phase AI-2 (done):** `MockDataProvider` - a complete, deterministic
  implementation of every `DataProvider` method, backed by a
  hand-written dataset (`ai/services/data/mock_dataset.py`) consistent
  with the real database's naming (Cairo Medical Center, DEV-001
  Philips Ventilator, etc.). `get_data_provider()` factory
  (`ai/services/data/factory.py`) is the single switch point for
  mock → real backend later. 42 tests (40 provider + 2 factory),
  verified against known values, not just "doesn't crash."
- **Phase AI-3 (done):** 34 tools (device 8, maintenance 6, ticket 6,
  risk 5, QA 5, inventory 4) in `ai/tools/*/`, one per `DataProvider`
  method. Every tool is wrapped by `@tool` (`ai/tools/base.py`): it
  always returns a `ToolResult` and never raises; "not found" is
  `success=True, found=False` (so an agent says "no such device" instead
  of inventing one); a real fault is `success=False` with the error.
  Current risk and risk history are separate tools. Statistics tools
  echo the filters actually applied. `ai/tools/registry.py` binds all
  tools to a provider (`build_registry(provider)`) and is the only
  thing agents will use. Also fixed the mock provider silently ignoring
  department/date filters in its statistics methods. 55 new tests.
- **Phase AI-4 (done):** 8 deterministic analytics tools
  (`ai/tools/analytics_tools/`, maths in `ai/services/analytics/`) -
  every number is computed in Python, the LLM only explains it.
  33 tests (`test_analytics.py`).
- **Phase AI-5 (done):** general device knowledge base - one JSON per
  device type in `ai/data/device_knowledge/`, 3 knowledge tools, always
  labeled as general knowledge. 18 tests (`test_knowledge.py`).
- **Phase AI-6 (done):** RAG pipeline (`ai/services/rag/`: loaders →
  chunker → embeddings → local vector store → retriever), indexed with
  `python -m ai.services.rag.ingest`, 2 RAG tools. 32 tests
  (`test_rag.py`).
- **Phase AI-7 (done):** LLM services (`ai/services/llm/`): mock,
  Anthropic, and OpenAI-compatible (`LLM_BASE_URL` for e.g. Gemini),
  shared JSON/structured output with one correction retry, provider
  error reasons shown with the API key removed. 30 tests (`test_llm.py`).
- **Phase AI-8 (done):** Chatbot Agent (`ai/agents/chatbot/`). One
  message = PLAN (the LLM picks tools from the registry as `ToolPlan`
  JSON) → ACT (the agent runs them; unknown tools, unknown/missing
  arguments and repeated calls become failed `ToolResult`s the model
  sees, never exceptions; at most `max_rounds` rounds and
  `max_tool_calls` calls) → ANSWER (the LLM writes the reply from the
  tool results only). `source_type`, `sources` and `data_available` on
  the `ChatResponse` are decided in code from which tools actually
  returned data - never by the model: hospital-data tools →
  `structured_data`, knowledge → `general_knowledge`, RAG →
  `rag_document` (plus the cited document ids), several → `mixed`,
  nothing → `unavailable`. Accepts an optional `device_id` (chat opened
  from a device) and conversation history, matching the mobile app's
  `AiRequest`. `chat()` returns a `ChatResponse`; `run()` returns the
  common `AgentResult` and never raises. Prompts live in
  `ai/prompts/chatbot/*.md`. `ToolRegistry.describe()` now also lists
  each tool's required parameters. 21 tests (`test_chatbot.py` + 1 in
  `test_tools.py`).
- **Phase AI-8.1 (done):** chatbot hardening.
  - *Untrusted text:* the user's message, earlier turns and every tool
    result sit in labelled blocks with a random per-request boundary
    (`ai/agents/untrusted.py`); rules live only in the system prompt;
    earlier turns are context, never a source of facts; planning rounds
    see tool results with all free text removed.
  - *Permissions and validation:* `allowed_tools` limits what the agent
    may call (others are `PERMISSION_DENIED`, and are not even offered);
    every call's arguments are validated before the tool runs
    (`ai/tools/validation.py`: ids, types, ISO dates, enum values,
    numeric ranges such as `limit` 1-100) - this is input checking, not
    hospital-level authorization.
  - *Error categories:* every `ToolResult` has an `error_code`
    (`DATA_NOT_FOUND`, `INVALID_INPUT`, `PERMISSION_DENIED`,
    `TOOL_EXECUTION_ERROR`, `SERVICE_UNAVAILABLE`; agents add
    `DATA_CONFLICT`). If lookups fail and no data comes back, the chatbot
    returns a fixed "could not retrieve" reply without asking the model.
  - *Conflicts:* values cached on a device record (next maintenance due
    date, current risk level) are cross-checked in code against the
    schedule / latest assessment, and a schedule's last-performed date
    against the full history (`ai/agents/chatbot/consistency.py`).
    Conflicts and unconfirmed values are listed in `ChatResponse.issues`,
    given to the model, and appended to the reply if it didn't state them.
  - 78 new tests (`test_chatbot_security.py` + 41 in `test_tools.py`).
- **Phase AI-9 (done):** identity, authorization and agent architecture.
  - `ai/security/`: `AuthContext` (immutable, validated: user, organization,
    per-hospital permission grants, active hospital, expiry, correlation id)
    and `TrustedAuthContext`, which only a verifier can create. The backend
    signs contexts with Ed25519; the AI holds only the public key
    (`AI_AUTH_PUBLIC_KEY_FILE` - no key configured = every request refused).
  - `AuthorizationEngine`: deny by default, explicit permission codes
    (`ai/security/permissions.py`), hospital scope from the trusted
    context only; a hospital id from the LLM is a request, checked and
    never trusted; spanning hospitals needs `cross_hospital:read`.
  - Tool permission matrix for all 47 tools (`tool_policies.py`); every
    execution goes through `ToolRegistry.session(context).execute(...)`
    and runs on a `ScopedDataProvider` that only returns the authorized
    hospitals' records. Unscoped `registry.call()` is refused unless a
    registry is built with `allow_unscoped_calls=True` (tests only).
  - `ai/agents/`: `AgentSpec` / `AgentRegistry` / `Orchestrator`
    (per-request agents, immutable tool sessions, timeouts, structured
    `ExecutionStatus`), and `ai/integration/handler.py` - the one entry
    point for the backend (`handle(payload, auth_token)`).
  - Security events on logger `imedora.ai.security` with correlation ids.
  - Mock records now carry `hospital_id` / `organization_id`.
  - 117 new tests (`test_auth_context.py`, `test_authorization.py`,
    `test_agent_architecture.py`).
  - Isolation still depends on the backend and database: see the AI-9
    report.
- **Phase AI-10 (accepted - AI-10 through AI-10.4 committed as `b6c574b`;
  acceptance was still pending when this entry was first written):**
  grounded answers and anti-hallucination checks (`ai/grounding/`,
  internal - the public `ChatResponse` is unchanged). Delivered as AI-10
  and four corrective sub-phases (AI-10.1 - AI-10.4) below.
  - After the model answers, the reply is checked in code, sentence by
    sentence, against the evidence of that request: database records from
    the AI-9 tool session, retrieved document passages, the knowledge base,
    the lookups that were made, and the conversation. No tool and no model
    is called by the check, so it cannot widen scope or be steered by text.
  - Checked: dates (matched to the kind of date: due / last performed /
    warranty / installation / created / resolved / assessed; times compared
    in the stated timezone), numbers with units (exact conversions only;
    months, years and temperatures are never converted; rounding to the
    reply's precision is accepted and marked), counts, totals and shares
    recomputed from the lists returned, calculations written in the reply,
    ids, statuses / risk levels / priorities / QA results, "there are no
    ..." statements, document and page citations, and claims that the
    records or a document were consulted.
  - Hospital facts are supported only by records; documents only by a
    retrieved passage that contains the value AND is about the same thing;
    what the user said is `USER_PROVIDED`, never verified; general
    statements are allowed as general knowledge. Conflicts between records
    or between documents are reported with every value, never resolved.
  - The reply is never rewritten: problems are appended as a
    "Fact check (added automatically)" note. The `GroundingResult` (claims,
    evidence references with tool / record / field / hospital /
    organization or document / page / chunk, statuses) is on `ChatTurn`
    and logged as counts only.
  - 68 new tests (`test_grounding.py`, `test_grounding_chatbot.py`).
  - *AI-10 limitations:* the checks are rule-based. A sentence with no
    checkable value (a date, number, id, status, citation, calculation or
    "none" statement) is not verified; paraphrased or implied facts,
    wrong reasoning and wrong advice are not detected; English only.
    Document scoping by hospital/organization is still a backend
    dependency (AI-9).
- **Phase AI-10.1:** grounding reliability and Arabic safety, from the
  AI-10 audit (D1-D12, F1-F5).
  - *Arabic safety:* a reply containing any Arabic-script character
    (Arabic or mixed with English) gets no automatic verdict at all, and a
    fixed bilingual "not checked automatically" note when the request used
    records/documents or the reply has digits or ids. Extraction is
    ASCII-only, so Arabic-Indic digits, ٫ and ٪ are never parsed.
  - *Numbers:* a number is verified only by the field the sentence names,
    by an explicit non-count unit (hours, days, %...) against a value the
    records hold, or as a count of the same thing ("3 open tickets" is
    never a count of devices). Digits inside text count only with their
    label ("Room 201"). Tool arguments and their echoes (`filters_applied`,
    `min_tickets`, `limit`, `within_days`...) are never evidence.
  - *Records and dates:* "it" refers to the device named before (else the
    device the chat was opened from); an unnamed subject with disagreeing
    records is ambiguous. Calibration/inspection due dates are distinct
    from maintenance due dates; a bare year is checked against the
    record's date of that kind; "current risk" is the latest assessment;
    maintenance records are no longer typed as tickets; ids without digits
    returned by the request (`part-filter`) are recognised.
  - *"There are none":* needs a successful lookup that covered the device
    (device-specific or a complete list - not a search or a capped list)
    AND a record of the request showing the device is in the user's
    hospitals. Tool arguments alone never suffice; out-of-scope devices
    (which AI-9 answers with an empty list) stay unverified.
  - *Whole reply:* a conflict counts as reported when all its values
    appear anywhere in the reply; a reply giving two values for the same
    record field is flagged as contradicting itself. "As you mentioned X"
    no longer hides a contradiction unless the sentence distances itself.
  - *Provenance:* document references keep retrieval score, query and a
    cleaned title; every retrieved document is listed; document ids are
    valid citations (an unretrieved `doc-...` id is a fabricated source).
  - *Other:* UTC offsets are converted, named local zones are left
    unchecked, rate units (mL/h) are never matched to plain volumes,
    ambiguous slash dates (01/12/2026) get a note, shares do not span
    clauses. The answer prompt no longer claims every reply is checked.
  - Tests: `test_grounding_regressions.py` (69), `test_grounding_tools.py`
    (137: every registry tool on its real output, through the AI-9
    session).
- **Phase AI-10.2:** subject resolution, units and hospital counts.
  - "It" / "the device" is the device named before (in the reply, the
    question, then earlier turns), else the device the chat was opened
    from; records can be named by name ("the HEPA Filter"). When several
    devices could be meant and disagree, statuses, dates and numbers are
    all flagged as ambiguous.
  - A measured value (hours, days, %) is verified only with its unit
    stated ("The MTTR is 48" -> missing unit); counts need none.
  - Hospital counts ("12 ventilators in the ICU") are recounted only from
    a complete list returned by the AI-9 session whose filters match what
    the sentence counts; another tenant's hospital is never counted.
  - Tests: `test_grounding_ai102.py` (36).
- **Phase AI-10.3:** per-device binding and context.
  - "DEV-010 and DEV-011 are active" is checked against each device's own
    records; one device never validates another.
  - A device named earlier whose records were not returned for this
    request makes "it" UNVERIFIABLE - it is never silently replaced by
    the opened device; several such devices -> AMBIGUOUS.
  - Units must match the named field's dimension (incompatible and
    unrecognised units are rejected); hospitals are identified only
    through records inside the trusted scope; unknown places, unverifiable
    department/status/risk filters and search counts are UNVERIFIABLE.
  - Tests: `test_grounding_ai103.py` (34).
- **Phase AI-10.4:** the two false-VERIFIED defects of the AI-10.3 audit.
  - Joint counts: "together / combined / in total" is the sum across the
    devices, "each / both" is checked per device, and a plain joint count
    ("DEV-010 and DEV-011 have 2 open tickets") is AMBIGUOUS. Per-device
    counts come only from complete lists (a confirmed device with no
    matching record counts as 0); searches and analytics totals are
    never added up.
  - Identifying the subject is not verifying the claim: a sentence is
    graded on its claim checks, and a qualifier IMedora does not record
    ("operational", "broken", "new", "overdue") is UNVERIFIABLE - it is
    not mapped to a status. Log summaries count verified ids as
    `subject_identified`, not `supported`.
  - Tests: `test_grounding_ai104.py` (50, including the final user-visible
    answer through the backend entry point).
- *What the final answer guarantees:* the model's text is kept exactly as
  written (no rewriting has been approved); every flagged claim -
  contradicted, misattributed, ambiguous, unverifiable, unsupported - gets
  a line in the "Fact check (added automatically)" note with its real
  status. The answer body can therefore still contain a wrong sentence,
  followed by the note that marks it. The public status stays `SUCCESS`
  and the public contract has no per-claim verdicts, so a client can only
  detect a flagged answer through the note.
- *Known limitations (AI-10 as a whole):* rule-based and English-only
  (Arabic/mixed replies are left unchecked with a note); sentences with no
  recognised claim pattern are not checked (they are graded UNVERIFIABLE
  internally, but get no note); qualifier synonyms are not interpreted
  ("operational" is not read as "active"); places are only recognised when
  capitalised after "at/in/within/across"; record names must be written as
  stored; joint counts are limited to records (tickets, assessments,
  calibrations, maintenance events); document relevance is word overlap;
  document isolation by hospital/organization is still a backend
  dependency.
- *Real-model validation: NOT done.* All grounding results above come from
  a scripted mock model with real tools on mock data. A real-provider
  procedure exists but has not passed (the configured provider account had
  no credit when it was attempted):

      AI_ENV_FILE=<absolute path to ai/.env> IMEDORA_REAL_MODEL_TEST=1 python -m pytest ai/tests/test_real_model_integration.py -v -rs

  It is skipped by default and fails (never skips) if the provider
  errors. Since AI-11.1 the test suite runs with `AI_ENVIRONMENT=test`,
  which reads no env file: `AI_ENV_FILE` (or the settings exported in
  the shell) is **required** - without it the model is the mock and the
  test fails on purpose. (Before AI-11.1 this procedure read the `.env`
  of the working directory - the root `.env` from the root - not
  `ai/.env`.)
- **Phase AI-11.1:** configuration resolution, secret protection and
  production guard (`ai/runtime/`, `ai/config.py` - changed with explicit
  approval - and `ai/tests/conftest.py`; `ai/security/`,
  `ai/integration/`, `ai/grounding/` and the public contracts are
  unchanged).
  - *Resolution*: one rule ("Which `.env` is read" above), decided in
    `ai/runtime/environment.py` (pure: no `ai.config` import) and applied
    in `ai/config.py` - dependencies run one way, `config ->
    runtime.environment -> runtime.errors`. Nothing is mutated at
    runtime: no class configuration, no process environment (a first
    version changed `AISettings.model_config["env_file"]` at startup; the
    AI-11.1 review removed it - it was process-global, order-dependent
    and not thread-safe). `get_settings()` stays an `lru_cache`; the
    startup and, in production, the factories refuse cached settings
    that no longer match a fresh load (`SETTINGS_MISMATCH`, e.g. loaded
    as development before `AI_ENVIRONMENT=production` was set).
  - *Secret protection*: `llm_api_key` is a `SecretStr`, masked in
    `repr`/`str`/f-strings/logging, `model_dump()` and
    `model_dump_json()`; `llm_api_key_value()` unwraps it only where the
    provider SDK is created. `hide_input_in_errors` keeps rejected values
    out of pydantic errors, and `get_settings()` raises
    `INVALID_SETTINGS` naming the variables only, with no chained error.
  - *Guard* (`guard.py`): with `AI_ENVIRONMENT=production` the startup
    refuses mock LLM / data / embedding providers, placeholder model
    names, a missing `LLM_API_KEY`, a missing `AI_AUTH_PUBLIC_KEY_FILE`,
    the local test issuer, an injected verifier, an unselected `.env`
    that defines AI settings, and a document index built with mock (or
    different) embeddings - all checked before anything is built, then
    again on the built instances, identified by exact class against an
    allow-list. An unknown `AI_ENVIRONMENT` value is an error.
  - *Other entry points* (`build_request_handler`, `build_chatbot_agent`,
    `get_llm_service`, `get_data_provider`, `build_embedding_service`,
    scripts): in production the three factories refuse a mock setting
    and settings that differ from a fresh load, and the
    mock classes refuse to be constructed at all (`__new__`, so
    subclasses too) - a mock cannot be injected into
    `build_request_handler(llm=..., provider=...)` either.
  - *Diagnostics* (`startup.py`, logger `imedora.ai.runtime`): one line
    with the environment, env-file source, provider settings and
    implementation classes, a sanitised model id, the endpoint host only,
    embedder identifiers, guard result and violation codes. Never keys,
    tokens, URLs with credentials, or environment dumps.
  - **Production is still refused today:** no production `DataProvider`
    exists (the backend is not built) and the shipped document index uses
    mock embeddings. The guard reports exactly that.
  - *Verifier injection (fixed in AI-11.2, review M-2):* in production
    `AIRequestHandler` - and therefore `build_request_handler()` - accepts
    only the verifier `build_trusted_verifier()` built from `AI_AUTH_*`
    settings (`UNTRUSTED_VERIFIER` otherwise, before anything is built);
    a test issuer's, a lenient, a bare AI-9 (no replay protection), a
    wrapped or a subclassed verifier is refused. Without a verifier,
    `build_request_handler()` builds that configured one, never the bare
    AI-9 verifier. It still skips the startup's settings and index checks:
    services use `build_guarded_request_handler()` or `python -m ai.service`.
  - *Residual:* only the API key is a secret type. `llm_base_url` and
    `backend_api_base_url` are plain strings (diagnostics log the host
    only); `llm_api_key_value()` and `get_secret_value()` return the key
    by design; pickling a settings object keeps the key.
  - Tests: `test_runtime_config.py` (154; the six former strict `xfail`
    leak tests now pass unchanged).
- **Phase AI-11.2:** HTTP service entry point (`ai/service/`, FastAPI +
  uvicorn, pinned) on top of the unchanged AI-9 handler and the AI-11.1
  guarded startup.
  - `POST /internal/v1/chat`: header `X-IMedora-Context: <AI-9 v1 token>`,
    body `{"question", "device_id"?, "history"?, "agent"?}`, reply
    `OrchestrationResult.public_dict()` (unchanged). HTTP status: 200
    (SUCCESS / NOT_FOUND / DATA_CONFLICT), 400 invalid input or scope
    fields in the body, 401 missing/invalid/expired/replayed context, 403
    denied, 413 body too large (default 256 KiB, checked on the bytes
    received), 415 not JSON, 502 tool error, 503 timeout / busy / not
    ready / replay storage full, 500 generic. Every response has a
    server-generated `X-Request-ID`; `X-Correlation-ID` is the trusted
    token's. No tracebacks, `/docs` and `/openapi.json` are disabled.
  - `GET /health/live` (process up), `GET /health/ready` (guarded startup
    passed, verifier configured, replay storage has room, not shutting
    down). Neither exposes configuration.
  - Startup = the AI-11.1 guarded startup (fail fast; production refuses
    mocks, an injected verifier, missing keys, a mock document index).
    *Slow-sender protection (M-2)*, three layers:
    1. connection: a connection that keeps the server waiting on its peer
       is closed after `AI_HTTP_HEADER_TIMEOUT_SECONDS` (default 5):
       request headers not complete (also idle connections and the next
       request on a kept-alive connection), or - review H-1 - a request
       already answered before its body was read (401, 413, 415, 408, 503,
       a route without a body) whose body is still pending; later bytes
       never restart the deadline (`ai/service/protocol.py`; uvicorn alone
       has neither deadline). uvicorn limits open connections
       (`AI_HTTP_MAX_CONNECTIONS`, 64).
    2. admission: the context token is fully verified FROM THE HEADER
       (canonical form, AI-9 signature/issuer/audience/expiry, not already
       used) before a slot is taken or a body byte is read
       (`ReplayGuardVerifier.admit`). Unauthenticated peers get 401 and
       never hold a slot. No slot free: 503, the token is NOT used up (the
       caller may retry with it).
    3. slot + claim (review M-1): an admitted request takes one of
       `AI_HTTP_MAX_CONCURRENT_REQUESTS` slots and its token is consumed
       at that moment (`ReplayGuardVerifier.claim`), so a request that then
       fails (415, 413, 408, invalid JSON, client gone) cannot be repeated
       with the same token to hold a slot again; the handler's `verify()`
       redeems the claim exactly once, re-running every check.
    4. body: it must arrive within `AI_HTTP_BODY_READ_TIMEOUT_SECONDS` (408)
       and within `AI_HTTP_MAX_BODY_BYTES` (413); an incomplete body (client
       gone) is 400; the slot is released on every path exactly once.
    Residual: a holder of valid signed tokens (i.e. the backend) can still
    occupy a slot for up to the body deadline - once per token. Agent and HTTP timeouts;
    graceful shutdown closes the worker pools. The access log records the
    route template (or the re-quoted raw path), never the decoded path.
  - *Key rotation* (`ai/runtime/trust.py`): `AI_AUTH_PUBLIC_KEY_FILE`
    (current) plus optional `AI_AUTH_PREVIOUS_PUBLIC_KEY_FILES`
    (comma-separated, at most 3). Same v1 protocol; only a signature
    failure moves on to the next key. Absolute paths to Ed25519 PUBLIC
    keys only - a relative path, a private key or another key type stops
    startup with `AUTH_NOT_CONFIGURED`.
  - *Canonical tokens*: the AI-9 verifier tolerates surrounding
    whitespace and lenient base64, so different strings could verify as
    the same token (found by the AI-11.2 audit: replays over real HTTP
    with a trailing `\xa0`/`\x85` byte or altered unused signature bits).
    The service accepts exactly one representation - base64url without
    padding, nothing around it, every segment re-encoding to itself - and
    refuses anything else before verification (`non-canonical token`).
    This is the encoding the AI-9 contract already specifies.
  - *Replay protection*: each token is accepted once. Its identity is the
    SHA-256 of the exact signed portion (`v1.` + payload), never the raw
    token string; the digest is kept until the token's `expires_at`,
    atomically, in bounded storage (`AI_AUTH_REPLAY_CACHE_MAX_ENTRIES`,
    full -> 503, fail closed). Tokens are refused from `expires_at` on (the AI-9
    30-second post-expiry tolerance is not applied). **Limits:** the
    storage is in ONE process's memory - no protection across processes,
    workers, containers or replicas, and none across a restart (a token
    captured before a restart can be used once more until it expires).
    Hence one uvicorn worker per instance. The backend must sign a new
    token for every HTTP request, including retries.
  - *Docker*: `ai/Dockerfile` (production by default, non-root, read-only
    files, one worker, no key or `.env` in the image - `/.dockerignore`).
    `docker-compose.yml`: no service receives the root `.env`; frontend
    gets nothing, backend an allowlist (`DATABASE_URL`, `AI_SERVICE_URL`,
    `AI_CONTEXT_PRIVATE_KEY_FILE` - its own signing key, mounted read-only; see
    `docs/api/ai-service-contract.md` for the backend side, integrated with B9).
    The ai service reads its configuration (LLM key included) ONLY from
    the dedicated, gitignored `deploy/ai/.env` (template
    `deploy/ai/env.example`); nothing AI-related is interpolated from the
    root `.env`, and `AI_ENVIRONMENT=production` and the key path are
    fixed. No published port (backend-only `ai_internal` network), the
    backend's public key (`deploy/ai/keys/backend_context_public.pem`)
    mounted read-only as a single file, read-only root filesystem,
    `cap_drop: ALL`. Requires Compose v2.24+.
    **Docker has NOT been built or run**: the dev machine has no Docker,
    no WSL and virtualization disabled in firmware. Validated instead,
    and labelled as such: the build context computed from
    `.dockerignore` (no `.env`, key or secrets file reaches it or the
    image), and the image's CMD run as a process on an image-equivalent
    copy of the files with the compose/Dockerfile environment
    (production refuses the shipped template, mocks, and today's missing
    data provider / embeddings / mock index; test mode serves, rejects,
    shuts down gracefully, logs no secrets). The image does not install
    `sentence-transformers`, so `EMBEDDING_PROVIDER=local` cannot work in
    it as built.
    **User action:** move the AI settings (`LLM_*`) out of the root `.env`
    into `deploy/ai/.env` (containers) or `ai/.env` (local development);
    they are no longer read from the root `.env` by anything in the AI path.
  - *Security audit log* (`ai/security/audit.py`, AI-9 file changed with
    explicit approval): every `log_security_event` value is escaped
    centrally (`\\`, `=` -> `\x3d`, `\n`/`\r`/`\t`, other control, format
    and separator characters -> `\xNN`/`\uNNNN`, capped at 200 chars), so
    a client-chosen JSON key or an LLM-chosen tool name can never end the
    line or forge a `key=value` field. `ai/integration/handler.py` (also
    approved) repeats only well-formed unknown field names and counts the
    rest. Event names, codes, levels and the structured `extra` shape are
    unchanged.
  - *Fail-closed guard*: a missing, blank, oversized or non-text token is
    always refused, even if the wrapped verifier would accept it, and only
    a verifier-minted `TrustedAuthContext` is ever accepted.
  - Not changed: the AI-9 token format and cryptography,
    `ai/security/verification.py`, the authorization engine, scoping,
    `ai/grounding/`, the orchestrator, tools, `ChatResponse`, `public_dict`.
  - Deferred (documented, not in AI-11.2): distributed replay storage,
    Docker secrets instead of an env file (values in `deploy/ai/.env`
    appear in `docker inspect`), runtime-only image requirements and a
    digest-pinned base image, PEM-independent duplicate-key comparison,
    orchestrator pool sizing, real providers and embeddings.
  - Tests: `test_trust.py` (72), `test_http_service.py` (80),
    `test_deployment_config.py` (14), `test_security_audit_log.py` (37).
- **AI independent completion sprint (2026-11-28):**
  - Arabic Proofreading Agent `arabic_proofreader` (ARCH-1) in the existing agent
    system: no tools, new permission `instructions:proofread`, deterministic
    checks plus an optional local-model review validated in code, proposals only
    (`docs/ai/arabic-proofreading-agent.md`).
  - RAG index integrity manifest and `--verify`; duplicate files indexed once;
    reproducible EN/AR retrieval smoke check (`docs/ai/embedding-evaluation-status.md` §6-7).
  - Local OpenAI-compatible path: `max_tokens` for local servers, `<think>` removal,
    locality check, `python -m ai.services.llm.check`.
  - httpx log lines no longer carry query strings, whatever the entry point.
  - Tests: `test_arabic_proofreading.py` (57), `test_rag_integrity.py` (11),
    `test_local_llm.py` (14), `test_ai_log_redaction.py` (7), `test_retrieval_smoke.py` (2).
- **Quality & Verification Layer, QVL v1 (2026-12-08):** `ai/quality/` gives every chatbot
  reply a deterministic outcome - `PASS`, `REVIEW_REQUIRED` (reply shown with a "has not been
  verified" notice) or `BLOCK` (reply withheld, fixed message) - from the existing grounding
  results, consistency issues and a re-check of every evidence record's hospital/organization
  scope against the signed context. Worst rule wins; versioned rule catalogue (`qvl-1.1`,
  `QVL-*` ids); no model, backend or tool call; fails closed. Additive
  `ChatResponse.verification`, forwarded by the backend (missing -> `REVIEW_REQUIRED`).
  `docs/ai/quality-verification-layer.md`. Tests: `test_qvl_rules.py`, `test_qvl_scope.py`,
  `test_qvl_gate.py`, `test_qvl_chatbot.py`, `test_qvl_contract.py`; baseline plugin
  `ai/tests/qvl_baseline.py`.
- **Citations and written numbers in document answers (2026-12-31):** a quoted text of three words or more is accepted only
  word for word from a retrieved passage of the cited document, and as the *name* of a source only when it is that page's
  printed title. Numbers written as words ("two years") are checked like digits; when documents are the only source, every
  sentence with a number is checked against them, and a reply of which only the source could be checked is `REVIEW_REQUIRED`
  (`QVL-GRD-007`). The log line has fixed reason codes, never text. *Limits:* a value that the layout of a PDF separates from
  its label stays unverified; statements without a number are not understood. A question about a product model ("Perseus
  A500") for which the model planned no document search gets one in code. Tests: `test_document_citations.py`,
  `test_product_questions.py`.
- **Records that could not be read (2026-12-31):** when a question asks for hospital records, the lookup is refused or switched
  off, and only documents (for stock: or general knowledge) are found, the reply is a fixed message. Before, the model could
  conclude "there is no such device". `test_closed_records.py`.
- **Phase AI-11 – AI-12 (next):** Knowledge, Analytics and Report agents;
  orchestrator routing by intent.
- **Phase AI-13:** evaluation framework.
- **Phase AI-14:** CLI.
- **Phase AI-15:** final integration test.

**`pytest ai` on 2026-11-28: 2417 passed, 12 skipped** (5 opt-in real-provider
tests that call a paid API; 5 opt-in real-model xling tests and 1 scipy test that
pass in the evaluation venv; 1 symlink test this Windows account cannot run), no
external services required. (The earlier count of 1206 predates AI-11.2 and xling.) Passing
tests show what the code guarantees with a scripted mock model; they do
not show how a real model behaves.
