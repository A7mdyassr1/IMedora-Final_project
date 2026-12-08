# IMedora AI — handover guide

The single entry point for the AI service: what exists, where each topic is documented, how to run and test it,
and what is still blocked outside the AI codebase. Status on 2026-11-29: AI development is closed for the
independent phase. Runtime (Docker / Linux) testing and backend / frontend / Flutter integration come next and are
not done.

| Topic | Document |
|---|---|
| Architecture and agent responsibilities | [this page, below](#architecture-as-implemented) |
| HTTP API: endpoints, schemas, statuses and error codes, ids, timeouts, examples | [`../api/ai-service-contract.md` §7](../api/ai-service-contract.md#7-ai-service-http-reference-ai-side) |
| Backend ↔ AI contract: signed context, data token (Decision 7), backend responsibilities | [`../api/ai-service-contract.md` §1–§6](../api/ai-service-contract.md) |
| Arabic Proofreading Agent | [`arabic-proofreading-agent.md`](arabic-proofreading-agent.md) |
| Answer verification (QVL v1.0): outcomes, rule catalogue, scope check, backend forwarding | [`quality-verification-layer.md`](quality-verification-layer.md) |
| RAG behaviour, limitations and decisions (mock embedder, e5, tenant isolation, cross-lingual) | [`rag-retrieval.md`](rag-retrieval.md) |
| Embedding candidate evaluation status | [`embedding-evaluation-status.md`](embedding-evaluation-status.md) |
| Retrieval benchmark (synthetic, frozen) | [`../../ai/benchmarks/semantic_rag/RESULTS.md`](../../ai/benchmarks/semantic_rag/RESULTS.md) |
| Security model | [this page, below](#security-controls-ai-side) |
| Local development and Ollama | [`../../ai/README.md`](../../ai/README.md), [`local-llm-configuration.md`](local-llm-configuration.md) |
| Testing commands | [below](#testing) |
| Deployment preparation (image, configuration, secrets, health, shutdown, logs) | [`../deployment/ai-service.md`](../deployment/ai-service.md) |
| Known blockers and external dependencies | [below](#known-blockers-and-external-dependencies) |

## Architecture (as implemented)

```
backend --POST /internal/v1/chat (signed context, optional data token)--> ai/service/app.py
   admission: verify the Ed25519 context, claim it once (replay), concurrency slot, body limits
   ai/integration/handler.py: payload fields question / device_id / history / agent only
   ai/agents/orchestrator/orchestrator.py
      1 context check  2 agent selection (explicit `agent` or the default)  3 agent authorization
      4 agent built per request with an immutable ToolSession  5 run with a timeout, never raises
        ├─ chatbot (default)          plan -> tools (each call authorized again) -> answer -> grounding check
        └─ arabic_proofreader         fixed instructions document -> automated checks -> optional local model
```

| Agent | Permission (any of) | Tools | Output |
|---|---|---|---|
| `chatbot` | any hospital read permission, `knowledge:read`, `documents:read` | all 47 read-only tools, each call authorized per user and hospital | `ChatResponse` (message, sources, issues) |
| `arabic_proofreader` | `instructions:proofread` | none | `ProofreadingReport` (proposals for the human proofreader) |

Agent boundaries are enforced in code: an agent's `permitted_tools` is the most it may ever call; the tool session is
bound to the verified context; tool output and user text reach the model only inside untrusted fences; the planning
step sees no free text. Failures are statuses (`DENIED`, `INVALID_INPUT`, `TOOL_ERROR`, `SERVICE_UNAVAILABLE` ...),
never exceptions or empty answers. Bounded execution: chatbot plan rounds, de-duplicated tool calls, per-request
backend call budget (Decision 7), orchestrator timeout (a timed-out agent thread finishes in the background and its
result is discarded), proofreader time budget and stop-after-failure.

## Knowledge base and retrieval

`python -m ai.services.rag.ingest` (sources under `AI_DATA_DIR`: `manuals/`, `sops/`, `documents/`, metadata in
`manifest.json`) validates and loads each file (PDF / TXT / Markdown; unsupported, empty, scanned, password-protected
files are reported, not indexed), chunks it (800 / 120 characters), embeds it, and saves the index. Re-runs skip
unchanged files (fingerprint of bytes + metadata + chunk settings); a different embedder forces a rebuild; files with
identical bytes are indexed once (`duplicates=` in the report). Every save writes `index_manifest.json` last;
`--verify` and every load check it. Experimental indexes live outside the repository (e.g.
`D:\imedora\runtime\ai-data-e5-candidate`, marked `CANDIDATE-NOT-APPROVED.txt`); the committed index
`ai/data/processed/` is the frozen corpus (mock embeddings) and no embedding model is production-approved.

## Security controls (AI side)

| Control | Where | Tests |
|---|---|---|
| Signed, single-use, short-lived context; issuer / audience / keys | `ai/security/verification.py`, `ai/runtime/trust.py` | `test_trust.py`, `test_auth_context.py`, `test_http_service.py` |
| Deny-by-default tool authorization per permission and hospital | `ai/security/authorization.py`, `tool_policies.py`, `scoped_provider.py` | `test_authorization.py` |
| Payload limits (fields, question, history, body size, read deadline) | `ai/integration/handler.py`, `ai/service/app.py` | `test_http_service.py` |
| Prompt-injection boundaries (untrusted fences, planner view) | `ai/agents/untrusted.py` | `test_chatbot_security.py`, `test_arabic_proofreading.py` |
| Concurrency, slow peers, timeouts | `ai/service/app.py`, `protocol.py` | `test_http_service.py` |
| Production refuses mocks and stale settings | `ai/runtime/guard.py`, `startup.py` | `test_runtime_config.py` |
| Logs: metadata only (request id, route template, method, status, duration); no token, key, body, question or query value | `ai/service/app.py`, `ai/security/audit.py`, `ai/security/log_redaction.py` | `test_http_service.py::test_logs_carry_metadata_only`, `test_security_audit_log.py`, `test_ai_log_redaction.py` |
| Index integrity (no misattributed sources); an unusable query embedding is a failed lookup, never "no match" | `ai/services/rag/vector_store.py` | `test_rag_integrity.py` |
| Every one of the 47 tools denied without its own permission, reading no data; agent tool sets | `ai/tools/registry.py` (`ToolSession.execute`, the one entry point) | `test_authorization.py`, `test_arabic_proofreading.py` |
| Internal errors are generic statuses, never the caller's "invalid input" with their text | orchestrator and agents | `test_arabic_proofreading.py`, `test_agent_architecture.py::test_a_crashing_agent_factory_is_contained` |

## Testing

| What | Command (repository root, the repo's `.venv`) |
|---|---|
| The whole AI suite, as accepted (2026-11-29: 2785 passed, 12 skipped) | `python -m pytest ai --ignore=ai/tests/test_semantic_rag_benchmark.py` |
| One component | e.g. `python -m pytest ai/tests/test_arabic_proofreading.py ai/tests/test_authorization.py -q` |
| Type check of changed modules (pyright from its own venv) | `<typecheck venv>/python -m pyright --pythonpath .venv/Scripts/python.exe <paths>` |
| Real-model tests, **local model only** (opt-in; the conftest never reads an env file in `test` mode) | `LLM_PROVIDER=openai LLM_BASE_URL=http://127.0.0.1:11434/v1 LLM_MODEL=qwen3:4b-instruct-2507-q4_K_M LLM_API_KEY=local EMBEDDING_PROVIDER=mock AI_DATA_DIR=<empty dir> IMEDORA_REAL_MODEL_TEST=1 python -m pytest ai/tests/test_real_model_integration.py -v -rs` (5 passed on 2026-11-29) |
| Index check without loading a model | `python -m ai.services.rag.ingest --verify` |

The suite runs with `AI_ENVIRONMENT=test` (no env file, provider variables removed). The semantic benchmark
(`test_semantic_rag_benchmark.py`, `python -m ai.benchmarks.semantic_rag`) is frozen: do not rerun it as part of
routine testing. Never point `AI_ENV_FILE` at a file with a hosted provider key for the real-model tests unless a
paid run is intended.

## Local development and Ollama

Setup and the env-file rules: [`../../ai/README.md`](../../ai/README.md). The local model path (Ollama,
`qwen3:4b-instruct-2507-q4_K_M`, `LLM_PROVIDER=openai` with a local `LLM_BASE_URL`, context window and deadlines,
connection check `python -m ai.services.llm.check`): [`local-llm-configuration.md`](local-llm-configuration.md). The
Arabic Proofreading Agent sends text only to a local model unless `PROOFREADING_ALLOW_REMOTE_LLM=true`.

## Known blockers and external dependencies

Nothing below can be finished inside the AI codebase.

| # | Dependency | Owner | Detail |
|---|---|---|---|
| 1 | Docker / Linux runtime verification | platform | `ai/Dockerfile` and `docker-compose.yml` never built or run here (no engine); checklist in [`../deployment/ai-service.md` §13](../deployment/ai-service.md) |
| 2 | Backend PostgreSQL tests (377) | backend | cover the Decision 7 data flow the AI depends on; need `TEST_DATABASE_URL` ([`../database/test-database-setup.md`](../database/test-database-setup.md)) |
| 3 | End-to-end backend ↔ AI run | backend + AI | contract tests exist on both sides; no run against a real backend and database yet |
| 4 | Document tenant isolation | backend + database, then AI | document registry with `organization_id` / `hospital_ids`; AI-side filter design in [`rag-retrieval.md` §4](rag-retrieval.md) |
| 5 | Embedding model approval (P18) | project owner, reviewers | human-reviewed dataset, approved gates; e5 stays experimental ([`rag-retrieval.md` §3](rag-retrieval.md)) |
| 6 | Cross-lingual retrieval improvement | P18 decision | Arabic → English is the weak case ([`rag-retrieval.md` §5](rag-retrieval.md)) |
| 7 | Production LLM | project owner | production refuses mocks; the local 4B model is validated for safety properties only, not answer quality |
| 8 | Proofreading agent integration | backend | grant `instructions:proofread` to a chosen role, send `agent: "arabic_proofreader"`, pass `proofreading` through; ARCH-1c (data handling) before any hosted model |
| 9 | Grant mapping changes | backend | the signer (`backend/app/core/ai_context.py`) maps roles to AI permissions; any new permission needs a backend change and a contract test (`ai/tests/test_backend_context_contract.py`) |
| 10 | Shared replay store | platform | single use is enforced per AI process; one worker per container until a shared store exists |
| 11 | Hash-locked image dependencies and vulnerability audit; resource limits; log retention | platform | [`../deployment/ai-service.md` §5, §11, §12](../deployment/ai-service.md) |
| 12 | Follow-up suggestions | product decision | `follow_ups` is always `[]` |
| 13 | Mock-index zero-score passages in non-production tests | project owner (threshold decision) | read `score: 0.0` passages as no evidence ([`rag-retrieval.md` §2](rag-retrieval.md)) |
