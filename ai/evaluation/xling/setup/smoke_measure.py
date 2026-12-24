"""Stage 7.1 real-encoder measurements (latency, memory, throughput, truncation, tokenisation). Offline only.

Run once per model, in its own process, with the evaluation venv, from the repository root:

    python ai/evaluation/xling/setup/smoke_measure.py --model e5-small --cache-root D:/imedora-model-cache

Loads the pinned model through the existing adapter from its verified artifact inside network_disabled(), then:
  - RSS before / after loading and at the end, load time;
  - query latency: 5 warm-up queries, then 30 timed single-query encodings (EN and AR alternating);
  - document throughput on 256 corpus chunks (batch 32);
  - real-tokenizer token counts of EVERY corpus chunk as embedded (document prefix included): truncation count;
  - Arabic / English tokenisation statistics (diagnostic).
The report is written write-once to <cache-root>/smoke-reports/. Measurements describe this machine only; no budget is
applied (budgets are a pending decision) and nothing here says anything about retrieval quality.
"""
import argparse
import platform
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT))

EN = ["How do I run the daily auto test on the LIFEPAK 20e defibrillator?", "Decommissioning criteria for medical devices",
      "MRI room safety screening before entry", "What does the battery fault alarm mean?",
      "Preventive maintenance schedule for patient monitors"]
AR = ["كيف أجري الاختبار الذاتي اليومي لجهاز إزالة الرجفان LIFEPAK 20e؟", "معايير إخراج الأجهزة الطبية من الخدمة",
      "فحوصات السلامة قبل دخول غرفة الرنين المغناطيسي", "ماذا يعني إنذار عطل البطارية؟",
      "جدول الصيانة الوقائية لأجهزة مراقبة المرضى"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True, choices=["e5-small", "bge-small-en"])
    parser.add_argument("--cache-root", type=Path, required=True)
    args = parser.parse_args()

    from ai.evaluation.xling.artifacts import ensure_directory, write_frozen_json
    from ai.evaluation.xling.corpus import load_frozen_corpus
    from ai.evaluation.xling.encoders import EncodingSession, real_encoder
    from ai.evaluation.xling.model_artifacts import verify_model_artifact
    from ai.evaluation.xling.model_pins import SETUP_PINS
    from ai.evaluation.xling.network import network_disabled
    from ai.evaluation.xling.resources import ResourceMonitor
    from ai.evaluation.xling.stats import quantile_type7

    key, revision = args.model, SETUP_PINS[args.model]
    monitor = ResourceMonitor()
    with network_disabled():
        corpus = load_frozen_corpus()
        artifact = verify_model_artifact(args.cache_root, key, revision)
        monitor.sample("before_load")
        enc = real_encoder(key, revision, artifact=artifact)
        t0 = time.perf_counter()
        enc.load()
        load_s = time.perf_counter() - t0
        monitor.sample("after_load")
        import sentence_transformers
        import torch
        import transformers

        session = EncodingSession(enc, batch_size=32)
        queries = [q for pair in zip(EN, AR) for q in pair]
        for q in queries[:5]:
            session.queries([q])
        latencies = []
        for i in range(30):
            q = queries[i % len(queries)]
            t = time.perf_counter()
            session.queries([q])
            latencies.append((time.perf_counter() - t) * 1000.0)
        ids = sorted(corpus.chunks)
        sample = [corpus.chunks[c].text for c in ids[:256]]
        t = time.perf_counter()
        session.documents(sample)
        doc_s = time.perf_counter() - t
        monitor.sample("after_documents")

        tok = enc._backend.tokenizer
        scheme = enc.identity.prefix_scheme
        counts = [len(tok(scheme.document_text(corpus.chunks[c].text), add_special_tokens=True,
                          truncation=False)["input_ids"]) for c in ids]
        def tok_stats(texts):
            pieces = [tok(t, add_special_tokens=False)["input_ids"] for t in texts]
            n = sum(len(p) for p in pieces)
            unk = sum(1 for p in pieces for i in p if i == tok.unk_token_id)
            words = sum(len(t.split()) for t in texts)
            return {"tokens": n, "unk_tokens": unk, "unk_fraction": round(unk / n, 4) if n else None,
                    "tokens_per_word": round(n / words, 3)}
        monitor.sample("end")

    ordered = sorted(latencies)
    resources = monitor.report()
    report = {
        "model_key": key, "model": enc.identity.model_name, "revision": revision,
        "manifest_sha256": artifact.manifest_sha256, "measured_at": datetime.now(timezone.utc).isoformat(),
        "machine": {"platform": platform.platform(), "processor": platform.processor(), "python": platform.python_version(),
                    "torch": torch.__version__, "torch_threads": torch.get_num_threads(),
                    "sentence_transformers": sentence_transformers.__version__, "transformers": transformers.__version__},
        "load_seconds": round(load_s, 3),
        "rss_mb": {s.label: None if s.rss_mb is None else round(s.rss_mb, 1) for s in resources.samples},
        "peak_rss_mb": None if resources.peak_rss_mb is None else round(resources.peak_rss_mb, 1),
        "rss_source": resources.rss_source, "resource_errors": list(resources.errors),
        "query_latency_ms": {"n": len(latencies), "warmup": 5, "p50": round(quantile_type7(ordered, 0.5), 2),
                             "p95": round(quantile_type7(ordered, 0.95), 2), "max": round(ordered[-1], 2),
                             "mean": round(statistics.fmean(latencies), 2)},
        "documents": {"n": len(sample), "batch_size": 32, "seconds": round(doc_s, 3),
                      "chunks_per_second": round(len(sample) / doc_s, 1)},
        "corpus_tokenisation": {"chunks": len(counts), "max_tokens": max(counts),
                                "mean_tokens": round(statistics.fmean(counts), 1),
                                "p95_tokens": quantile_type7(sorted(counts), 0.95),
                                "truncated_at_512": sum(1 for c in counts if c > 512)},
        "tokenisation": {"english": tok_stats(EN), "arabic": tok_stats(AR)},
        "note": "machine-specific measurements; no budget applied; says nothing about retrieval quality",
    }
    out_dir = ensure_directory(args.cache_root / "smoke-reports")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = write_frozen_json(out_dir / f"{key}@{revision[:12]}-{stamp}.json", report)
    print(path)
    print({k: report[k] for k in ("load_seconds", "peak_rss_mb", "query_latency_ms", "documents",
                                  "corpus_tokenisation", "tokenisation")})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
