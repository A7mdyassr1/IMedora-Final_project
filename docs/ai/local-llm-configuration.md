# Local-first LLM configuration — findings and migration plan

Written 2026-11-27 from code and the tracked templates only. **No `.env` file was opened for this document.**

## Where AI settings are read

| Who | Reads | Source |
|---|---|---|
| AI service, development (`AI_ENVIRONMENT` unset) | process environment, then `ai/.env` | `ai/runtime/environment.py` |
| AI service, `test` / `production` | process environment only (`AI_ENV_FILE` may name one file) | same |
| AI container (compose) | `deploy/ai/.env` only, plus fixed values from `docker-compose.yml` | `docker-compose.yml` |
| Backend | process environment, then the **root** `.env` | `backend/app/core/config.py` |
| Backend tests | the **root** `.env`, loaded into the test process | `backend/tests/conftest.py` |
| Database scripts / Alembic | the **root** `.env` | `database/…`, `database/migrations/env.py` |

The AI never reads the root `.env`. In development it warns (`env_file_ignored … keys=…`) when another `.env`
defines AI settings, and **production refuses to start** (`CONFLICTING_ENV_FILE`, `ai/runtime/guard.py`).

## Duplicate configuration found

From the AI's own startup log in the integration session of 2026-11-27 (key **names** only, never values):
`LLM_API_KEY`, `LLM_MODEL` and `LLM_PROVIDER` are defined in **both** the root `.env` and `ai/.env`.
The root copies are never used by the AI. But they are loaded into the backend's test process and the database
scripts, so an LLM key sits in processes that have no use for it. The tracked root `.env.example` already says AI
settings belong in `ai/.env`.

## Migration (by the owner of the `.env` files — not automated)

1. Keep every `LLM_*`, `EMBEDDING_*`, `DATA_PROVIDER` and `BACKEND_API_*` setting only in:
   - `ai/.env` for local development;
   - `deploy/ai/.env` for containers (template `deploy/ai/env.example`).
2. Delete those lines from the root `.env`. It keeps `DATABASE_URL`, the backend settings (`JWT_SECRET_KEY`, …)
   and, optionally, `TEST_DATABASE_URL`.
3. Check: start the AI in development (`python -m ai.service`, with `AI_AUTH_*` configured). The
   `env_file_ignored` warning for the root `.env` must be gone. In production the same file would have been
   refused.

Nothing else needs to change: no code reads the root copies.

## Local LLM (the local-first default)

Any server that speaks the OpenAI chat-completions API works through the existing OpenAI client (Ollama,
llama.cpp `llama-server`, vLLM, LM Studio, …):

```ini
# ai/.env (development) or deploy/ai/.env (container)
LLM_PROVIDER=openai
LLM_BASE_URL=http://127.0.0.1:11434/v1      # the local server's OpenAI-compatible endpoint
LLM_MODEL=<model name as the server knows it>
LLM_API_KEY=local-placeholder               # required: production refuses an empty key; the OpenAI SDK too
```

- **Paid providers stay optional:** `LLM_PROVIDER=anthropic` or a hosted `LLM_BASE_URL` are opt-in settings; the
  defaults (`mock`) call nothing.
- **Never leave `LLM_API_KEY` unset with `LLM_PROVIDER=openai`:** the OpenAI SDK would fall back to
  `OPENAI_API_KEY` from the environment (a hidden second source). Production already refuses an empty key.
- **In containers**, `127.0.0.1` is the AI container itself. Point `LLM_BASE_URL` at a host or service name the
  `ai` container can reach. `ai_internal` is not an `internal: true` network, so egress works.
- **This machine (checked 2026-11-27):** no local LLM server is listening on the Ollama port, and the GPU is an
  NVIDIA RTX A3000 Laptop GPU (CPU-only torch is installed). Installing and choosing a local model is an
  owner decision: model size versus 15 GB RAM.

## Embeddings (local)

See `deploy/ai/env.example` and `docs/deployment/README.md` step 4. The embedder now supports a pinned revision,
offline loading and model prefixes (production requires the first two). A candidate index built with
`intfloat/multilingual-e5-small@614241f6…` (the cached, integrity-recorded snapshot) works end to end offline:
`D:\imedora\runtime\ai-data-e5-candidate`, outside the repository. **It is not a production approval**: no model is
approved in `ai/evaluation/xling/model_specs.py` until the P18 evaluation decides.
