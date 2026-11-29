# Semantic RAG benchmark

Measures the **existing** IMedora retrieval pipeline on English, Arabic and mixed Arabic/English questions about
biomedical equipment. Results: [RESULTS.md](RESULTS.md).

## What it runs

`corpus.json` is written to a temporary data folder (`manuals/<category>/`, `sops/`, `manifest.json`) and indexed by
the production `IngestionPipeline` (chunker, embedder, `LocalVectorStore`). Every query then goes through the
production `search_documents` tool via a real `ToolSession`, so the `documents:read` check, argument validation,
placeholder-filter handling and the one-time unfiltered fallback all apply. Only the embedder differs between runs:

| `--embedder` | What it is | Retrieval kind |
|---|---|---|
| `mock` | `MockEmbeddingService(512)`, the repository default (hashed bag-of-words) | **lexical, not semantic** |
| `e5` | `LocalEmbeddingService("intfloat/multilingual-e5-small")`, revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, prefixes `query: ` / `passage: `, local files only | dense multilingual **semantic** model; a P18 **candidate**, not approved for production |

Nothing is downloaded, no `.env` file is read (the CLI sets `AI_ENVIRONMENT=test` for its own process), and neither
the repository corpus nor any index is touched.

```powershell
# lexical (repository venv)
.venv\Scripts\python.exe -m ai.benchmarks.semantic_rag --embedder mock --json out.json --markdown out.md
# semantic (needs sentence-transformers + the cached model; offline)
$env:HF_HUB_OFFLINE="1"; $env:PYTHONPATH="."
D:\imedora\venvs\ai-embed\Scripts\python.exe -m ai.benchmarks.semantic_rag --embedder e5 --model-cache D:\imedora-model-cache\hub
# tests (lexical in the normal suite; the semantic one is opt-in)
.venv\Scripts\python.exe -m pytest ai/tests/test_semantic_rag_benchmark.py
$env:IMEDORA_SEMANTIC_BENCHMARK="1"; $env:IMEDORA_MODEL_CACHE="D:\imedora-model-cache\hub"
D:\imedora\venvs\ai-embed\Scripts\python.exe -m pytest ai/tests/test_semantic_rag_benchmark.py -k semantic_run
```

## Data and provenance

- **corpus.json v1.0:** 25 synthetic documents (21 English, 4 Arabic): 12 device manuals and 13 SOPs.
  - Each document is one chunk (no more than 800 characters).
  - The manufacturers ("Northwind Medical", "Aurelia Biomed") and their models are fictional.
  - The AI assistant wrote it on 2026-11-28. It is not copied from any manual or standard, and no biomedical
    engineer has reviewed it.
- **queries.json v1.0:** 72 queries: 28 English, 27 Arabic, 17 mixed.
  - Kinds: exact, paraphrase, synonym, abbreviation, low-overlap, Arabic spelling and diacritic variants,
    5 filtered, 5 no-answer.
  - 67 queries are answerable, with 75 relevance labels.
  - 24 are cross-lingual: an Arabic question with an English answer, or the reverse.
  - Labels are binary: a document is relevant when its text answers the question. They are **the author's judgement
    and have not been reviewed by a person**.
- These files are separate from the frozen P18 datasets in `ai/evaluation` and must never be mixed with them.

## Metrics (document level)

| Metric | Definition |
|---|---|
| Recall@k | Share of a query's relevant documents in the top k, averaged over answerable queries |
| Hit@k | At least one relevant document is in the top k |
| Precision@5 | Relevant documents in the top 5, divided by 5. Its maximum here is 0.2–0.4, because queries have 1–2 relevant documents |
| MRR | 1 / rank of the first relevant document within the top 10 |
| No-answer | The tool always returns its top-k, so "abstained" counts results with zero passages. The top-1 score of answerable vs unanswerable queries shows whether one threshold could separate them (diagnostic only) |
| Filters | Every passage returned for a filtered query satisfies the filters, or the result declares the unfiltered fallback |

**Limits:**
- 25 documents is a small corpus, so Hit@5 is lenient (5 of 25 documents). R@1 and MRR are the informative metrics.
- Results are for this synthetic set only. They are not evidence of quality on the real manuals, and they are not
  P18 results.
