"""Truncation report for the pinned real tokenizers (Stage 7.2). Evaluation venv, offline, read-only.

    python ai/evaluation/xling/setup/truncation_report.py --out ai/evaluation/xling/setup/truncation_report.json

Counts every chunk of the FROZEN corpus exactly as the adapter does (EncodingSession -> document prefix + chunk text,
tokenizer(add_special_tokens=True, truncation=False)); a chunk is truncated when its count exceeds the model's
max_seq_length (512). The report lists chunk ids, pages and counts only - never chunk text - plus the analysis of the
"collapse dot leaders at embedding time" option. The corpus is not modified; nothing is truncated or rewritten here.
"""
import argparse
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT))

LEADER = re.compile(r"(?:\.\s?){4,}")   # dot leaders of tables of contents / indexes ("....", ". . . .")


def build(cache_root: Path) -> dict:
    from transformers import AutoTokenizer

    from ai.evaluation.xling.corpus import load_frozen_corpus
    from ai.evaluation.xling.encoders import PrefixScheme
    from ai.evaluation.xling.model_artifacts import verify_model_artifact
    from ai.evaluation.xling.model_pins import PILOT_PINS
    from ai.evaluation.xling.model_specs import MODEL_REGISTRY
    from ai.evaluation.xling.network import network_disabled

    report = {"schema_version": "imedora.xling.truncation_report/1", "models": {}}
    with network_disabled():
        corpus = load_frozen_corpus()
        report["corpus_sha256"] = corpus.sha256
        report["counting"] = ("document_prefix + chunk.text, tokenizer(add_special_tokens=True, truncation=False); "
                              "truncated when tokens > max_seq_length")
        ids = sorted(corpus.chunks)
        for key in sorted(PILOT_PINS):
            spec = MODEL_REGISTRY[key]
            artifact = verify_model_artifact(cache_root, key, PILOT_PINS[key])
            tok = AutoTokenizer.from_pretrained(str(artifact.directory), local_files_only=True)
            scheme = PrefixScheme.from_spec(spec)
            count = lambda text: len(tok(scheme.document_text(text), add_special_tokens=True,  # noqa: E731
                                         truncation=False)["input_ids"])
            counts = {c: count(corpus.chunks[c].text) for c in ids}
            collapsed = {c: count(LEADER.sub(" ... ", corpus.chunks[c].text)) for c in ids}
            truncated = [{"chunk_id": c, "document_id": corpus.chunks[c].document_id, "page": corpus.chunks[c].page,
                          "tokens": n, "chars": len(corpus.chunks[c].text), "tokens_lost": n - spec.max_seq_length}
                         for c, n in counts.items() if n > spec.max_seq_length]
            report["models"][key] = {
                "model": spec.name, "revision": PILOT_PINS[key], "manifest_sha256": artifact.manifest_sha256,
                "tokenizer_class": type(tok).__name__, "max_seq_length": spec.max_seq_length,
                "n_chunks": len(ids), "n_truncated": len(truncated), "max_tokens": max(counts.values()),
                "truncated": truncated,
                "all_truncated_are_dot_leader_pages": all(LEADER.search(corpus.chunks[t["chunk_id"]].text)
                                                          for t in truncated),
                "option_collapse_dot_leaders": {
                    "chunks_whose_embedded_text_would_change": sum(1 for c in ids if LEADER.search(corpus.chunks[c].text)),
                    "max_tokens_after": max(collapsed.values()),
                    "n_truncated_after": sum(1 for n in collapsed.values() if n > spec.max_seq_length)},
            }
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cache-root", type=Path, default=None)
    args = parser.parse_args()
    from ai.evaluation.xling.model_artifacts import DEFAULT_MODEL_CACHE_DIR
    report = build(args.cache_root or DEFAULT_MODEL_CACHE_DIR)
    with open(args.out, "x", encoding="utf-8", newline="\n") as handle:     # never overwrites
        json.dump(report, handle, ensure_ascii=False, indent=1, sort_keys=True)
        handle.write("\n")
    for key, m in report["models"].items():
        print(f"{key}: {m['n_truncated']} truncated (max {m['max_tokens']}), "
              f"collapse option -> {m['option_collapse_dot_leaders']['n_truncated_after']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
