"""python -m ai.benchmarks.semantic_rag --embedder mock|e5 [--model-cache DIR] [--json FILE] [--markdown FILE]

Runs the benchmark (see benchmark.py). Configuration comes from these options only: no .env file is read
(AI_ENVIRONMENT defaults to "test" for this process), nothing is downloaded (e5 loads local files only).
"""
import argparse
import io
import json
import os
import sys


def main(argv=None) -> int:
    os.environ.setdefault("AI_ENVIRONMENT", "test")  # never read ai/.env for a benchmark run
    parser = argparse.ArgumentParser(description="IMedora semantic RAG benchmark (existing retrieval pipeline).")
    parser.add_argument("--embedder", choices=("mock", "e5"), required=True)
    parser.add_argument("--model-cache", help="sentence-transformers cache folder holding the e5 model (no download)")
    parser.add_argument("--json", help="write the full report (metrics, per-query rankings) to this file")
    parser.add_argument("--markdown", help="write the summary table to this file")
    args = parser.parse_args(argv)
    from ai.benchmarks.semantic_rag.benchmark import markdown, run
    report = run(args.embedder, cache_folder=args.model_cache)
    text = markdown(report)
    print(text)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    if args.markdown:
        with open(args.markdown, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    return 0


if __name__ == "__main__":
    if os.name == "nt" and isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
