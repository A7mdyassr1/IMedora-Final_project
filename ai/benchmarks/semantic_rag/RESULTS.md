# Semantic RAG benchmark: results of 2026-11-28

- **Data:** corpus v1.0 (25 documents, 25 chunks) and queries v1.0 (72 queries: 67 answerable, 5 no-answer), top_k
  10, with labels and settings identical across all runs.
- **Hardware:** Intel i7-11850H. The e5 embedder ran on CPU (torch 2.15+cpu); the GPU was not used.
- **Caveats:** these are synthetic, author-labelled data (see README.md), not P18 results and not production approval.

## Lexical: `mock:512` (hashed bag-of-words, NOT semantic)

| Group | Queries | R@1 | R@3 | R@5 | Hit@5 | P@5 | MRR |
|---|---|---|---|---|---|---|---|
| overall, baseline → final | 67 | 0.537 → 0.537 | 0.649 → 0.649 | 0.731 → 0.724 | 0.761 → 0.761 | 0.161 → 0.158 | 0.654 → **0.659** |
| English | 26 | 0.731 → 0.731 | 0.827 | 0.942 | 0.962 | 0.200 | 0.835 → 0.837 |
| Arabic | 25 | 0.260 → 0.260 | 0.420 | 0.440 → 0.420 | 0.480 | 0.112 → 0.104 | 0.392 → **0.403** |
| mixed | 16 | 0.656 | 0.719 | 0.844 | 0.875 | 0.175 | 0.769 → 0.768 |
| cross-lingual (ar↔en) | 24 | 0.167 → 0.125 | 0.292 | 0.354 → 0.333 | 0.417 | 0.100 → 0.092 | 0.312 → 0.306 |
| same language | 27 | 0.796 → 0.833 | 0.926 | 1.000 | 1.000 | 0.207 | 0.889 → **0.907** |
| Arabic variants (diacritics / spelling) | 3 | 0.000 → 0.333 | 0.500 | 0.667 → 0.500 | 0.667 | 0.200 → 0.133 | 0.278 → **0.500** |

The only code change, the Arabic tokenization fix, affects this lexical path alone. Its net effect is small and
mixed: same-language Arabic and diacritized queries improve, and a few cross-lingual rankings shift down.
- **Run time:** under 1 ms per query; the index builds in 0.04 s.
- **Filters:** respected 5/5.
- **Access without `documents:read`:** PERMISSION_DENIED.
- **No-answer queries:** abstained 0/5.

## Semantic: `intfloat/multilingual-e5-small@614241f6…` (P18 candidate)

The baseline and final runs are identical: all 72 rankings match, because the fix is not on this path.

| Group | Queries | R@1 | R@3 | R@5 | Hit@5 | P@5 | MRR |
|---|---|---|---|---|---|---|---|
| overall | 67 | 0.687 | 0.806 | 0.948 | 0.955 | 0.212 | **0.813** |
| English | 26 | 0.885 | 0.942 | 0.942 | 0.962 | 0.200 | 0.941 |
| Arabic | 25 | 0.340 | 0.580 | 0.920 | 0.920 | 0.224 | 0.591 |
| mixed | 16 | 0.906 | 0.938 | 1.000 | 1.000 | 0.213 | 0.950 |
| cross-lingual (ar↔en) | 24 | 0.250 | 0.542 | 0.854 | 0.875 | 0.217 | 0.542 |
| same language | 27 | 0.944 | 0.963 | 1.000 | 1.000 | 0.207 | 0.972 |
| abbreviation | 10 | 1.000 | 1.000 | 1.000 | 1.000 | 0.200 | 1.000 |
| low overlap | 6 | 0.667 | 0.833 | 1.000 | 1.000 | 0.200 | 0.756 |

- **Run time:** 25 ms per query on CPU (p95 30 ms, max 44 ms); the model loads in 9–10 s and the index builds in 1.0 s.
- **Filters:** respected 5/5.
- **Access without `documents:read`:** PERMISSION_DENIED.
- **No-answer queries:** abstained 0/5. Their mean top-1 score is 0.782, against 0.854 for answerable queries. The
  best single threshold (0.806) separates them with a balanced accuracy of 0.89, but that rests on only 5 negatives,
  which is not enough to set a production threshold.

## Comparison and findings

- **Semantic vs lexical:** MRR 0.813 vs 0.659 and Hit@5 0.955 vs 0.761. The semantic model is better on every
  language group and on low-overlap, abbreviation and paraphrase queries.
- **Hybrid and reranking:** the architecture has neither, so neither was measured. No reranker is installed (the
  cached `BAAI/bge-small-en-v1.5` is an English-only bi-encoder).
- **Main weakness: Arabic → English** (cross-lingual R@1 0.25, MRR 0.54). In 13 of the 14 e5 misses on Arabic
  queries, the top-1 result is an *Arabic* document on another topic. That is a same-language bias of the model and
  this corpus, not an implementation defect: prefixes, ingestion and search were all verified. Options belong to a
  P18 decision: a larger multilingual model, query translation, or hybrid retrieval.
- **No-answer queries:** neither path abstains, because the tool always returns its top-k. Deciding that nothing
  relevant was found is left to the answer stage and its "no supporting passage" notes. No score threshold was added.
- **Defect fixed:** `ai/services/text_utils.tokenize` split every word with Arabic diacritics or tatweel into
  fragments ("الصِّيَانَةُ" became "الص", "ي", "ان", "ة"). This affected the lexical embedder and the production
  device-knowledge search. It now removes those marks before splitting; letters are not folded, because folding has
  no evidence base. The repository index and the knowledge files contain no Arabic, so no stored vector changes.
