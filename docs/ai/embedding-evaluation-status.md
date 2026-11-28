# Embedding model evaluation — `intfloat/multilingual-e5-small` (candidate)

Status on 2026-11-27: **candidate for evaluation only. Not production-approved and not the production default**
(`EMBEDDING_PROVIDER` defaults to `mock`; `ai/evaluation/xling/model_specs.py` still records
`production_approved = False`).

## 1. Verified (reproducible, offline)

| Check | Command | Result |
|---|---|---|
| Frozen evaluation corpus | `python -m ai.evaluation.xling verify-corpus` | OK — `sha256=e03f461a…6ad9`, 4,372 chunks, 8 documents |
| Model artifact integrity at the pinned revision | `python -m ai.evaluation.xling verify-model --cache-root D:\imedora-model-cache --model-key e5-small --revision 614241f622f53c4eeff9890bdc4f31cfecc418b3` | OK — 10 files, 493,292,828 bytes, manifest `325e342e…cbd3` (= `setup/MODEL_SETUP.md`) |
| Loads offline with the production code path | `LocalEmbeddingService(..., revision=614241f6…, local_files_only=True)` with `HF_HUB_OFFLINE=1` | OK — 384 dimensions, about 7 s load on CPU |
| Production guard on the candidate index | `check_components` on embedder + index | no embedding or index violation (identifier matches, incl. revision and prefixes) |

Run with `D:\imedora\venvs\xling-eval` (harness) and `D:\imedora\venvs\ai-embed` (torch 2.15.0+cpu,
sentence-transformers 6.3.0).

## 2. Retrieval quality (Recall@K, MRR): **not measured — no approved ground truth exists**

The only datasets with gold labels are the frozen pilot drafts (`datasets/pilot-draft-v0`, `pilot-draft-v1`). Their
README says: *"Not an approved evaluation dataset; no result may be computed from it."* The harness's read-only
readiness report on `pilot-draft-v1` (`dataset_sha256 ea46efd4…`, unchanged) shows why:

| | |
|---|---|
| Topics / queries | 22 / 66 (EN, AR, MIX for each topic) |
| Query origin | **66 of 66 are AI drafts**; 0 human-authored or validated |
| Gold pages | **23 undecided**, 0 approved |
| Final-gate-eligible topics | **0** |
| Missing per topic | a human (native-Arabic for AR/MIX) author or validator, approvers (2 native-Arabic biomedical for AR/MIX, 1 for EN), a named gold reviewer, adjudication of the 2 ambiguous negatives |

The synthetic fixture (5 topics) exists only to test the harness. Its scores say nothing about a model. So no
Recall@K or MRR is reported here: a number computed against unreviewed AI-drafted labels would look like evidence
without being evidence. The 2026-11-27 smoke queries (an English and an Arabic anaesthesia question, a defibrillator
check) are **not** evaluation results.

**To get real numbers:** complete the human review of the pilot (`ai/evaluation/xling/review/REVIEWER_INSTRUCTIONS.md`,
workspace commands `review-workspace-init` → `review-export` → `review-import`). Then run the harness with the
verified `e5-small` artifact. Its gates are still `pending_decision` until thresholds are approved.

## 3. Candidate index (outside the repository)

`D:\imedora\runtime\ai-data-e5-candidate` (copy of `ai/data`, documents unchanged, `processed/` rebuilt; marked
`CANDIDATE-NOT-APPROVED.txt`). Settings: `EMBEDDING_MODEL=intfloat/multilingual-e5-small`,
`EMBEDDING_MODEL_REVISION=614241f622f53c4eeff9890bdc4f31cfecc418b3`, `EMBEDDING_LOCAL_FILES_ONLY=true`,
`EMBEDDING_QUERY_PREFIX="query: "`, `EMBEDDING_DOCUMENT_PREFIX="passage: "`.

## 4. Limitations and findings

- **PDF extraction drift (fixed):** the first candidate build used pypdf 7.2.0 and produced 4 fewer chunks for
  `manuals-monitoring-patient-monitoring` (2,199 vs 2,203). The frozen corpus was built with pypdf 6.21.4. Chunk ids
  and boundaries must match the corpus that gold pages refer to, so `ai/requirements.txt` now pins
  `pypdf==6.21.4`, and the candidate was rebuilt with it (see §5).
- **CPU only:** torch is the CPU build; indexing the 8 documents takes about 5 minutes. A CUDA build would be
  faster but has not been set up or measured.
- **Prefix scheme:** production applies the E5 prefixes only when configured. The xling harness's
  production-compatibility blocker ("production embeds raw text") still describes the default configuration.
- **Arabic dialects:** no measurement of Egyptian / Gulf / MSA differences is possible until the AR/MIX queries
  are human-validated.

## 5. Candidate rebuild with the pinned pypdf

`python -m ai.services.rag.ingest --rebuild` (pypdf 6.21.4, offline, CPU): `added=8 failed=0 chunks_added=4372`.
Compared with the frozen corpus `ai/data/processed/chunks.json`: **4,372 = 4,372 chunks, identical chunk ids and
text (0 differences)**. Gold pages and chunk ids of the pilot dataset therefore refer to exactly the chunks in this
index, once the dataset is reviewed.
