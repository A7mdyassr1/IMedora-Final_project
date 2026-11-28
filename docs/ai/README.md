# IMedora AI — documentation

| Document | What it covers |
|---|---|
| [`arabic-proofreading-agent.md`](arabic-proofreading-agent.md) | The Arabic Proofreading Agent: scope, checks, model gating, human approval workflow |
| [`embedding-evaluation-status.md`](embedding-evaluation-status.md) | `multilingual-e5-small` candidate: integrity, why no Recall@K / MRR, smoke check, index integrity |
| [`local-llm-configuration.md`](local-llm-configuration.md) | Hardware, recommended local model and server, `.env` migration, connection check |
| [`../api/ai-service-contract.md`](../api/ai-service-contract.md) | Backend ↔ AI HTTP contract, signed context, Decision 7 data token |
| [`../../ai/README.md`](../../ai/README.md) | Local setup, everyday commands, phase history |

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
| Index integrity (no misattributed sources) | `ai/services/rag/vector_store.py` | `test_rag_integrity.py` |

## Integration prerequisites (for the backend / frontend phase — nothing here is integrated)

1. **Proofreading agent:** the backend would have to grant `instructions:proofread` (organization level) to the role
   the owner chooses, send `agent: "arabic_proofreader"`, and pass the `proofreading` reply field through. ARCH-1c
   (data handling) should be decided first if a hosted model is wanted.
2. **Run the 377 backend PostgreSQL tests** (`docs/database/test-database-setup.md`) — they cover the Decision 7 data
   flow the AI depends on.
3. **Grant mapping:** the backend signer (`backend/app/core/ai_context.py`) maps roles to AI permissions; any new AI
   permission needs a backend change and a contract test (`ai/tests/test_backend_context_contract.py`).
4. **A real embedding model and LLM:** production refuses mocks. A reviewed evaluation (embeddings) and a measured
   local model (LLM) are needed before either is enabled.
5. **Docker / Linux:** `ai/Dockerfile` and `docker-compose.yml` have not been built or run on this machine (no engine).
