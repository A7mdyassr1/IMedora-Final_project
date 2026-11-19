"""Stage 1 commands. Every command runs through `evaluation_command`: network disabled, frozen corpus verified first.

    python -m ai.evaluation.xling verify-corpus
    python -m ai.evaluation.xling validate-dataset PATH [--allow-synthetic]
"""
import argparse
import sys
from pathlib import Path
from typing import List, Optional

from ai.evaluation.xling.corpus import CorpusInfo, CorpusIntegrityError
from ai.evaluation.xling.dataset import DatasetValidationError, load_dataset
from ai.evaluation.xling.eligibility import final_gate_ineligibility
from ai.evaluation.xling.preflight import evaluation_command


@evaluation_command
def verify_corpus(corpus: CorpusInfo) -> int:
    print(f"OK corpus {corpus.path}\n   sha256={corpus.sha256} chunks={corpus.chunk_count} documents={corpus.document_count}")
    return 0


@evaluation_command
def validate_dataset(corpus: CorpusInfo, path: Path, allow_synthetic: bool = False) -> int:
    loaded = load_dataset(path, corpus, allow_synthetic=allow_synthetic)
    ds = loaded.dataset
    print(f"OK dataset {ds.dataset_id} ({'SYNTHETIC - not evaluation data' if ds.synthetic else 'real'}) "
          f"sha256={loaded.sha256} topics={len(ds.topics)}")
    for topic in ds.topics:
        reasons = final_gate_ineligibility(topic, dataset_synthetic=ds.synthetic)
        state = "final-gate eligible" if not reasons else "not final-gate eligible: " + "; ".join(reasons)
        print(f"   {topic.topic_id} split={topic.split.value} status={topic.status.value} -> {state}")
    for warning in loaded.warnings:
        print(f"   WARNING (needs human review, not a rejection): {warning}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ai.evaluation.xling")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("verify-corpus", help="verify the frozen evaluation corpus hash")
    vd = sub.add_parser("validate-dataset", help="validate an evaluation dataset against the schema and corpus")
    vd.add_argument("path", type=Path)
    vd.add_argument("--allow-synthetic", action="store_true", help="accept a synthetic test fixture")
    args = parser.parse_args(argv)
    try:
        if args.command == "verify-corpus":
            return verify_corpus()
        return validate_dataset(args.path, allow_synthetic=args.allow_synthetic)
    except (CorpusIntegrityError, DatasetValidationError) as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
