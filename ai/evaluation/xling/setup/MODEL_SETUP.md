# Stage 7.1 — real model setup record

Evaluation only. Production embedding behaviour, requirements and the Docker image are unchanged. Model weights live
outside the repository in `D:\imedora-model-cache` and are never committed.

## Pinned models (resolved from `main` on 2026-11-19, then fixed)

Status: **PILOT revisions** (`model_pins.PILOT_PINS`). They are not approved for final evaluation:
`model_pins.FINAL_APPROVED_REVISIONS` is empty until the project owner records an approval, and the gate report blocks
any run on a pilot or unregistered revision. Tokenizer identity is pinned separately (`TOKENIZER_IDENTITY`), and
`manifest_reproduces()` confirms a re-scan of the snapshot yields exactly the stored manifest (opt-in test
`tests/test_real_artifacts.py`).

| Key | Repository | Commit | Licence (hub card) | Files | Bytes | Harness manifest SHA-256 |
|---|---|---|---|---|---|---|
| `e5-small` | `intfloat/multilingual-e5-small` | `614241f622f53c4eeff9890bdc4f31cfecc418b3` | MIT | 10 | 493,292,828 | `325e342ef9bf2c9f990f176d4846b93be08c51f8b7813be881ec9835e938cbd3` |
| `bge-small-en` | `BAAI/bge-small-en-v1.5` | `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` | MIT | 11 | 134,505,940 | `cb13e8a8d1dcd7a213dfab2d994dd75fe4f183b53aed63e778896921ed78733f` |

Downloaded: the PyTorch sentence-transformers files only (`setup/fetch_models.py`, `FILES`): configs, tokenizer,
`model.safetensors`, pooling config, README. Not downloaded: ONNX, OpenVINO, `pytorch_model.bin`, eval YAML files.

### Identity read from the verified files

| | E5 | BGE |
|---|---|---|
| Architecture | BertModel, 12 layers, hidden 384, max positions 512 | BertModel, 12 layers, hidden 384, max positions 512 |
| Tokenizer | XLMRobertaTokenizer (sentencepiece), vocab 250,037, `model_max_length` 512 | BertTokenizer (WordPiece, lower-case), vocab 30,522, `model_max_length` 512 |
| sentence-transformers | `max_seq_length` 512; modules Transformer → Pooling → Normalize | `max_seq_length` 512; modules Transformer → Pooling → Normalize |
| Pooling | mean tokens | CLS token |
| Default prompt | none (no `config_sentence_transformers.json`) | none (`config_sentence_transformers.json` holds versions only) |
| Prefixes (harness registry) | `query: ` / `passage: ` | query instruction `Represent this sentence for searching relevant passages: `, no document prefix |

All values match `model_specs.py` (dimension 384, max length 512, pooling).

### File verification (every file, twice)

1. Against hub metadata **at the pinned commit**: LFS files by published SHA-256, other files by git blob SHA-1; the
   downloaded set equals the requested set.
2. Against the harness manifest (`<cache>/manifests/<key>@<commit>.json`, write-once), re-verified offline with
   `python -m ai.evaluation.xling verify-model ...` (network disabled, corpus verified first): **OK for both**.

| E5 file | Bytes | SHA-256 | Hub check |
|---|---|---|---|
| `1_Pooling/config.json` | 200 | `987f7a67a38fa564c849bb5d277c52ab9088a84368fc0be31a354125aebb12a0` | git blob |
| `README.md` | 497,538 | `0038de97aee16258cecbad7ffda4b4febd6953e747a00e0ddbc8e6ed241e9c1c` | git blob |
| `config.json` | 655 | `69137736cab8b8903a07fe8afaafdda25aac55415a12a55d1bffa9f581abf959` | git blob |
| `model.safetensors` | 470,641,600 | `1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477` | LFS SHA-256 |
| `modules.json` | 387 | `c6e29747481e8b5dd2b58401966aeac910de39092f90cda9a704b1545f902b04` | git blob |
| `sentence_bert_config.json` | 57 | `948201d8329907aae938fa62f9ceeed53f5694dacc2b87b9f3b78b37ee986529` | git blob |
| `sentencepiece.bpe.model` | 5,069,051 | `cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865` | LFS SHA-256 |
| `special_tokens_map.json` | 167 | `d05497f1da52c5e09554c0cd874037a083e1dc1b9cfd48034d1c717f1afc07a7` | git blob |
| `tokenizer.json` | 17,082,730 | `0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39` | LFS SHA-256 |
| `tokenizer_config.json` | 443 | `a1d6bc8734a6f635dc158508bef000f8e2e5a759c7d92f984b2c86e5ff53425b` | git blob |

| BGE file | Bytes | SHA-256 | Hub check |
|---|---|---|---|
| `1_Pooling/config.json` | 190 | `d1caf60c96f5fba2157c0c26b76d80818fad6cf0b8eb5e73ec372ff9818eba5c` | git blob |
| `README.md` | 94,783 | `ddb964361a55c6e5dfca6361615854b260c9c960205d04c7520151aaa1d75837` | git blob |
| `config.json` | 743 | `094f8e891b932f2000c92cfc663bac4c62069f5d8af5b5278c4306aef3084750` | git blob |
| `config_sentence_transformers.json` | 124 | `940d5f50db195fa6e5e6a4f122c095f77880de259d74b14a65779ed48bdd7c56` | git blob |
| `model.safetensors` | 133,466,304 | `3c9f31665447c8911517620762200d2245a2518d6e7208acc78cd9db317e21ad` | LFS SHA-256 |
| `modules.json` | 349 | `84e40c8e006c9b1d6c122e02cba9b02458120b5fb0c87b746c41e0207cf642cf` | git blob |
| `sentence_bert_config.json` | 52 | `84e39fda68ccbff05bfa723ae9c0e70e23e2ec373b76e0f8c6e71af72a693cbf` | git blob |
| `special_tokens_map.json` | 125 | `b6d346be366a7d1d48332dbc9fdf3bf8960b5d879522b7799ddba59e76237ee3` | git blob |
| `tokenizer.json` | 711,396 | `d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66` | git blob |
| `tokenizer_config.json` | 366 | `9261e7d79b44c8195c1cada2b453e55b00aeb81e907a6664974b4d7776172ab3` | git blob |
| `vocab.txt` | 231,508 | `07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3` | git blob |

Provenance records (repo, commit, licence, hub ids, tool versions, download time):
`D:\imedora-model-cache\records\<key>@<commit>.json`.

## Evaluation environment (Windows)

- Venv `D:\imedora\venvs\xling-eval` (outside the repository), CPython 3.13.15, Windows 11 x86-64, CPU only.
- `torch==2.15.0+cpu` from `https://download.pytorch.org/whl/cpu`; `sentence-transformers==6.3.0`,
  `transformers==5.23.0`, `tokenizers==0.23.3`, `huggingface_hub==2.4.0`, `safetensors==0.8.0`, `numpy==2.5.5`;
  hash-locked in `requirements-eval.lock` (Stage 7.2; replaces the unhashed `requirements-eval.txt`).

### Hash-locked environment (Stage 7.2)

- Source: `setup/eval-env/pyproject.toml` - the exact tested versions; `torch` only from the PyTorch CPU index
  (explicit index), every other package only from PyPI.
- Lock: `setup/requirements-eval.lock` - `uv pip compile --generate-hashes --universal --python-version 3.13`
  (uv 0.12.13): 51 pinned packages, 788 SHA-256 hashes covering every published wheel of each pinned version (so
  the same lock serves Windows and Linux); platform-only dependencies are marker-gated. SHA-256 of the lock:
  `8961a5c3eeeaf4f004be5246db0e823ffa9d31499f197489bac840b99f6cab2b`.
- Install (fresh venv, Python 3.13): `python -m pip install --require-hashes --no-deps -r
  ai/evaluation/xling/setup/requirements-eval.lock --index-url https://pypi.org/simple --extra-index-url
  https://download.pytorch.org/whl/cpu`. The lock carries no index lines because pip lets an in-file `--index-url`
  override the command-line indexes (found when the first clean install could not see the PyTorch index).
- Verified on Windows: a fresh venv installed from the lock is identical to the tested venv (`pip freeze`, 50
  packages), `pip check` is clean, and the opt-in real tests pass in it (20 passed: encoders and artifacts).
- Compatibility: CPython 3.13 only (`requires-python ==3.13.*`). Windows 11 x86-64 verified; Linux x86-64 expected
  (manylinux wheels are hashed in the lock) but NOT verified.
- Import check: torch, numpy, scipy, scikit-learn, tokenizers, safetensors, pydantic, psutil load.

### Windows Smart App Control (resolved by pinning, policy unchanged)

`regex==2026.11.19` (a hard dependency of `transformers`, published the same day) was blocked:
`ImportError: DLL load failed while importing _regex: An Application Control policy has blocked this file.`
Smart App Control is **On** (`SmartAppControlState: On`, `VerifiedAndReputablePolicyState=1`). With the project owner's
approval the evaluation venv pins the established `regex==2026.9.29` (allowed by `transformers`' `regex>=2025.10.22`);
the policy still evaluates it and loads it. The policy itself was not changed or bypassed.

## Real-encoder smoke tests (Windows, offline, existing adapter)

`IMEDORA_XLING_REAL_MODELS=1 <eval venv>\python -m pytest ai/evaluation/xling/tests/test_real_encoders.py`:
**14 passed** (7 checks x 2 models, FutureWarnings as errors): offline load from the verified artifact (files
re-verified, network disabled); dimension 384, max length 512, tokenizer family; pooling equals a direct computation
from the transformer's hidden states (mean for E5, CLS for BGE) and differs from the other pooling; E5 `query: ` /
`passage: ` and BGE instruction / no document prefix applied, and the prefix changes the vector; finite, L2-normalised
vectors for English and Arabic; E5 has no unknown tokens on the Arabic sample; repeated encoding identical
(<= 1e-6) and batched vs single within 1e-4.

Adapter compatibility fixes found here (sentence-transformers 6.3.0): the pooling mode is read from the `pooling_mode`
attribute when `get_pooling_mode_str()` does not exist, and `get_embedding_dimension()` is preferred over the renamed
`get_sentence_embedding_dimension()`. Both remain fail-closed and are covered by stand-in tests.

## Measurements (this machine only; no budget applied; nothing about retrieval quality)

`setup/smoke_measure.py`, one process per model, reports in `D:\imedora-model-cache\smoke-reports\`:

| | E5 | BGE |
|---|---|---|
| Load (offline, incl. file re-verification) | 10.4 s | 5.2 s |
| Peak RSS | 1,494 MB | 934 MB |
| Query latency p50 / p95 / max (30 after 5 warm-up, single query) | 23.1 / 28.1 / 36.7 ms | 26.0 / 28.9 / 31.2 ms |
| Documents (256 corpus chunks, batch 32) | 10.9 chunks/s | 9.6 chunks/s |
| Corpus tokens per chunk, mean / p95 / max (prefix included) | 169 / 241 / 633 | 157 / 242 / 672 |
| Chunks over 512 tokens (truncated) | **31 / 4,372 (0.71 %)** | **37 / 4,372 (0.85 %)** |
| Arabic sample: tokens per word, unknown-token share | 1.91, 0.0 % | 5.35, 1.1 % |
| English sample: tokens per word, unknown-token share | 1.41, 0.0 % | 1.35, 0.0 % |

Findings: real tokenizers truncate a small share of chunks (the Stage 3 FakeEncoder maximum of 223 tokens had
suggested none); BGE's English WordPiece vocabulary splits Arabic into near-character pieces. Both are tokenisation
facts, not retrieval results. CPU: Windows 11, 8 torch threads.

## Linux (not verified)

Expected to work with the same pins (`torch` CPU wheels for cp313 manylinux from the same index; all other packages
publish manylinux wheels), and Smart App Control does not exist there. Not executed: validate on Linux / in a container
before relying on it (the Stage 6 symlink and POSIX RSS paths are also unverified there).

## Truncation findings and options (Stage 7.2; policy decision pending)

`setup/truncation_report.py` -> `setup/truncation_report.json` (chunk ids, pages and counts only; regression tests
`tests/test_truncation_report.py`, opt-in exact reproduction and adapter cross-check). Counting = the adapter's:
document prefix + chunk text, special tokens included, no truncation; truncated when > 512.

| | E5 | BGE |
|---|---|---|
| Chunks over 512 tokens | 31 / 4,372 | 37 / 4,372 |
| Max tokens / tokens lost (max) | 633 / 121 | 672 / 160 |
| Max share of a chunk lost | 19 % | 24 % |
| Documents (pages) | Anesthesia (267-271) | Anesthesia (5, 6, 15, 35, 72), LIFEPAK 20e (5-8), Decommissioning SOP (5-6) |

Every truncated chunk is a table-of-contents / index page made of dot leaders (dot share 29-73 % against a corpus
median of 0.9 %); the two models truncate disjoint sets (68 chunks in total) because E5's sentencepiece and BGE's
WordPiece tokenise spaced and unspaced leaders differently. What is cut off is the tail of navigation lists (heading
names, page numbers), not procedural text. The frozen corpus (`e03f461a...`) is unchanged.

Options (none implemented; the choice is a human decision):

1. **Keep and record** (current harness behaviour): truncation is counted per index and per query and reported; the
   lost tail costs only navigation-page heading terms. No change to corpus, index or production. Recommended for the
   pilot.
2. **Collapse dot leaders at embedding time** (corpus untouched): changes the embedded text of 144 chunks (3.3 %) and
   removes truncation completely (max 633 -> 367 E5, 672 -> 388 BGE). Production embeds raw chunk text, so this needs
   the same normalisation in production to stay comparable, plus a recorded change of the index `document_text` rule.
3. **Smaller chunking or controlled overlap**: requires re-ingestion, a new corpus version and hash, and production
   ingestion changes, to fix pages that are navigation-only. Not recommended.
4. **Longer context**: not available - both models have `max_position_embeddings` 512 (architectural limit).
