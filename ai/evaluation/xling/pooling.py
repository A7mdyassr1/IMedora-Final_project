"""Pooling (spec section 1.3, step 5): merge the top-10 of every run, add approved gold pages, freeze with a hash.

Pooled topics = every topic listed in `scored_topic_ids` of any pooled run - whether or not retrieval returned
anything for it (empty rankings and missing records are retrieval failures, never a reason to skip a topic).

Pool membership per topic = (top-POOL_DEPTH chunk IDs of every record of every pooled run)
                            UNION (every corpus chunk on an EXPLICITLY APPROVED gold candidate page),
deduplicated by the stable chunk_id and stored sorted.

Gold pages: a page contributes only if its latest `GoldPageApproval` (schemas.py) has status `approved` and was
decided no later than the pool's creation time. Pages never decided ("missing"), rejected or revoked contribute
nothing. Gold approval is never inferred from topic approval, query review or `review.gold_reviewer_ids`.
Every gold candidate page is recorded with its status, reviewer and decision time (provenance).

Records with an empty ranking are kept and listed per topic (`empty_result_run_ids`): they are genuine retrieval
failures and are scored as such, never dropped.

The manifest records each pooled run's manifest and results hashes and the SHA-256 of every planner snapshot the
run depends on (its own Layer C snapshot, or the Layer B producers of derived queries), so a run or snapshot that
changes after pooling is detected as stale by G0. Runs whose planner binding is broken cannot be pooled. It never reaches a judge: judge packets are built from it through a strict whitelist.
Pooling reads no diagnostic label.
"""
from datetime import datetime
from enum import Enum
from typing import Annotated, Dict, List, Literal, Optional, Sequence, Set, Tuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ai.evaluation.xling.bindings import BundleLike, as_bundle, planner_binding_problems
from ai.evaluation.xling.constants import CORPUS_SHA256, ID_PATTERN, POOL_DEPTH, SHA256_PATTERN
from ai.evaluation.xling.corpus import CorpusInfo
from ai.evaluation.xling.dataset import LoadedDataset
from ai.evaluation.xling.determinism import canonical_sha256, content_sha256
from ai.evaluation.xling.results import InputVariant, Layer, RetrievalResult, RunManifest
from ai.evaluation.xling.schemas import GoldApprovalStatus, Topic, effective_gold_page_decisions

Identifier = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
Sha256 = Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]

_AUTHORED = {InputVariant.EN, InputVariant.AR, InputVariant.MIX}


class PoolingError(ValueError):
    def __init__(self, problems: List[str]):
        self.problems = problems
        super().__init__(f"{len(problems)} pooling problem(s):\n  - " + "\n  - ".join(problems[:20]))


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _sorted_unique(values: Sequence[str]) -> bool:
    return list(values) == sorted(set(values))


# ---------------------------------------------------------------------------------------------------------------
# Run identity and linking checks (shared with coverage.py)
# ---------------------------------------------------------------------------------------------------------------
def run_manifest_sha256(manifest: RunManifest) -> str:
    return canonical_sha256(manifest.model_dump(mode="json"))


def _record_key(r: RetrievalResult) -> Tuple[str, str, str, int, int]:
    return (r.topic_id, r.query_id, r.derivation_id or "", r.planner_repeat_id or 0,
            -1 if r.search_call_index is None else r.search_call_index)


def run_results_sha256(results: Sequence[RetrievalResult]) -> str:
    return canonical_sha256([r.model_dump(mode="json") for r in sorted(results, key=_record_key)])


def run_link_problems(manifest: RunManifest, results: Sequence[RetrievalResult], loaded: LoadedDataset,
                      corpus: CorpusInfo) -> List[str]:
    """Every way a run's records fail to link to the dataset, the corpus and their own manifest.

    A run with zero records is allowed (every query may have failed); missing records are counted at scoring.
    """
    rid = manifest.run_id
    problems: List[str] = []
    if manifest.layer not in (Layer.A, Layer.C):
        return [f"{rid}: layer {manifest.layer.value} produces no rankings and cannot be pooled or scored"]
    ds = loaded.dataset
    if (manifest.dataset.dataset_id, manifest.dataset.sha256, manifest.dataset.synthetic) != \
            (ds.dataset_id, loaded.sha256, ds.synthetic):
        problems.append(f"{rid}: run was produced on a different dataset version (stale or mismatched)")
    if manifest.corpus.sha256 != corpus.sha256:
        problems.append(f"{rid}: run corpus hash differs from the verified corpus")
    topics: Dict[str, Topic] = {t.topic_id: t for t in ds.topics}
    scored = set(manifest.dataset.scored_topic_ids)
    if len(scored) != len(manifest.dataset.scored_topic_ids):
        problems.append(f"{rid}: scored_topic_ids contains duplicates")
    unknown = sorted(scored - set(topics))
    if unknown:
        problems.append(f"{rid}: scored topics not in the dataset: {unknown[:5]}")
    seen: Set[Tuple[str, str, str, int, int]] = set()
    config = manifest.query_config
    max_repeat = manifest.planner.repeats if manifest.planner is not None else None
    for r in results:
        where = f"{rid}/{r.topic_id}/{r.query_id}"
        if r.run_id != rid:
            problems.append(f"{where}: record belongs to run {r.run_id}")
        if config is not None and (r.config_id != config.config_id or r.variant is not config.input_variant):
            problems.append(f"{where}: record config/variant does not match the run's query_config")
        key = _record_key(r)
        if key in seen:
            problems.append(f"{where}: duplicate record")
        seen.add(key)
        if (manifest.layer is Layer.C) != (r.planner_repeat_id is not None) or                 (manifest.layer is Layer.C) != (r.search_call_index is not None):
            problems.append(f"{where}: planner_repeat_id and search_call_index are required for layer C "
                            "and not allowed for layer A")
        elif max_repeat is not None and r.planner_repeat_id > max_repeat:
            problems.append(f"{where}: planner_repeat_id {r.planner_repeat_id} exceeds the run's {max_repeat} repeats")
        topic = topics.get(r.topic_id)
        if topic is None:
            problems.append(f"{where}: topic not in the dataset")
            continue
        if r.topic_id not in scored:
            problems.append(f"{where}: topic is not in the run's scored_topic_ids")
        if r.variant in _AUTHORED:
            if r.query_id != f"{r.topic_id}-{r.variant.value}":
                problems.append(f"{where}: query_id does not match the {r.variant.value} query of the topic")
        else:
            derived = next((d for d in topic.derived_queries if d.derivation_id == r.derivation_id), None)
            if derived is None or derived.variant.value != r.variant.value or derived.source_query_id != r.query_id:
                problems.append(f"{where}: derivation {r.derivation_id} is not a {r.variant.value} of {r.query_id}")
        if len(r.results) > manifest.top_k:
            problems.append(f"{where}: more results than the run's top_k")
        for item in r.results:
            chunk = corpus.chunks.get(item.chunk_id)
            if chunk is None:
                problems.append(f"{where}: chunk {item.chunk_id} is not in the frozen corpus")
            elif (chunk.document_id, chunk.page) != (item.document_id, item.page):
                problems.append(f"{where}: chunk {item.chunk_id} document/page do not match the corpus")
    return problems


def top_chunk_ids(record: RetrievalResult, depth: int = POOL_DEPTH) -> List[str]:
    return [r.chunk_id for r in sorted(record.results, key=lambda r: r.rank)][:depth]


# ---------------------------------------------------------------------------------------------------------------
# Pool manifest
# ---------------------------------------------------------------------------------------------------------------
class GoldPageState(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    REVOKED = "revoked"
    MISSING = "missing"   # never decided: contributes nothing


class PoolGoldPage(_Strict):
    """Provenance of one gold candidate page at pooling time."""
    document_id: Identifier
    page: int = Field(ge=1)
    state: GoldPageState
    reviewer_id: Optional[Identifier] = None
    decided_at: Optional[AwareDatetime] = None
    chunk_ids: Tuple[str, ...] = ()

    @model_validator(mode="after")
    def _consistent(self) -> "PoolGoldPage":
        if (self.state is GoldPageState.MISSING) != (self.reviewer_id is None) or \
                (self.reviewer_id is None) != (self.decided_at is None):
            raise ValueError(f"{self.document_id} p{self.page}: reviewer and time are required exactly for decided pages")
        if not _sorted_unique(self.chunk_ids):
            raise ValueError(f"{self.document_id} p{self.page}: chunk_ids must be sorted and unique")
        if (self.state is GoldPageState.APPROVED) != bool(self.chunk_ids):
            raise ValueError(f"{self.document_id} p{self.page}: only an approved page contributes chunks, and must")
        return self


class PoolRun(_Strict):
    run_id: Identifier
    layer: Layer
    config_id: Identifier
    manifest_sha256: Sha256
    results_sha256: Sha256
    n_records: int = Field(ge=0)
    n_empty_records: int = Field(ge=0)
    scored_topic_ids: Tuple[Identifier, ...]
    planner_snapshot_sha256s: Tuple[Sha256, ...] = ()
    eligible_for_final_gates: bool


class PoolTopic(_Strict):
    topic_id: Identifier
    chunk_ids: Tuple[str, ...]          # may be empty: nothing retrieved and no approved gold page
    run_chunk_ids: Tuple[str, ...]
    gold_chunk_ids: Tuple[str, ...] = ()
    gold_pages: Tuple[PoolGoldPage, ...] = ()
    empty_result_run_ids: Tuple[Identifier, ...] = ()

    @model_validator(mode="after")
    def _union(self) -> "PoolTopic":
        for name in ("chunk_ids", "run_chunk_ids", "gold_chunk_ids", "empty_result_run_ids"):
            if not _sorted_unique(getattr(self, name)):
                raise ValueError(f"{self.topic_id}: {name} must be sorted and unique")
        approved = sorted({c for p in self.gold_pages if p.state is GoldPageState.APPROVED for c in p.chunk_ids})
        if list(self.gold_chunk_ids) != approved:
            raise ValueError(f"{self.topic_id}: gold_chunk_ids must be exactly the chunks of approved gold pages")
        if set(self.chunk_ids) != set(self.run_chunk_ids) | set(self.gold_chunk_ids):
            raise ValueError(f"{self.topic_id}: chunk_ids must be the union of run and gold chunks")
        return self


class PoolManifest(_Strict):
    schema_version: Literal["imedora.xling.pool/3"]
    pool_id: Identifier
    created_at: AwareDatetime
    depth: Literal[10]
    corpus_sha256: Literal["e03f461a9d40b7fef750755f4fec9b9adb2e03d18b570278a47d39d688db6ad9"]
    dataset_id: Identifier
    dataset_sha256: Sha256
    dataset_synthetic: bool
    runs: Tuple[PoolRun, ...] = Field(min_length=1)
    topics: Tuple[PoolTopic, ...] = Field(min_length=1)
    pool_sha256: Sha256

    @model_validator(mode="after")
    def _verify(self) -> "PoolManifest":
        if [r.run_id for r in self.runs] != sorted({r.run_id for r in self.runs}):
            raise ValueError("pool runs must be unique and sorted by run_id")
        if [t.topic_id for t in self.topics] != sorted({t.topic_id for t in self.topics}):
            raise ValueError("pool topics must be unique and sorted by topic_id")
        if {t.topic_id for t in self.topics} != {t for r in self.runs for t in r.scored_topic_ids}:
            raise ValueError("pool topics must be exactly the scored topics of the pooled runs")
        for topic in self.topics:
            for page in topic.gold_pages:
                if page.decided_at is not None and page.decided_at > self.created_at:
                    raise ValueError(f"{topic.topic_id}: gold decision dated after the pool was created")
        expected = content_sha256(self.model_dump(mode="json"), "pool_sha256")
        if expected != self.pool_sha256:
            raise ValueError(f"pool_sha256 mismatch: content hashes to {expected}")
        return self

    def items(self) -> List[Tuple[str, str]]:
        return [(t.topic_id, c) for t in self.topics for c in t.chunk_ids]

    def topic(self, topic_id: str) -> Optional[PoolTopic]:
        return next((t for t in self.topics if t.topic_id == topic_id), None)


def gold_page_provenance(topic: Topic, corpus: CorpusInfo, created_at: datetime) -> Tuple[List[PoolGoldPage], List[str]]:
    """Provenance for every gold candidate page of the topic, plus problems (decisions dated after the pool)."""
    pages, problems = [], []
    for (doc, page), decision in sorted(effective_gold_page_decisions(topic).items()):
        if decision is None:
            pages.append(PoolGoldPage(document_id=doc, page=page, state=GoldPageState.MISSING))
            continue
        if decision.at > created_at:
            problems.append(f"{topic.topic_id}: gold decision for {doc} p{page} is dated after the pool creation time")
            continue
        state = GoldPageState(decision.status.value)
        chunk_ids = tuple(corpus.chunk_ids_on_page(doc, page)) if decision.status is GoldApprovalStatus.APPROVED else ()
        if state is GoldPageState.APPROVED and not chunk_ids:
            problems.append(f"{topic.topic_id}: approved gold page {doc} p{page} has no chunks in the frozen corpus")
            continue
        pages.append(PoolGoldPage(document_id=doc, page=page, state=state, reviewer_id=decision.reviewer_id,
                                  decided_at=decision.at, chunk_ids=tuple(sorted(chunk_ids))))
    return pages, problems


def build_pool(pool_id: str, created_at: datetime, loaded: LoadedDataset, corpus: CorpusInfo,
               runs: Sequence[BundleLike]) -> PoolManifest:
    """`runs`: RunBundles, or (manifest, results) / (manifest, results, planner_snapshots) tuples."""
    if corpus.sha256 != CORPUS_SHA256:  # pragma: no cover - CorpusInfo is only created for the frozen corpus
        raise PoolingError(["corpus is not the frozen evaluation corpus"])
    bundles = [as_bundle(r) for r in runs]
    problems: List[str] = []
    if not bundles:
        problems.append("no runs to pool")
    run_ids = [b.run_id for b in bundles]
    if len(run_ids) != len(set(run_ids)):
        problems.append("the same run_id is offered twice")
    for b in bundles:
        problems.extend(run_link_problems(b.manifest, b.results, loaded, corpus))
        problems.extend(planner_binding_problems(b.manifest, b.results, b.planner_snapshots, loaded, corpus)[0])
    if problems:
        raise PoolingError(problems)

    topics = {t.topic_id: t for t in loaded.dataset.topics}
    pooled_topic_ids = sorted({t for b in bundles for t in b.manifest.dataset.scored_topic_ids})
    from_runs: Dict[str, Set[str]] = {t: set() for t in pooled_topic_ids}
    empty_runs: Dict[str, Set[str]] = {t: set() for t in pooled_topic_ids}
    pool_runs = []
    for b in bundles:
        manifest, results = b.manifest, b.results
        for record in results:
            from_runs[record.topic_id].update(top_chunk_ids(record))
            if not record.results:
                empty_runs[record.topic_id].add(manifest.run_id)
        pool_runs.append(PoolRun(
            run_id=manifest.run_id, layer=manifest.layer, config_id=manifest.query_config.config_id,
            manifest_sha256=run_manifest_sha256(manifest), results_sha256=run_results_sha256(results),
            n_records=len(results), n_empty_records=sum(1 for r in results if not r.results),
            scored_topic_ids=tuple(sorted(set(manifest.dataset.scored_topic_ids))),
            planner_snapshot_sha256s=b.snapshot_sha256s(),
            eligible_for_final_gates=manifest.eligible_for_final_gates,
        ))

    pool_topics = []
    for topic_id in pooled_topic_ids:
        gold_pages, gold_problems = gold_page_provenance(topics[topic_id], corpus, created_at)
        problems.extend(gold_problems)
        gold = sorted({c for p in gold_pages if p.state is GoldPageState.APPROVED for c in p.chunk_ids})
        run_chunks = from_runs[topic_id]
        pool_topics.append(PoolTopic(
            topic_id=topic_id, chunk_ids=tuple(sorted(run_chunks | set(gold))), run_chunk_ids=tuple(sorted(run_chunks)),
            gold_chunk_ids=tuple(gold), gold_pages=tuple(gold_pages),
            empty_result_run_ids=tuple(sorted(empty_runs[topic_id])),
        ))
    if problems:
        raise PoolingError(problems)

    content = dict(
        schema_version="imedora.xling.pool/3", pool_id=pool_id, created_at=created_at, depth=POOL_DEPTH,
        corpus_sha256=CORPUS_SHA256, dataset_id=loaded.dataset.dataset_id, dataset_sha256=loaded.sha256,
        dataset_synthetic=loaded.dataset.synthetic,
        runs=tuple(sorted(pool_runs, key=lambda r: r.run_id)), topics=tuple(pool_topics),
    )
    draft = PoolManifest.model_construct(**content, pool_sha256="0" * 64)
    digest = content_sha256(draft.model_dump(mode="json"), "pool_sha256")
    return PoolManifest.model_validate({**draft.model_dump(mode="json"), "pool_sha256": digest})
