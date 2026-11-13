# IMedora AI Subsystem — Local Setup

Independent from the backend (which doesn't exist yet) and from the
database (no direct DB access - everything goes through `DataProvider`).
Works today with zero external services via `MockDataProvider`.

## 1. Install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r ai/requirements.txt
```

## 2. Configure (optional for now)

```bash
cp ai/.env.example ai/.env
```

Every setting defaults to a mock implementation, so this step isn't
required until a real LLM/embedding provider is wired up in a later
phase.

## 3. Run the tests

```bash
python -m pytest ai/tests/ -v
```

## Everyday commands

| Task | Command |
|---|---|
| Run all AI tests | `python -m pytest ai/tests/ -v` |
| Run just one phase's tests | `python -m pytest ai/tests/test_models.py -v` |
| Get a working DataProvider in a script/REPL | `from ai.services.data.factory import get_data_provider` |
| Call a tool by name | `build_registry(get_data_provider()).call("get_device", device_id="dev-001")` |
| Ask the chatbot | `from ai.agents.chatbot import build_chatbot_agent; build_chatbot_agent().chat("Status of DEV-001?")` |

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
- **Phase AI-10 – AI-12 (next):** grounding verification; Knowledge,
  Analytics and Report agents; orchestrator routing.
- **Phase AI-13:** evaluation framework.
- **Phase AI-14:** CLI.
- **Phase AI-15:** final integration test.

**450 tests passing** against the mock implementation, no external
services required. Passing tests show what the code guarantees with a
scripted mock model; they do not show how a real model behaves.
