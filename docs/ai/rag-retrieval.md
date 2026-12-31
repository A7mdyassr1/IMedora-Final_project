# RAG and retrieval: behaviour, decisions and open dependencies

Status on 2026-11-29. Scope: document search inside the AI service (`search_documents`, `list_documents`). Ingestion
and index integrity are summarised in [`README.md`](README.md#knowledge-base-and-retrieval); the embedding model's
evaluation status is in [`embedding-evaluation-status.md`](embedding-evaluation-status.md); measured retrieval quality
on the synthetic benchmark is in [`ai/benchmarks/semantic_rag/RESULTS.md`](../../ai/benchmarks/semantic_rag/RESULTS.md)
(frozen; not rerun for this document).

## 1. What a search does today

```
chatbot  --(document question: routed search in code, ai/agents/chatbot/routing.py)--+
         --(planner tool call)------------------------------------------------------+--> ToolSession.execute
ToolSession: documents:read (organization level) -> search_documents(query, top_k=5, device_category?, manufacturer?, model?, min_score?)
search_documents (ai/tools/rag_tools/rag_tools.py) -> RAGRetriever -> embedder.embed_text(query) -> LocalVectorStore.search_with_scores
```

| Behaviour | Where | Note |
|---|---|---|
| Access needs `documents:read` (organization permission); no hospital scope | `ai/security/tool_policies.py` | the index has no tenant metadata (§4) |
| Placeholder filters (`all`, `any`, `*`, `none`, `null`, `n/a`, `الكل`) mean "no filter" | `normalise_filter` | reported in `retrieval.placeholder_filters_ignored` |
| A caller's `min_score` is ignored; the floor is `APPLICATION_MIN_SCORE = 0.0` | `rag_tools.py`, `retriever.py` | reported in `retrieval.min_score_ignored` |
| A filtered search with no hit is repeated **once** without the optional filters | `search_documents` | `retrieval.attempt = fallback_without_filters` |
| The search always returns up to `top_k` passages: it never abstains | store + tool | "nothing relevant" is decided by the answer stage and its notes |
| No passage -> the reply gets the fixed "no supporting passage" note (case A); passages + a reply that says a document is silent -> the "only excerpts were reviewed" note (case B) | `ChatbotAgent._enforce_document_evidence` | English, plus Arabic when the question or reply is Arabic |
| Several passages of one document are one entry in `sources` | `classify_sources` | |
| Empty index -> "No documents have been indexed yet" (`DATA_NOT_FOUND`) | `search_documents` | |
| Unusable **query** embedding (not numeric, wrong size, NaN / infinite) -> failed lookup (`TOOL_EXECUTION_ERROR`, "The lookup failed."), no fallback search | `QueryEmbeddingError`, `vector_store.py` | added 2026-11-29; before, NaN looked like "no passage matched" |
| Damaged or misaligned persisted index -> refused at load (`IndexIntegrityError`); the service does not start | `vector_store.py`, `ai/runtime/startup.py` | `python -m ai.services.rag.ingest --verify` |
| Logs: tool name, duration, outcome; never the query or passage text | `ai/tools/base.py` | `test_rag_integrity.py::test_a_broken_embedder_is_a_failed_lookup_not_an_empty_result` |

## 2. Decision: the mock embedder's zero-score passages (kept unchanged)

**Behaviour.** `MockEmbeddingService` is a hashed bag-of-words. A query that shares no token with a passage scores
exactly `0.0` against it. Because the floor keeps every score that is not *below* `0.0`, and the store returns its
top `top_k`, a query with no vocabulary in common with the index (an unrelated question, punctuation only, an Arabic
question against an English-only index) returns up to `top_k` arbitrary passages, all with `score: 0.0`.

**Where it matters.** Production refuses the mock embedder (`MOCK_EMBEDDINGS`, `MOCK_RAG_INDEX`). It does affect every
supported non-production workflow that uses the repository index `ai/data/processed/` (built with `mock:512`):
local development, the local Ollama path (E2E-1), and the coming runtime / integration tests. There:

- such passages count as retrieved, so the reply does **not** get the case A "no supporting passage" note;
- the passages and their document ids reach the answer prompt and `sources`, so a reply can cite a document that has
  nothing to do with the question.

**Why it is not changed.** The only safe-looking fix (treat a score of `0.0` as no evidence) changes what the search
returns, and the frozen benchmark's lexical arm runs the same `MockEmbeddingService(512)` through the same
`search_documents` tool (`ai/benchmarks/semantic_rag/benchmark.py`): its recorded results (for example "abstained 0/5")
would no longer describe the code. Score thresholds are an owner decision, and RESULTS.md records that the 5 no-answer
queries are not enough to set one. For the semantic candidate a `0.0` score does not occur in practice (no-answer
queries had a mean top-1 of 0.782), so a floor of `0.0` changes nothing there either.

**How to read results until then.** In any test that uses the mock index, treat passages whose `score` is `0.0` as
*no evidence*: the citation is not meaningful and the missing case A note is expected. Pin it in test plans, not
in code.

**If the owner decides to change it later:** make it an explicit, documented floor (for example "scores must be
above 0.0"), add tests for both embedders, rerun and re-freeze the benchmark, and record the change in RESULTS.md.

## 3. `intfloat/multilingual-e5-small`: stays experimental

Not production-approved; not the default (`EMBEDDING_PROVIDER=mock`); the candidate index lives outside the repository
(`D:\imedora\runtime\ai-data-e5-candidate`, marked `CANDIDATE-NOT-APPROVED.txt`). Nothing in this phase changed that.

**What the code does and does not enforce.** The production guard (`ai/runtime/guard.py`) requires a *well-configured*
real embedder: `EMBEDDING_PROVIDER=local`, a real `EMBEDDING_MODEL`, `EMBEDDING_MODEL_REVISION` = a 40-character
commit SHA, `EMBEDDING_LOCAL_FILES_ONLY=true` (no download at runtime), and an index whose recorded embedder identifier
(model, revision, prefixes) equals the configured one (`RAG_INDEX_MISSING`, `MOCK_RAG_INDEX`,
`RAG_INDEX_EMBEDDER_MISMATCH`). It does **not** check which model is approved: P18 approval is a process gate, not a
code gate. A deployment must not configure the candidate until the approval below exists.

**Approval prerequisites (P18, human decisions):**

1. Human review of the pilot dataset completed (native-Arabic authors / validators for AR and MIX, approvers, gold
   reviewer, adjudication) - see [`embedding-evaluation-status.md` §2](embedding-evaluation-status.md).
2. The xling harness run on the reviewed dataset with the verified artifact; gate thresholds approved (today
   `pending_decision`).
3. `production_approved` recorded in `ai/evaluation/xling/model_specs.py` by the owner, with the decision record.
4. A decision on the Arabic → English weakness (§5) for the expected question mix.

**Deployment prerequisites (once approved):**

| Item | Value / action |
|---|---|
| Settings | `EMBEDDING_PROVIDER=local`, `EMBEDDING_MODEL=intfloat/multilingual-e5-small`, `EMBEDDING_MODEL_REVISION=614241f622f53c4eeff9890bdc4f31cfecc418b3`, `EMBEDDING_LOCAL_FILES_ONLY=true`, `EMBEDDING_QUERY_PREFIX="query: "`, `EMBEDDING_DOCUMENT_PREFIX="passage: "` |
| Dependencies | `ai/requirements-embeddings.txt` (torch 2.15.0 CPU wheel, sentence-transformers 6.3.0) under `ai/constraints.txt`; image variant in [`../deployment/ai-service.md` §6](../deployment/ai-service.md) |
| Model files | pre-populated, verified cache mounted read-only (about 493 MB, 10 files; manifest in `ai/evaluation/xling/setup/MODEL_SETUP.md`); `HF_HUB_OFFLINE=1` |
| Index | rebuilt with exactly these settings and `pypdf==6.21.4`; `python -m ai.services.rag.ingest --verify` passes; the startup guard reports no index violation |
| Resources (measured on CPU, i7-11850H) | model load 7-10 s at startup; about 25 ms per query; full index build of the 8 documents about 5 min |

## 4. Tenant isolation for documents: required contract (not implemented)

**Today.** Indexed documents and chunks carry no organization or hospital (`RAGDocument` / `RAGChunk` in
`ai/models/rag.py`; `manifest.json` has device category, manufacturer, model, source only). Every organization with
`documents:read` sees the same index. That is acceptable only for public reference documents; no private document
may be indexed before the items below exist. Hospital data tools are already isolated (`ScopedDataProvider`).

**AI-side changes that will be needed** (none can be done without the backend contract below):

1. **Metadata per document and chunk:** `organization_id` (required) and an optional visibility list
   `hospital_ids` (empty = the whole organization). Written by ingestion from the backend's document registry only -
   never from file names, folder layout, the user's message or a model's tool arguments.
2. **A mandatory filter from the signed context:** `organization_id == trusted.context.organization_id` and, when a
   document has `hospital_ids`, an intersection with the context's authorized hospitals. Applied by the session (the
   tool needs the trusted scope; reference tools get `ReferenceOnlyProvider` today), **inside the store before
   ranking**, so another tenant's passages can neither appear nor push results out of `top_k`.
3. **Mandatory filters are never relaxed:** the zero-hit fallback drops only the optional filters (device category,
   manufacturer, model), as it does today.
4. **The same scope for `list_documents` and for document-name routing** (`indexed_document_names`), which today read
   every indexed name.
5. **Duplicates per tenant:** identical bytes are indexed once today. With tenants, de-duplication must be within one
   organization, or one organization's upload would carry another's metadata.
6. **Fail closed during migration:** with tenant mode on, a chunk without `organization_id` is never returned (the
   same rule `ScopedDataProvider` applies to records without tenant metadata); the existing index must be rebuilt.
7. **Tests:** cross-organization and cross-hospital retrieval, list and routing; a client-supplied organization or
   hospital filter is refused as an invalid argument (as it is for data tools today).

**Backend / database contract (owner: backend; no change made here):**

| Need | Detail |
|---|---|
| Document registry | per document: id, `organization_id`, optional `hospital_ids`, name, type, device category / manufacturer / model, content hash, version, status (active / withdrawn) |
| Delivery to ingestion | an authenticated, read-only export of the registry and files for the ingestion job (not for chat requests) |
| Lifecycle | withdrawal or deletion must trigger removal from the index; ingestion reports what it removed |
| Signed context | no new field: `organization_id` and `hospitals` already carry what the filter needs. A department-level visibility rule would need a new, signed field and a contract test (`ai/tests/test_backend_context_contract.py`) |
| Permission | `documents:read` stays the gate; who may *upload* is a backend rule |

## 5. Cross-lingual retrieval: current limitation

Measured on the synthetic benchmark (72 queries, author-labelled, not P18 results): with the e5 candidate, overall
MRR 0.813 and Hit@5 0.955, but **Arabic -> English R@1 0.25, MRR 0.54**; in 13 of the 14 e5 misses on Arabic queries
the top passage is an Arabic document on another topic (same-language bias). With the lexical mock embedder,
cross-lingual MRR is 0.31. Nothing is translated and no larger model is used; options (a larger multilingual model,
query translation, hybrid retrieval, a reranker) are a P18 decision and are not implemented. Until then, Arabic
questions about English-only documents should be expected to miss, and the reply notes (§1) are what tells the user.
