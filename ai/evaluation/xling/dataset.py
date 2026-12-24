"""Dataset loading and validation.

`load_dataset` requires a `CorpusInfo`, which only `load_frozen_corpus` can create, so a dataset is never
loaded against an unverified corpus. Loading:
  1. reads UTF-8 JSON strictly (no BOM, no duplicate keys, no NaN/Infinity);
  2. validates the schema (schemas.Dataset), including the reviewer-approval rule; strong evidence of patient
     information blocks the dataset;
  3. refuses synthetic datasets unless the caller explicitly allows them (tests only);
  4. checks every gold candidate document and page against the frozen corpus (a page with no chunks is an error,
     because nothing on it can ever be retrieved);
  5. returns weak patient-information signals (digit runs, e-mail addresses) and reviewer advisories as WARNINGS
     for a human to check - they never reject a dataset on their own.
"""
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Tuple

from pydantic import ValidationError

from ai.evaluation.xling.corpus import CorpusInfo
from ai.evaluation.xling.rules import WARNING, approval_advisories, iter_free_text, patient_information_findings
from ai.evaluation.xling.schemas import Dataset


class DatasetValidationError(ValueError):
    def __init__(self, path: Path, errors: List[str]):
        self.path, self.errors = path, errors
        super().__init__(f"{path}: {len(errors)} validation error(s):\n  - " + "\n  - ".join(errors))


class SyntheticDataError(DatasetValidationError):
    """A synthetic (test fixture) dataset was offered where real evaluation data is required."""


@dataclass(frozen=True)
class LoadedDataset:
    dataset: Dataset
    path: Path
    sha256: str  # of the file bytes, recorded later in run manifests
    warnings: Tuple[str, ...] = ()


def _reject_duplicate_keys(pairs: List[Tuple[str, Any]]) -> dict:
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError(f"duplicate JSON key {key!r}")
        seen[key] = value
    return seen


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-standard JSON constant {name}")


def read_json_strict(path: Path) -> Tuple[Any, str]:
    data = Path(path).read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        raise DatasetValidationError(path, ["file starts with a UTF-8 BOM; save as plain UTF-8"])
    try:
        text = data.decode("utf-8")
        raw = json.loads(text, object_pairs_hook=_reject_duplicate_keys, parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError) as exc:
        raise DatasetValidationError(path, [f"invalid JSON: {exc}"]) from exc
    return raw, hashlib.sha256(data).hexdigest()


def corpus_reference_errors(dataset: Dataset, corpus: CorpusInfo) -> List[str]:
    errors = []
    if dataset.corpus_sha256 != corpus.sha256:
        errors.append("dataset corpus_sha256 does not match the verified corpus")
    for topic in dataset.topics:
        for doc in topic.gold_candidates.documents:
            if doc.document_id not in corpus.pages_by_document:
                errors.append(f"{topic.topic_id}: gold document {doc.document_id!r} is not in the frozen corpus")
                continue
            for ref in doc.pages:
                if not corpus.has_page(doc.document_id, ref.page):
                    errors.append(f"{topic.topic_id}: {doc.document_id} page {ref.page} has no chunks in the frozen corpus")
        for variant in ("EN", "AR", "MIX"):
            validation = getattr(topic.queries, variant).validation
            for ref in (validation.evidence_checked if validation else ()):
                if not corpus.has_page(ref.document_id, ref.page):
                    errors.append(f"{topic.topic_id}-{variant}: validation evidence {ref.document_id} page {ref.page} "
                                  "is not in the frozen corpus")
    return errors


def load_dataset(path: Path, corpus: CorpusInfo, *, allow_synthetic: bool = False) -> LoadedDataset:
    if not isinstance(corpus, CorpusInfo):
        raise TypeError("load_dataset needs the CorpusInfo returned by load_frozen_corpus()")
    path = Path(path)
    raw, digest = read_json_strict(path)
    try:
        dataset = Dataset.model_validate(raw)
    except ValidationError as exc:
        raise DatasetValidationError(
            path, [f"{'.'.join(str(p) for p in e['loc']) or '<root>'}: {e['msg']}" for e in exc.errors()]
        ) from None
    if dataset.synthetic and not allow_synthetic:
        raise SyntheticDataError(path, ["synthetic dataset: test fixture only, never evaluation data"])
    errors = corpus_reference_errors(dataset, corpus)
    if errors:
        raise DatasetValidationError(path, errors)
    warnings = [f"patient-information warning: {w}" for w in
                patient_information_findings(iter_free_text(dataset.model_dump(mode="json")), WARNING)]
    warnings += [f"{t.topic_id}: {note}" for t in dataset.topics for note in approval_advisories(t)]
    return LoadedDataset(dataset=dataset, path=path, sha256=digest, warnings=tuple(warnings))
