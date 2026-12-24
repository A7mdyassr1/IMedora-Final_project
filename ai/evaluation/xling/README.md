# IMedora cross-lingual retrieval evaluation — Stages 1–4

This is an isolated harness for evaluating `intfloat/multilingual-e5-small` (primary candidate) against
`BAAI/bge-small-en-v1.5` (baseline). **No production model is approved.** Stage 1 contains **no** retrieval,
embedding or LLM execution.

## What Stage 1 provides
| Module | Purpose |
|---|---|
| `constants.py` | Frozen corpus hash `e03f461a…6ad9` (SHA-256 of the raw bytes of `ai/data/processed/chunks.json`, 4,372 chunks, 8 documents), schema versions, reviewer minimums |
| `corpus.py` | Read-only hash check (hashes the bytes before parsing them). `CorpusInfo` can only come from `load_frozen_corpus()` |
| `network.py` | `network_disabled()`: sets HF/transformers offline variables and blocks non-loopback DNS lookups and connections |
| `preflight.py` | `@evaluation_command`: network off, then corpus verification, *before* the command body runs |
| `schemas.py` | Dataset schema `imedora.xling.dataset/1` (topics, EN/AR/MIX queries, derived planner outputs with repeat IDs, gold candidates, concepts/entities, negatives, diagnostic labels, review) |
| `rules.py` | Script checks, reviewer-approval rule, heuristic patient-information screen |
| `dataset.py` | Strict loader (no BOM, no duplicate keys, no NaN), synthetic refusal, gold page checks against the corpus |
| `eligibility.py` | Final-gate topic selection; `GateTopic` view carries no diagnostic labels or review data |
| `diagnostics.py` | The only access path to diagnostic-only labels (gate code must not import it) |
| `model_specs.py` | E5/BGE prefixes; revisions unset, and only 40-character commit SHAs are accepted |
| `prompt_variants.py` | P0 = unchanged production prompts (by path), P1 = experimental only, never used for final gates |
| `results.py` | Run-manifest / retrieval-result / planner-output schemas (shapes only) |

## Stage 2 (pooling, judging, G0, metrics, statistics)
| Module | Purpose |
|---|---|
| `determinism.py` | Canonical-JSON hashing; SplitMix64 RNG (bit-identical on every Python version) |
| `pooling.py` | Run linking checks, run/result hashes, `build_pool` (every scored topic: top-10 of every run plus chunks of EXPLICITLY APPROVED gold pages, with per-page provenance; empty rankings kept), self-verifying `PoolManifest` (`pool/2`) |
| `judging.py` | Whitelisted blind `JudgePacket`s (seeded shuffle), `JudgmentSet`s, adjudication (gap ≥ 2 or cannot-judge → third judge; gap 1 → lower grade), quadratic weighted kappa (primary, pilot threshold 0.60) + linear (secondary), frozen `FinalLabelSet` (`label_set/2`) |
| `coverage.py` | G0: frozen hashes, linking, exact pool coverage, no stale runs, 100% top-10 coverage → `G0Certificate` |
| `metrics.py` | nDCG@10 (gain 2^g−1), Recall@10/@5, MRR@10, Hit@5 (relevant = grade ≥ 2); unjudged items raise; `score_run` needs a G0 certificate, keeps every repeat, reports per-topic mean/best/worst/sd/mean_completed and counts empty results, failed tool calls and missing results; topic-level bootstrap/Wilcoxon |
| `stats.py` | Paired percentile bootstrap (10,000 resamples, recorded seed, 95% CI); exact or normal Wilcoxon signed-rank |
| `artifacts.py` | The only file writer: write-once (`xb`), never inside `ai/` |

Gold pages: only a `gold_page_approvals` record (topic, document, page, reviewer, status, time) whose latest
status is `approved` makes a page contribute chunks. Missing, rejected and revoked pages contribute nothing. Approval
is never inferred from topic approval, query review or `review.gold_reviewer_ids`.

Policy: an `ambiguous` negative is excluded from every analysis unless a human adjudicates it as `clean_negative`.
Strong evidence of patient data blocks a dataset pending review; digit runs and e-mail addresses only produce warnings.
Final-split topics need primary-dialect (MSA/Egyptian/Gulf) AR and MIX queries.

## Stage 3 (embedding infrastructure, FakeEncoder only)
| Module | Purpose |
|---|---|
| `encoders.py` | `Encoder` protocol, `EncoderIdentity` (model, 40-hex revision, dims, max length, pooling, L2, prefix scheme), `EncodingSession` (the only place prefixes are applied; validates count/dims/finite/L2/token counts), deterministic `FakeEncoder` (SYNTHETIC), lazy `SentenceTransformerEncoder` for approved E5/BGE (pinned SHA, approved prefixes, offline + `local_files_only`, verifies dim/max length/pooling/no default prompt) |
| `index.py` | Evaluation-only index from the verified corpus: chunk_id order, float32 little-endian vectors, self-hashed `index_manifest.json` (written last), write-once, never inside `ai/` |
| `retrieval.py` | Pure-Python cosine retrieval; ties broken by chunk_id; `min_score` may give an empty result (kept) |
| `resources.py` | Elapsed time and RSS (psutil, else Windows API / POSIX getrusage); failures are recorded, never raised |
| `layer_a.py` | Embedding-only runs: exact embedded text per query, Stage 1 `RunManifest`/`RetrievalResult`, unavailable inputs reported, `reproducible_view`, write-once run artifacts |

No real model is loaded in Stage 3. Real adapters fail closed unless a human-chosen commit SHA is supplied, the
library is installed (separate approval), the model is already in a local cache, and the process is offline.
No latency or memory budget is defined (pending human decision).

## Stage 4 (planner: Layer B and Layer C; fixture planners only)
| Module | Purpose |
|---|---|
| `planner.py` | `PromptIdentity` (P0 = production prompt files hashed read-only; P1 = experimental id + hash), `PlannerIdentity`, `Planner` protocol, `FixturePlanner` (SYNTHETIC replay), exact `PlannerRecord`s (completed / no_tool_call / invalid_tool_call / missing_output), automated validation (language, English query, entities, concepts, invented numbers/acronyms), self-hashed `PlannerSnapshot` with computed final-gate blockers |
| `bindings.py` | `RunBundle` (manifest + results + planner snapshots) and every binding check: Layer C exact query per record, Layer A derived text = producer's exact planner output |
| `layer_b.py` | Layer B runs (manifest + snapshot), integrity check, `derive_queries` (frozen *_mt_en), separate `PlannerHumanRating`, write-once artifacts |
| `layer_c.py` | End-to-end: planner snapshot -> exact `search_documents(query)` -> isolated retriever; a trace per expected (topic, repeat); missing outputs never substituted; unapplied filters block final gates |

Pools (`pool/3`) bind each run to its planner-snapshot hashes. G0 verifies snapshot hashes, provenance and binding,
detects modified / swapped / missing / duplicate snapshots, and reports final-gate ineligibility per run (blockers,
instrumentation gaps). `score_run` takes Layer C statuses from the certified snapshot.

## Stage 4 closure: production search contract, several calls, reviews
| Module | Purpose |
|---|---|
| `search_contract.py` | The production `search_documents` contract mirrored exactly (validation: `top_k` 1..20 default 5, `min_score` 0.0..1.0 default 0.0, text stripped and at most 200 characters, numeric text converted, unknown names invalid; blank query returns nothing; metadata filters by `slugify` match before ranking; identical calls run once; at most 6 tool calls per message). Checked against production code in `tests/test_search_contract.py` |
| `reviews.py` | English-output review policy: two independent primary reviewers with documented proficiency, a distinct adjudicator on disagreement / cannot_judge; anything not approved blocks final gates |

Layer C processes every search call in its original order (valid, invalid, duplicate, over_budget), executes each
valid call independently with its own top_k (capped at the evaluation depth 10, requested and effective recorded,
never padded), min_score and filters, and keeps one retrieval record per executed call. A repeat with several
executed calls is `multiple_calls_unaggregated`: production defines no ranking aggregation, so no topic-level score
is invented, each call's metrics are kept, and the run is blocked from final gates.

**PRODUCTION COMPATIBILITY BLOCKER (not a harness failure):** the production embedding service
(`ai/services/rag/embeddings.py`, `LocalEmbeddingService`) embeds raw text and applies neither E5's `query: ` /
`passage: ` prefixes nor BGE's query instruction. Evaluation runs with these schemes report this in
`production_compatibility_blockers`; their results describe the candidate pipeline and are not evidence that
production retrieval with that model is compatible.

## Stage 6.4: model artifact integrity
`model_artifacts.py`: a model is loaded only from a local snapshot whose every file matches a self-hashed manifest
(path, size, SHA-256) - missing, extra, modified, size-mismatched files, links resolving outside the cache, and
manifests of another model or revision are all rejected. Names and revision labels are never proof.

    <cache_root>/hub/models--<org>--<name>/snapshots/<revision>/...   (HF hub layout; HF_HUB_CACHE=<cache_root>/hub)
    <cache_root>/manifests/<model_key>@<revision>.json               (write-once)

Default cache root: `../imedora-model-cache` (outside the repository; never created automatically; caches inside
the repository are refused). `SentenceTransformerEncoder` needs a `VerifiedModelArtifact`, re-verifies it
immediately before loading and loads from that directory. CLI: `create-model-manifest` (for a snapshot already
present - it never downloads) and `verify-model`. Downloading pinned revisions is a separate work package.

## Stage 6.2: judge packet export / import
`judge_io.py`: write-once judging workspace (`rounds/<export_id>/packets|templates|export_manifest.json`,
`ledger/accepted/<packet_id>.json`, `labels/<label_set_id>.json`). Judges are pseudonymous aliases (`J-01`); the
alias-to-person roster stays with the coordinator. A judge fills the exported template; `import_submission` checks it
against the exported packet (manifest and packet hashes, alias, purpose, every item exactly once, timing), seals it
and stores it once - a second submission for a packet is always rejected. Adjudication rounds are exported only from
two accepted primary sets; `finalize_from_ledger` applies the existing `finalize_labels` rules.

## Stage 6.1: run orchestration
`orchestrator.py`: an immutable, self-hashed `RunPlan` (dataset path + SHA-256, frozen corpus, harness revision,
index builds with fake or real-model encoder specs, Layer A/B/C runs and their dependencies) executed into
`<workspace>/<plan_id>/units/<unit>/attempt-<n>/` - `STARTED.json` first, outputs, `COMPLETE.json` (checksums of
every output file) last, or `FAILED.json` with the error. Unit states are derived from disk: complete / failed /
interrupted / pending / corrupt / blocked. Re-running only executes incomplete units, each in a new attempt; earlier
attempts are never modified; corrupt outputs stop execution and are never loaded. `load_bundle` and
`build_plan_pool` only accept complete, checksum-verified runs. A real-planner spec always fails explicitly (not
approved); real encoders require a verified model artifact.

## Stage 6.3: gates and reports
`gates.py`: one self-hashed `GateReport` (hash excludes only the generation time) built from verified artifacts -
the G0 report and certificate, the frozen pool and label set, certified run bundles, orchestration state and verified
model artifacts (mismatched inputs are refused). Each gate is `pass`, `fail`, `not_evaluable` or `pending_decision`;
every acceptance and operational gate is `pending_decision` while its threshold or budget is unapproved. Findings
are split into blockers, warnings and diagnostics (metric means with undefined counts, paired bootstrap / Wilcoxon
comparisons marked "diagnostic only", agreement, production-compatibility blockers). `final_eligibility` is per run;
`final_approval` is always False, and synthetic inputs carry the headline "SYNTHETIC VERIFICATION - NOT AN
EVALUATION RESULT". `write_gate_report` writes JSON and Markdown write-once.

## Artifact workspace
Default external workspace: **`evaluation-artifacts/`** at the repository root (`constants.DEFAULT_ARTIFACT_DIR`).
It is outside the `ai/` package, so it is never copied into the AI Docker image, and `artifacts.write_frozen` refuses
any path inside `ai/`. The harness never creates the folder; the operator creates it.

**Ignore rules (Stage 7.2).** The repository `.gitignore` ignores `/evaluation-artifacts/`, `/evaluation-private/`
(the place for the coordinator's alias-to-person roster and other private review data), `*roster*.{csv,json,xlsx}`,
model caches (`/imedora-model-cache/`, `models--*/`) and weight formats (`*.safetensors`, `*.onnx`, `*.gguf`,
`*.ckpt`, `*.pt`, `*.pth`, `pytorch_model*.bin`), plus `.env.*` except `.env.example`. The `.dockerignore` (an
untracked AI-11.2 file, extended in the working tree only) additionally excludes `ai/evaluation/` from the AI image
build context - no production module imports it. Ignore rules never hide tracked files: still never `git add -f`
anything from these locations.

## Commands
Both commands go through the preflight (network off, corpus verified first):

    python -m ai.evaluation.xling verify-corpus
    python -m ai.evaluation.xling validate-dataset PATH [--allow-synthetic]

## Tests
    python -m pytest ai/evaluation/xling/tests -p no:cacheprovider

## Data rules
- `fixtures/synthetic_dataset.json` is a **SYNTHETIC TEST FIXTURE**, not evaluation data. Its IDs use the `SYN-`
  prefix and its review records are placeholders. The loader refuses it unless `allow_synthetic=True`, and it can
  never feed a gate. A synthetic dataset can never contain an approved topic.
- Only `split: final` + `status: approved` topics that pass the reviewer rule *when it is re-checked* can feed
  final acceptance gates. AR and MIX queries each need ≥ 2 native-Arabic reviewers with a biomedical role, none of
  whom is the query author.
- Datasets must contain no patient information (`contains_patient_information: false`, plus a heuristic screen).

## Not yet implemented
Real-model and real-LLM execution, gate thresholds/evaluation and reports are later stages that need separate
approval.

## Stage 7.2: dataset readiness
`readiness.py` / `python -m ai.evaluation.xling dataset-readiness PATH [--allow-synthetic]`: read-only JSON report of
a validated dataset - topics and queries, split / status / category balance, AR and MIX dialects (non-primary topics
listed), negatives by class and metric role, primary gold documents, gold-page decisions (approved / rejected /
revoked / undecided), final-gate eligibility with grouped reasons, and **per topic, every missing human decision**
(undecided gold pages, answerable topics without an approved gold page, unadjudicated ambiguous negatives, missing
EN / native-Arabic biomedical approvals, missing gold reviewer). It only applies the existing rules; it never
approves, adjudicates or edits. The planned sizes (54 queries = 18 topics x EN/AR/MIX for the pilot; >= 60 final
topics recommended) are reported as a reference, not enforced.

**Status (2026-11-19): the real 54-query dataset does not exist as a file.** Only the 5-topic SYNTHETIC fixture
exists, so real-data readiness cannot be assessed yet; the report has been exercised on the fixture only.

## Stage 8.1: AI-drafted queries
`QueryOrigin.AI_DRAFT` ("ai_draft") lets a draft dataset hold AI-drafted EN / AR / MIX queries for human review.
Such a query is schema-valid but never approvable: `rules.approval_problems` reports it (so a topic with one cannot
be `approved` and is never final-gate eligible), and `dataset-readiness` lists the AI draft and, for AR / MIX, the
AI-proposed dialect as missing human decisions. A human author (a native Arabic speaker for AR / MIX) must write or
adopt the query, recording `human_authored` / `human_authored_native` and their own pseudonymous `author_id`; the
native-Arabic biomedical reviewer requirement is unchanged.

## Stage 8.1: draft dataset and human review package
`datasets/pilot-draft-v0/` holds the AI-drafted pilot dataset and its corpus provenance (see its README).
(Superseded in Stage 8.2 by `review_workflow.py`, see below.) `review_package.py` / `review-package` wrote
blank decision templates (EN review, AR / MIX review with two native-Arabic slots, gold page decisions, negative
adjudication / confirmation) and `REVIEW_REQUIREMENTS.md`, write-once through `artifacts.py` (never inside `ai/`).
Blank copies for the pilot draft were copied into `review/templates/pilot-draft-v0/` by hand (a test keeps them
byte-identical to the generator); filled copies belong in the
git-ignored `evaluation-private/`. Reviewer guidance: `review/REVIEWER_INSTRUCTIONS.md`. `.gitattributes` keeps
dataset and template bytes identical across platforms, because their SHA-256 is recorded.

## Stage 8.2: AI-assisted human validation (approved decision)
An AI draft need not be rewritten from scratch. It becomes `ai_assisted_human_validated` when a qualified human
validator affirms every check (information need, answerability against the corpus with at least one gold candidate
page checked, technical / biomedical correctness, language / terminology / dialect), acknowledges every topic
`review_flags` entry, gives a substantive rationale (formulaic "ok" / "approved" rationales are rejected) and
explicitly accepts responsibility. The query keeps its original `ai_draft` record (text, dialect, code-switched terms,
source dataset id and SHA-256) permanently; such content can never be labelled `human_authored`. The validator becomes
the responsible `author_id`, so the unchanged approval rules still require 2 independent native-Arabic biomedical
approvers (AR / MIX) or 1 independent approver (EN) besides the validator, and an approval counts only if its
`reviewed_text_sha256` matches the validated text and it is dated after the validation. `Dataset.lineage` records every
version step (a new version is always a new file).

### Stage 8.2 review workflow
`review_workflow.py`: `review-export` (validation | approval packets: self-hashed manifest bound to the parent dataset
SHA-256, per-row digests of fixed cells, prefilled editable final query, responsibility statement) and `review-import`
(all-or-nothing verification: tampering, stale packets, duplicates, conflicts, incomplete rows, timestamps outside the
packet window, non-pseudonymous aliases, reviewer independence, rubber stamps, separate clean / ambiguous negative
decisions; reclassification recorded as deferred, never applied). Every import writes a NEW dataset version with a
`lineage` entry, an `import_record.json` and the returned packet, write-once outside `ai/`; `provenance_violations`
enforces append-only history and verbatim preservation of AI drafts. `apply_status_change` is the coordinator's
status step (the schema refuses `approved` unless every rule is met). Dataset v1 = v0 plus structured review flags.

### Stage 8.3 / 8.4 review operations
`review_ops.py` keeps a linear, crash-safe review workspace (`review-workspace-init`, `review-workspace-status`,
`review-merge` for blind reviewer copies, `review-import`, `review-status-change`). Each version has at most one
successor: the claim record is written in full under `ledger/claims/` and published by an exclusive hard link as
`ledger/children/<parent>.json`; losing, interrupted or failed attempts stay visible as orphan / incomplete versions
and nothing written is ever modified. Verified with independent processes on local Windows NTFS only
(`test_review_concurrency.py`); keep workspaces off network shares and synced folders. Stages 8.4 - 8.4.3 enforce
the approved per-topic reviewer independence: within a topic one person holds at most one role (validator,
approver, gold reviewer) whatever the language or decision, and no coordinator (anyone who changed a status)
reviews. Review records carry their `role` from the packet assignment; `rules.role_conflicts` derives roles from
the stored history and is applied both at import and in gate G2; imports (before the packet is read) and status
changes fail closed on a parent whose history already has a conflict or cannot be verified, while read-only
inspection stays available (`test_review_independence.py`, `test_g2_independence.py`, `test_parent_integrity.py`).
Stage 8.4 also refuses invisible direction / control characters in reviewer-entered query text and explains ANSI
or `;`-separated spreadsheet saves (`test_review_input_hygiene.py`, `test_review_failure_modes.py`).
`test_pilot_dry_run.py` drives the whole lifecycle through the CLI with synthetic TST-xx reviewers in a temporary
directory; it is a dry run, never a human review.
Governance and readiness reports: `governance/` (write-once, versioned).
