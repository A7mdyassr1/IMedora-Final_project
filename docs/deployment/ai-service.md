# IMedora AI service — deployment guide

**Status (2026-11-28): prepared, not deployed.** The configuration, image definition and lifecycle code are
covered by offline tests (`ai/tests/test_deployment_config.py`, `ai/tests/test_deployment_preparation.py`,
`ai/tests/test_http_service.py`). **No image has been built and no container has run:** the machine this was
prepared on has no Docker engine, and nothing may be downloaded from it. Every Docker command below is marked
*unverified*; run the checklist in [Runtime verification](#13-runtime-verification-pending) before calling it
deployable.

The AI service is independent: it needs no backend, frontend or database to **start** and answer its health checks.
To answer chat requests it needs a caller that signs a context with the backend's Ed25519 key (in production,
the backend), and with `DATA_PROVIDER=backend` hospital data is read back from that backend
(Decision 7). The whole-system compose setup is in [README.md](README.md); this page is the AI service alone.

Command labels: **verified** - run on the preparation machine (Windows, Python 3.13.15); **covered by tests** - the
behaviour is exercised in-process by the test suite; **unverified** - needs Docker, Linux or network access.

---

## 1. Supported runtime and prerequisites

| | |
|---|---|
| Python | **3.13** (3.13.15 is the only version tested; the image uses `python:3.13-slim`). Older versions are not supported. |
| OS | Linux x86_64 for the container. Development also works on Windows (tested). |
| Processes | **one** uvicorn worker per container (`workers=1`): the replay cache of signed contexts is per process. Scale by containers only once the replay cache is shared (see §12). |
| Model server | external (a local OpenAI-compatible server such as Ollama, or a hosted API). Never inside this container. |
| Embedding model | for `EMBEDDING_PROVIDER=local`: a Hugging Face cache of the pinned model, mounted read-only. Never downloaded at runtime. |
| Document index | built by the `ai-index` job into the `ai_index` volume; **not** part of the image. |
| Backend public key | the backend's Ed25519 **public** key (PEM), mounted read-only. |

## 2. Local development startup

```bash
python3 -m venv .venv
source .venv/bin/activate                     # Windows: .venv\Scripts\activate
pip install -r ai/requirements-dev.txt -r ai/requirements-providers.txt -c ai/constraints.txt
python -m pytest ai -q                        # the AI suite (covered: 2,700+ tests, offline)
python -m ai.service                          # HTTP service on 127.0.0.1:8100 (development: mocks allowed)
```

- The install line is the documented procedure; it was **not re-run** here (no package downloads allowed) - the
  project venv already holds exactly the locked versions.
- Development reads `ai/.env` if it exists (`docs/ai/local-llm-configuration.md`, "Where AI settings are read");
  `AI_ENVIRONMENT=test` or `production` reads no env file, only the process environment.
- Local embeddings in development: `pip install --extra-index-url https://download.pytorch.org/whl/cpu
  -r ai/requirements-embeddings.txt -c ai/constraints.txt`.

## 3. Production configuration

Production is `AI_ENVIRONMENT=production` (the image's default; compose fixes it). At startup the **production
guard** (`ai/runtime/guard.py`) checks the configuration *before building anything* and the process exits instead of
serving (fail closed) when, among others:

- a provider is `mock` (LLM, data or embeddings), or the model name is empty / the mock placeholder;
- `LLM_API_KEY` is empty (a local server needs any non-empty placeholder);
- `BACKEND_API_BASE_URL` is not a plain `scheme://host[:port]` (with `DATA_PROVIDER=backend`);
- `EMBEDDING_MODEL_REVISION` is not a 40-hex commit SHA, or `EMBEDDING_LOCAL_FILES_ONLY` is not `true`;
- `AI_AUTH_PUBLIC_KEY_FILE` is unset or `AI_AUTH_ISSUER` is the local test issuer;
- no document index exists (`RAG_INDEX_MISSING`), it was built with mock embeddings, or with another embedder;
- a `.env` that defines AI settings exists but is not the selected one.

The refusal is one log line, `startup ... production_guard=failed violations=<codes>`, naming settings and codes,
never values. Invalid HTTP or log settings stop `python -m ai.service` with exit code 2 and
`imedora-ai: configuration refused code=INVALID_SETTINGS: ...` (covered by tests).

Where each setting is read:

| Settings | Read from | Template / defaults |
|---|---|---|
| `LLM_*`, `DATA_PROVIDER`, `BACKEND_API_*`, `EMBEDDING_*`, `RAG_*` | process environment (production); an env file only via `AI_ENV_FILE` | `deploy/ai/env.example` |
| `AI_AUTH_*` (issuer, audience, public key files) | process environment | `deploy/ai/env.example`, compose |
| `AI_HTTP_*` (bind, limits, timeouts, shutdown grace) | process environment only | `ai/service/settings.py` |
| `AI_LOG_FORMAT` (`text` / `json`) | process environment only | `json` in the image |
| `AI_ENVIRONMENT` | process environment only | `production` in the image |

Paths: nothing depends on a developer machine. The data directory defaults to the installed package
(`/app/ai/data` in the image); the model cache is `HF_HOME=/models`; the key file path is whatever
`AI_AUTH_PUBLIC_KEY_FILE` says (compose: `/run/imedora/keys/backend_context_public.pem`).

Timeouts that must stay aligned (compose values):

| Setting | Value | Rule |
|---|---|---|
| backend wait for the AI (`AI_SERVICE_TIMEOUT_SECONDS`) | 30 | largest |
| `AI_HTTP_REQUEST_TIMEOUT_SECONDS` / `AI_HTTP_AGENT_TIMEOUT_SECONDS` | 29 / 28 | the AI gives up before the backend does |
| `AI_HTTP_SHUTDOWN_GRACE_SECONDS` | 30 | ≥ the request timeout (a warning is logged at startup otherwise) |
| compose `stop_grace_period` | 40 s | > the shutdown grace, or the platform kills the process mid-drain |

The service defaults (agent 120 s / request 130 s, grace 30 s) are for development; set the values above in any
production deployment.

## 4. Secret management

The service has exactly two secrets-like inputs, and neither belongs in the image or in git:

1. **`LLM_API_KEY`** - only a hosted provider needs a real one. Supply it as a container environment variable from
   the platform's secrets manager (Kubernetes Secret, Docker/Swarm secret exposed as env, cloud secret store...),
   or - with plain compose - in the git-ignored `deploy/ai/.env`. It is held as a `SecretStr`, redacted from
   diagnostics and provider error text, and never logged.
2. **The backend's public key** - not secret, but integrity-critical: mount it **read-only as a single file**.
   The backend's *private* signing key must never be given to the AI container. Rotation: list previous public
   keys in `AI_AUTH_PREVIOUS_PUBLIC_KEY_FILES` (`docs/api/ai-service-contract.md` §6).

Rules that the tests pin: `.env`, `**/.env`, `*.pem`, `*.key`, `*.p12`, `secrets/` and `deploy/` are excluded from
the build context (`/.dockerignore`); `deploy/ai/.env` and `deploy/*/keys/` are git-ignored; the env template has
empty values only. Never create or commit a populated `.env`. The health endpoints return no configuration.

## 5. Dependency installation and locking

Files (all in `ai/`):

| File | Contents |
|---|---|
| `requirements.txt` | runtime, direct dependencies, compatible ranges |
| `requirements-providers.txt` | `anthropic`, `openai` (the OpenAI SDK also drives local OpenAI-compatible servers) |
| `requirements-embeddings.txt` | `torch` (CPU) and `sentence-transformers`, exact versions (the index depends on them) |
| `requirements-dev.txt` | `-r requirements.txt` + `pytest`; never installed in the image |
| `constraints.txt` | **the lock**: exact versions of all 66 direct and transitive packages |

Always install with `-c ai/constraints.txt`. The image does, and ends with `pip check`.

**How the lock was made, and its honest status.** It was produced offline: every version is one installed in a venv
this project was tested with, read from the installed packages' metadata, with the dependency tree walked from the
requirement files and environment markers evaluated for Linux / CPython 3.13. Runtime and test packages come from
the project venv (the full AI suite passed with exactly these); the embedding stack from the venv where the
candidate index was built, with shared packages taken from the project venv after checking every embedding
package's declared requirements accept them. Limits:

- **No hashes** - they need the wheel files, which could not be downloaded. It is not yet a `--require-hashes` lock.
- The versions were installed on **Windows**; Linux wheels of the same versions are expected, not verified. The Linux
  CPU build of torch may declare dependencies the Windows build does not (e.g. `triton`); those would be installed
  unpinned until the hash lock below exists.
- **No vulnerability audit** was possible offline. Pinned does not mean safe.

**Procedure for an approved environment** (Linux x86_64, Python 3.13, registry access; *unverified* here):

```bash
python3.13 -m venv /tmp/lock && . /tmp/lock/bin/activate
pip install pip-tools pip-audit                       # tooling only, in the throwaway venv
# 1. a hash-locked file for the image (runtime + providers + embeddings), from the current lock's versions
cat ai/requirements.txt ai/requirements-providers.txt ai/requirements-embeddings.txt > /tmp/image.in
pip-compile --generate-hashes --strip-extras --constraint ai/constraints.txt \
    --extra-index-url https://download.pytorch.org/whl/cpu -o ai/requirements-image.lock /tmp/image.in
# 2. audit it
pip-audit --requirement ai/requirements-image.lock --require-hashes
# 3. review the diff against ai/constraints.txt (any version change or new package is a reviewed change)
```

Then switch the Dockerfile's install to `pip install --require-hashes --no-deps -r ai/requirements-image.lock`
(pip refuses any package without a listed hash, which closes the "unpinned transitive" gap). Re-run the full AI
suite in an environment installed from that file before adopting it, and record the image digest.

## 6. Container build and startup

Build from the **repository root** (*unverified*):

```bash
docker build -f ai/Dockerfile -t imedora-ai:<version> .
docker build -f ai/Dockerfile --build-arg AI_WITH_EMBEDDINGS=false -t imedora-ai:<version>-no-embeddings .
```

What the image is: `python:3.13-slim`; dependencies from the requirement files under the lock; the `ai` package
only (no tests, evaluation harness, benchmarks, document index, `.env`, keys or models - `/.dockerignore`); runs as
uid `10001` with the application files read-only; `AI_ENVIRONMENT=production`, `AI_LOG_FORMAT=json`,
`HF_HUB_OFFLINE=1`; health check on `/health/ready`; `CMD ["python", "-m", "ai.service"]`.
The source documents of the knowledge base (`ai/data/manuals`, `sops`, `device_knowledge`) are in the image because
the index job reads them; they are public reference material. Do not add private documents: the index has no
organization tag yet (§12).

Persistent data and configuration stay outside the image:

| What | Where | Mode |
|---|---|---|
| configuration | environment (`deploy/ai/.env` with compose) | - |
| backend public key | `/run/imedora/keys/backend_context_public.pem` | read-only file |
| embedding model cache | `/models` (`HF_HOME`) | read-only |
| document index | `/app/ai/data/processed` (`ai_index` volume) | read-only for the service, written by the `ai-index` job |
| temporary files | `/tmp` (tmpfs) | - |

**With compose** (the root `docker-compose.yml`, which already defines `ai` and `ai-index`; *unverified*). On the existing installation
set the complete list of files first ([why](README.md#compose-files)):

```powershell
$env:COMPOSE_FILE = 'docker-compose.yml;docker-compose.local.yml;docker-compose.app-role.yml'
docker compose build ai                              # ai-index runs this same image
docker compose --profile tools run --rm ai-index     # once, and after any embedding change: builds the index
docker compose --profile tools run --rm ai-index python -m ai.services.rag.ingest --verify   # OK ... manifest=verified
docker compose up -d ai                              # the AI service alone (the backend is not required to start)
docker compose ps ai                                 # healthy once /health/ready answers 200
```

The index job is never a dependency of `ai`, so a normal start or restart never re-indexes. The whole-system
first-start order, the meaning of the job's output, and what to do when indexing fails are in
[README.md, "First start"](README.md#first-start-these-commands-start-containers-unverified).

**Without compose** (any orchestrator; *unverified* - the equivalent of the compose service):

```bash
docker volume create imedora-ai-index
docker run --rm --network none --env-file deploy/ai/.env \
  -v "$PWD/deploy/ai/models:/models:ro" -v imedora-ai-index:/app/ai/data/processed \
  imedora-ai:<version> python -m ai.services.rag.ingest --rebuild
docker run -d --name imedora-ai --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges:true \
  --stop-timeout 40 --env-file deploy/ai/.env \
  -e AI_AUTH_PUBLIC_KEY_FILE=/run/imedora/keys/backend_context_public.pem \
  -e BACKEND_API_BASE_URL=http://<backend-host>:8000 \
  -e AI_HTTP_AGENT_TIMEOUT_SECONDS=28 -e AI_HTTP_REQUEST_TIMEOUT_SECONDS=29 \
  -v "$PWD/deploy/ai/keys/backend_context_public.pem:/run/imedora/keys/backend_context_public.pem:ro" \
  -v "$PWD/deploy/ai/models:/models:ro" -v imedora-ai-index:/app/ai/data/processed:ro \
  -p 127.0.0.1:8100:8100 imedora-ai:<version>
```

Never publish port 8100 beyond the backend's network: the service trusts only signed contexts, but it is an
internal API (compose does not publish it at all).

**Resources (guidance, not measured).** CPU-only. Memory is dominated by torch, the embedding model and the loaded
index; it has not been measured - measure it on the first staging run and set the container limit with headroom.
Concurrency is bounded by `AI_HTTP_MAX_CONCURRENT_REQUESTS` (default 8; more get `503`), so memory per request
does not grow without bound. Request latency is dominated by the model server.

## 7. Provider connectivity

The model server runs elsewhere; the container only needs network egress to it.

| Provider | Settings |
|---|---|
| Local OpenAI-compatible (Ollama, vLLM, llama.cpp, LM Studio) | `LLM_PROVIDER=openai`, `LLM_BASE_URL=http://<model-host>:<port>/v1`, `LLM_MODEL=<name served>`, `LLM_API_KEY=<placeholder>` |
| Hosted OpenAI | `LLM_PROVIDER=openai`, `LLM_BASE_URL=` (empty), `LLM_MODEL`, `LLM_API_KEY` - billed per use |
| Anthropic | `LLM_PROVIDER=anthropic`, `LLM_MODEL`, `LLM_API_KEY` - billed per use |

No paid provider is required: a local server is the default path (`docs/ai/local-llm-configuration.md`).

- **Ollama on the same host as the container:** `localhost` inside the container is the container itself. Add
  `docker-compose.local.yml` and use `http://host.docker.internal:11434/v1` (*unverified*;
  [README.md, "Local model server"](README.md#local-model-server) has the test). It also loads the model before the first
  question. Do not set `OLLAMA_HOST=0.0.0.0`: it can expose Ollama to the host's networks without a password.
- **Ollama as its own container:** put it on the `ai_internal` network (override file) and use
  `http://ollama:11434/v1`. Pull and mount its models outside this procedure.
- The compose `ai_internal` network is not `internal: true` precisely so the AI can reach its provider.
- Answer length is always bounded (`LLM_MAX_TOKENS`): `max_tokens` for OpenAI-compatible servers,
  `max_completion_tokens` for the hosted OpenAI API, `max_tokens` for Anthropic.
- **Checking the provider by hand:** `python -m ai.services.llm.check` makes **one real generation call**
  (refuses mock and remote providers unless `--allow-remote`). It is a manual tool, never a health check.

## 8. Health and readiness

| Endpoint | Meaning | Status |
|---|---|---|
| `GET /health/live` | the process answers | always `200 {"status": "alive"}` |
| `GET /health/ready` | the startup guard passed, the verifier is configured, the replay cache has room, not shutting down | `200 ready` / `503 not_ready` |
| `GET /health/provider` | the model provider's availability **as observed** from the calls this process made | always `200`; `status` is `unknown` / `available` / `degraded` |

- No health check ever calls the model (cost, quota, and a slow provider would make the check time out).
- Readiness deliberately ignores the provider: when the provider is down the service still answers, with a generic
  "assistant unavailable" message, and `/health/provider` shows `degraded` with the `last_failure_cause`
  (`unreachable`, `timeout`, `rate_limited`, `server_error`, `auth_or_config`, `model_not_found`). Alert on that, do
  not restart on it.
- Use `/health/live` for liveness probes and `/health/ready` for readiness probes / load-balancer membership. The
  image's `HEALTHCHECK` uses `/health/ready`.

All three are covered by tests.

## 9. Graceful shutdown

On `SIGTERM` / `SIGINT` (`docker stop`), covered by tests where it is the application's code:

1. uvicorn stops accepting connections and lets requests in flight finish, for up to
   `AI_HTTP_SHUTDOWN_GRACE_SECONDS` (30). Keep-alive connections are closed after their current response.
2. The application's shutdown then runs (`ai/service/app.py` lifespan, `close_runtime` in `ai/runtime/startup.py`):
   readiness turns `not_ready`; every request still running has its deadline **cancelled**, so it starts no further
   model or tool call; queued work is dropped; the LLM SDK client and the backend data client are closed; cached
   services are forgotten.
3. A model or backend HTTP call already in flight is **not** interrupted: it ends at its own timeout, which is
   never longer than its request's deadline. The process exits once those threads finish.

The platform's stop timeout must exceed the grace period (compose: `stop_grace_period: 40s`), or the process is
killed mid-drain. Each request keeps its own deadline and cancellation throughout (unchanged).

## 10. Logging and troubleshooting

One handler for everything (uvicorn included), on stderr. `AI_LOG_FORMAT=json` (the image's default) writes one JSON
object per line: `ts` (UTC), `level`, `logger`, `request_id`, `message`, plus `exception` and `startup` when present.
`text` writes `<time> <LEVEL> <logger> [<request_id>] <message>`.

- **Correlation:** every line logged while a request is handled carries its server-generated `request_id` (also from
  the worker and agent threads); the same id is returned in the `X-Request-ID` response header. The request's
  summary line maps it to the verified `correlation_id` from the backend's signed context.
- **Never logged:** prompts, answers, questions, patient or hospital data, tokens (context or data), API keys,
  query strings of backend callbacks, provider error text. Exceptions are logged as their type and code locations
  only - not their message.

| Line (message) | Meaning | Metric |
|---|---|---|
| `http request_id=… method=… route=… status=… duration_ms=… correlation_id=…` | one per request | request count, latency, error rate (status ≥ 500), refusals (401/429/503) |
| `http timeout request_id=…` | the HTTP-level ceiling was hit | timeout rate |
| `security event=orchestration … detail=timeout` | the agent's deadline expired | timeout rate (agent) |
| `llm provider=… model=… duration_ms=… input_tokens=… output_tokens=…` | a model call answered | model latency, token use |
| `llm call failed provider=… cause=… http_status=… error=…` | a model call failed | provider availability, rate limits (`cause=rate_limited`) |
| `llm answer refused …` / `llm empty answer …` | the provider answered but unusable | answer quality |
| `llm prompt refused cause=prompt_budget prompt_limit_tokens=…` | a prompt would not fit the context window (never sent) | context-budget rejections |
| `llm retry after transient failure …` / `llm retry skipped …` | the single bounded retry | retry rate |
| `chatbot model failure cause=…` | the request answered "unavailable" because of the model | provider-caused failures |
| `startup … production_guard=passed` / `=failed violations=…` | startup outcome | deploy health |
| `security …` | authentication / authorization audit events | security monitoring |

Application failures (`http unhandled`, `http error`, `orchestration failed`) are distinct from provider failures
(`llm call failed`, `chatbot model failure`). No metrics endpoint or monitoring platform is bundled: derive these
from the log lines in the platform's log pipeline. `GET /health/provider` gives the current provider state.

Troubleshooting:

| Symptom | Look for | Usual cause |
|---|---|---|
| container exits at start | `startup … production_guard=failed violations=…` | a setting from §3; `RAG_INDEX_MISSING`: run the index job |
| exit code 2, `configuration refused` | the named `AI_HTTP_*` / `AI_LOG_FORMAT` setting | invalid value |
| every chat `401` | `security … outcome=deny` codes | wrong public key, issuer/audience, clock skew, replayed token |
| answers "unavailable" | `llm call failed cause=…`, `/health/provider` | provider down, wrong `LLM_BASE_URL` / model, rate limit |
| `503 SERVICE_BUSY` | `replay_cache_full` | too many unexpired contexts for one process |
| no hospital data in answers | backend callback lines (backend log) | `DATA_PROVIDER`, `BACKEND_API_BASE_URL`, callbacks disabled in the backend |

## 11. Resource requirements and operational limitations

- One worker process per container; concurrency `AI_HTTP_MAX_CONCURRENT_REQUESTS` (8), connections
  `AI_HTTP_MAX_CONNECTIONS` (64), body ≤ 256 KiB.
- Memory and CPU were **not measured** (§6).
- A model call or backend call already running cannot be interrupted (§9).
- Provider availability is observed, not probed: `unknown` until the first call after a start.
- The replay cache lives in memory: a restart forgets which contexts were used (§12).

## 12. Rollback, updates and security before production

Updates and rollback:

- Tag every image with a version and record its digest; roll back by redeploying the previous tag. The service keeps
  no state of its own besides the document index.
- **The document index is tied to the embedding model and its exact package versions.** Changing
  `EMBEDDING_MODEL`, `EMBEDDING_MODEL_REVISION`, the prefixes, or `torch` / `sentence-transformers` requires
  rebuilding the index; startup refuses an index built with another embedder (`RAG_INDEX_EMBEDDER_MISMATCH`). Keep
  the previous index volume until a rollback window has passed (index job into a new volume, switch, keep the old).
- A dependency change is a lock change (§5): review the diff, re-run the full suite, rebuild.
- Configuration changes need a restart: settings are read once at startup.

Must be addressed before a real production deployment:

1. **Build and run the image** on Linux and complete §13.
2. **Hash-locked dependencies and a vulnerability audit** (§5); pin the base image by digest.
3. **The document index has no organization tag:** every organization with document access sees the same
   documents. Acceptable for today's public reference documents only; required before any private document is
   indexed. Required contract: [`../ai/rag-retrieval.md` §4](../ai/rag-retrieval.md).
4. **Replay protection is per process and in memory:** keep one worker per container and one container behind each
   backend until a shared replay store exists; after a restart, a context that was already used could be replayed
   until it expires, so the backend should keep context lifetimes short.
5. **Transport:** the backend ↔ AI hop is plain HTTP on a private network. Use TLS (or a service mesh) if that
   network is not trusted, and HTTPS to any hosted provider (the SDK default).
6. **Resource limits** measured and set; **log retention and access** set by the platform (logs carry user ids and
   correlation ids, not content).
7. **Embedding model approval** is pending (`ai/evaluation/xling/model_specs.py`, P18): a human decision.

## 13. Runtime verification (pending)

On a Linux host with Docker and registry access:

1. `docker build` both variants (§6); the build's `pip check` passes.
2. Without an index: the container exits with `RAG_INDEX_MISSING`. Run the index job; the service becomes healthy and
   logs `production_guard=passed` as JSON lines.
3. `docker exec imedora-ai id -u` prints `10001`; the root filesystem is read-only; `env` shows no backend secrets.
4. `/health/live` 200, `/health/ready` 200, `/health/provider` `unknown` before the first chat.
5. With the provider stopped: chat answers "unavailable", `/health/provider` turns `degraded`, readiness stays 200.
6. `docker stop` during a long request: the log shows the drain and `http service stopped`, with no `SIGKILL`.
7. Measure memory and CPU under the concurrency limit; set container limits.
