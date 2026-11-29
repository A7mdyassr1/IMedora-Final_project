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

**0. Confirm the duplicates yourself — key names only, never values** (PowerShell, repository root):

```powershell
$names = { param($f) Get-Content $f | Where-Object { $_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=' } | ForEach-Object { $Matches[1] } }
$root = & $names .env; $ai = & $names ai\.env
"In both files:        " + (($root | Where-Object { $ai -contains $_ }) -join ', ')
"AI keys in root .env: " + (($root | Where-Object { $_ -match '^(LLM_|EMBEDDING_|DATA_PROVIDER$|BACKEND_API_|VECTOR_STORE_TYPE$|RAG_|AI_DATA_DIR$|MOCK_EMBEDDING_)' }) -join ', ')
```

1. For each AI key listed in the root `.env`, make sure `ai/.env` holds the value you want, then **delete the line
   from the root `.env`**. The AI keys are the `LLM_*`, `EMBEDDING_*`, `DATA_PROVIDER` and `BACKEND_API_*` settings
   and the RAG settings. For containers the same keys go in `deploy/ai/.env` (template `deploy/ai/env.example`).
2. The root `.env` keeps only `DATABASE_URL`, the backend settings (`JWT_SECRET_KEY`, `ACCESS_TOKEN_EXPIRE_MINUTES`,
   `AI_SERVICE_URL`, `AI_CONTEXT_*`, `AI_DATA_*`, …) and, optionally, `TEST_DATABASE_URL`.
3. Check: run the snippet again (the second line must be empty). Then start the AI in development
   (`python -m ai.service` with `AI_AUTH_*` configured): no `env_file_ignored` warning for the root `.env`.

The backend stays independent: no backend module reads `LLM_*` / `EMBEDDING_*` (verified with a search of
`backend/` and `database/`), and its settings ignore unknown keys. After step 1 the backend tests no longer load
an LLM key into their process.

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

## Recommendation for this machine (checked 2026-11-27, re-checked 2026-11-28)

| Resource | Measured |
|---|---|
| GPU | NVIDIA RTX A3000 Laptop GPU, **6 GB VRAM** (driver 580.92) |
| RAM | 15.2 GB total (2.6 GB free on 2026-11-27, 3.7 GB on 2026-11-28, with the IDE and test runs open) |
| CPU | Intel i7-11850H, 8 cores / 16 threads |
| Disk | C: 84 GB free, D: 224 GB free (2026-11-28) |
| Local LLM runtime | **none installed**; nothing listening on 11434 / 8080 / 1234 |

**Model: `Qwen/Qwen3-4B-Instruct-2507`, 4-bit GGUF (Q4_K_M, about 2.5 GB)** — Apache-2.0, 4.0 B parameters
(verified on the Hugging Face Hub). Why:

- It fits entirely in 6 GB VRAM with room for an 8–16k context, so answers stay fast and RAM stays free for the
  backend, the embedder and the database.
- It is the **non-thinking** variant. The thinking Qwen3 models emit `<think>…</think>` text. Our JSON tool-plan
  parser (`ai/services/llm/common.py`, `extract_json_object`) takes the first `{` it sees, and the reasoning text
  would also reach users. Avoid thinking variants unless thinking is switched off on the server.
- Qwen3 is a multilingual family. **Its Arabic answer quality has not been measured here**: test it with the
  pilot questions before relying on it.

**Options compared** (license, size and languages from the Hugging Face Hub on 2026-11-28; Q4_K_M sizes are
approximate; speed and answer quality were **not measured** on this machine):

| Model | Params | License | Arabic | Q4_K_M | Fits 6 GB VRAM | Notes |
|---|---|---|---|---|---|---|
| **Qwen3-4B-Instruct-2507** | 4.0 B | Apache-2.0 | multilingual family | ~2.5 GB | yes, with context | non-thinking; recommended |
| Phi-4-mini-instruct | 3.8 B | MIT | listed (`ar`) | ~2.5 GB | yes | alternative if Qwen's Arabic disappoints |
| Gemma-3-4b-it | 4.3 B | Gemma terms (gated) | multilingual | ~2.6 GB | yes | custom license with use restrictions; multimodal |
| Llama-3.2-3B-Instruct | 3.2 B | Llama 3.2 license (gated) | **not** among its 8 listed languages | ~2.0 GB | yes | not suitable for Arabic users |
| Qwen2.5-7B-Instruct | 7.6 B | Apache-2.0 | multilingual family | ~4.7 GB | barely; context spills to RAM | slower; only if 4 B quality is not enough |

Larger option, if answer quality is not enough: `Qwen/Qwen3-8B-GGUF` Q4_K_M (about 5 GB). It is tight in 6 GB VRAM
(part of the context spills to RAM), and it is a thinking model, so thinking must be disabled on the server.

**Server: Ollama** (Windows-native installer with CUDA support, OpenAI-compatible `/v1` endpoint). llama.cpp's
`llama-server` is the alternative if you want a single portable binary.

### Steps (yours: they install software and download about 2.5 GB)

```powershell
# 1. install Ollama from https://ollama.com/download (Windows), then:
ollama pull hf.co/unsloth/Qwen3-4B-Instruct-2507-GGUF:Q4_K_M
ollama run hf.co/unsloth/Qwen3-4B-Instruct-2507-GGUF:Q4_K_M "Reply with the word ready"   # loads it once
```

```ini
# 2. ai/.env
LLM_PROVIDER=openai
LLM_BASE_URL=http://127.0.0.1:11434/v1
LLM_MODEL=hf.co/unsloth/Qwen3-4B-Instruct-2507-GGUF:Q4_K_M
LLM_API_KEY=local-placeholder
```

```powershell
# 3. connection check (one short request; refuses mock and hosted providers, prints no key or settings)
.venv\Scripts\python.exe -m ai.services.llm.check
```

**Status: not tested against a real server.** No local runtime is installed, and installing one (system software
plus about 2.5 GB of weights) is your decision. The inference path itself is covered by tests with a fake
OpenAI-compatible client (`ai/tests/test_local_llm.py`).

### The local inference path (implemented 2026-11-28)

`LLM_PROVIDER=openai` with `LLM_BASE_URL` set is the local OpenAI-compatible path (Ollama, llama.cpp `llama-server`,
LM Studio). The provider interface and the mock-based tests are unchanged.

- **Bounded answers:** with `LLM_BASE_URL` set, every request carries `max_tokens = LLM_MAX_TOKENS` (default 1024);
  the official OpenAI API path still sends none (its newer models refuse it). A caller's own limit wins.
- **Reasoning text removed:** leading `<think>…</think>` blocks are stripped before the answer is used, so a thinking
  model's reasoning neither reaches users nor confuses the JSON parser. A reply that is only an unfinished `<think>`
  block is an error ("empty answer"). Streaming (`stream()`) does not strip it; no agent streams today.
- **Locality** (`ai/services/llm/locality.py`): `localhost`, loopback, private and link-local addresses and single-label
  host names (compose services such as `ollama`) count as local. It decides whether the Arabic Proofreading Agent may
  send text to the model (ARCH-1c) and whether the connection check may call it.
- **Connection check** (`python -m ai.services.llm.check`): exit 0 answered, 1 call failed, 2 refused (mock,
  hosted without `--allow-remote`, or not configured). It prints provider, model, `scheme://host:port` (never
  credentials in the URL, never the key) and the latency.

### Context window and request deadlines (AI-12 Phase 2)

- **`LLM_CONTEXT_TOKENS`** (default `8192`) is the model's context window in tokens: prompt plus answer. It must equal
  the context the server really loads: Ollama's context length, shown as `context_length` by `GET /api/ps`
  (8192 on this machine on 2026-11-28). Every prompt is budgeted to fit
  `LLM_CONTEXT_TOKENS - LLM_MAX_TOKENS - margin` (3%, at least 256); with the defaults, 6,912 tokens.
  - A value **larger** than the server's context lets prompts through that the server refuses; Ollama 0.40 answers
    HTTP 400 "exceeds the available context size", which the assistant reports as unavailable.
  - A **smaller** value only trims more than needed.
  - Startup refuses a context that leaves fewer than 1,024 tokens for the prompt.
- **Token counts are estimated, not measured.** No tokenizer is installed. The estimate in
  `ai/services/llm/budget.py` was calibrated on Qwen3-4B-Instruct-2507 and is above the real count for every class
  measured: English, Arabic with and without diacritics, digits, JSON, code, symbols, base64 and UUIDs. It
  over-counts English prose by up to about 2×. With another model, check the budget again.
- **Never trimmed:** system rules, the tool list, the access scope, the question and the data checks. A question
  that cannot fit is refused as invalid input. Tool results are reduced structurally first (valid JSON, citations
  kept, omissions marked), then the oldest conversation turns.
- **Request deadline:** a request has one deadline (`AI_HTTP_AGENT_TIMEOUT_SECONDS`). No model or tool call starts
  after it. Each model call's HTTP timeout is limited to the time left. A call that is already running cannot be
  interrupted; it ends at that timeout. On 2026-11-28, Ollama 0.40.19 was observed cancelling its generation task when
  the client closed the connection. That is the server's behaviour and is not guaranteed by the assistant.
- **Retries inside a request:** the SDKs' own retries are off; their waits honour a server's Retry-After, which no
  deadline can bound. A transient failure gets at most **one** retry: a connection error or HTTP 408/409/429/5xx,
  never a timeout. The retry happens only if the server's Retry-After (or a 0.5 s backoff) plus a 1 s minimum call
  still fit in the time left, and a cancel during the wait stops it.
- **A tool call already running** is not interrupted either. The backend data provider checks the deadline before
  each HTTP request it makes, such as further pages or a retry, and limits each request's timeout to the time left.
- **Answer length:** `LLM_MAX_TOKENS` is sent as `max_tokens` to OpenAI-compatible servers and as
  `max_completion_tokens` to the hosted OpenAI API, because that API's current models refuse `max_tokens`. This
  matches the installed SDK; no hosted model was called to confirm it. Anthropic always receives `max_tokens`.
- **Failure causes:** each failed model call is logged with a fixed cause and no provider text: `model_not_found`,
  `unreachable`, `timeout`, `rate_limited`, `auth_or_config`, `refused`, `truncated`, `bad_request`, `server_error`,
  `empty_answer`, `invalid_output`, `deadline` or `prompt_budget`. Clients always get a generic message.

## Embeddings (local)

See `deploy/ai/env.example` and `docs/deployment/README.md` step 4. The embedder now supports a pinned revision,
offline loading and model prefixes (production requires the first two). A candidate index built with
`intfloat/multilingual-e5-small@614241f6…` (the cached, integrity-recorded snapshot) works end to end offline:
`D:\imedora\runtime\ai-data-e5-candidate`, outside the repository. **It is not a production approval**: no model is
approved in `ai/evaluation/xling/model_specs.py` until the P18 evaluation decides.
