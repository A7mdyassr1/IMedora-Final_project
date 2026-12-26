"""Synthetic builders for Stage 2 tests: run manifests, retrieval records and a full pool -> judge -> label pipeline.

Everything here is SYNTHETIC: runs are hand-made rankings over real corpus chunk IDs (no model, no retrieval),
grades come from a deterministic test function (no human judgment), and SYNTHETIC_REVISION is a placeholder that
only satisfies the 40-hex format - it is not a model revision.
"""
import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from ai.evaluation.xling.constants import CORPUS_SHA256
from ai.evaluation.xling.corpus import CorpusInfo
from ai.evaluation.xling.dataset import LoadedDataset
from ai.evaluation.xling.judging import (
    FinalLabelSet, Judgment, JudgmentSet, JudgePacket, Purpose, disputed_items, finalize_labels, item_id_for,
    make_packet, seal_judgment_set,
)
from ai.evaluation.xling.pooling import PoolManifest, build_pool
from ai.evaluation.xling.results import PlannerOutput, RetrievalResult, RunManifest

SYNTHETIC_REVISION = "0" * 40      # format placeholder only - NOT a model revision
SYNTHETIC_COMMIT = "1" * 40        # format placeholder only - NOT a git commit
T0 = datetime(2026, 11, 19, 0, 0, tzinfo=timezone.utc)
AUTHORED = ("EN", "AR", "MIX")


def doc_chunks(corpus: CorpusInfo, document_id: str, n: int, offset: int = 0) -> List[str]:
    ids = sorted(c for c, ch in corpus.chunks.items() if ch.document_id == document_id)
    return ids[offset:offset + n]


def manifest(loaded: LoadedDataset, run_id: str, *, layer: str = "A", config_id: str = "A1", variant: str = "EN",
             top_k: int = 10, dirty: bool = False, eligible: bool = False,
             scored: Optional[Sequence[str]] = None, repeats: int = 1, snapshot=None,
             model_name: str = "SYNTHETIC-model", model_revision: str = SYNTHETIC_REVISION) -> RunManifest:
    m = {
        "schema_version": "imedora.xling.run/1", "run_id": run_id, "layer": layer, "created_at": "2026-11-19T00:00:00Z",
        "harness": {"git_commit": SYNTHETIC_COMMIT, "dirty": dirty, "stage": 2},
        "corpus": {"sha256": CORPUS_SHA256, "chunk_count": 4372, "document_count": 8},
        "dataset": {"dataset_id": loaded.dataset.dataset_id, "sha256": loaded.sha256,
                    "topic_count": len(loaded.dataset.topics),
                    "scored_topic_ids": list(scored) if scored is not None
                    else [t.topic_id for t in loaded.dataset.topics],
                    "synthetic": loaded.dataset.synthetic},
        "environment": {"python": "3.13", "os": "synthetic", "cpu": "synthetic", "ram_gb": 0, "packages": {}},
        "top_k": top_k, "seed": 1, "eligible_for_final_gates": eligible,
    }
    if layer in ("A", "C"):
        m.update(
            model={"name": model_name, "revision": model_revision, "embedding_dim": 384,
                   "max_seq_length": 512, "pooling": "mean", "normalize": True},
            encoding={"document_prefix": "", "query_prefix": "", "query_instruction": None, "batch_size": 1,
                      "dtype": "float32", "device": "cpu", "threads": 1},
            query_config={"config_id": config_id, "input_variant": variant},
            index={"sha256": "2" * 64, "built_from_corpus_sha256": CORPUS_SHA256, "truncated_documents": 0,
                   "build_seconds": 0.0},
        )
    if layer in ("B", "C"):
        if snapshot is not None:
            from ai.evaluation.xling.layer_b import planner_block
            m["planner"] = planner_block(snapshot)
            m["harness"] = snapshot.harness.model_dump(mode="json")
        else:
            m["planner"] = {"provider": "SYNTHETIC", "model": "SYNTHETIC", "temperature": 0.0, "prompt_variant": "P0",
                            "prompt_sha256": {"ai/prompts/chatbot/plan.md": "3" * 64}, "repeats": repeats}
    return RunManifest.model_validate(m)


def record(corpus: CorpusInfo, run_id: str, topic_id: str, chunk_ids: Sequence[str], *, config_id: str = "A1",
           variant: str = "EN", derivation_id: Optional[str] = None, source_variant: str = "AR",
           repeat: Optional[int] = None, query_text: Optional[str] = None,
           call_index: Optional[int] = None) -> RetrievalResult:
    query_id = f"{topic_id}-{variant}" if variant in AUTHORED else f"{topic_id}-{source_variant}"
    return RetrievalResult.model_validate({
        "schema_version": "imedora.xling.retrieval_result/1", "run_id": run_id, "config_id": config_id,
        "topic_id": topic_id, "query_id": query_id, "variant": variant, "derivation_id": derivation_id,
        "planner_repeat_id": repeat, "search_call_index": call_index,
        "query_text_sha256": hashlib.sha256(query_text.encode()).hexdigest() if query_text is not None else "4" * 64,
        "embedded_text_sha256": "5" * 64,
        "query_tokens": 8, "query_truncated": False,
        "results": [{"rank": i + 1, "chunk_id": c, "document_id": corpus.chunks[c].document_id,
                     "page": corpus.chunks[c].page, "score": round(1.0 - 0.01 * i, 4)} for i, c in enumerate(chunk_ids)],
        "latency_ms": {"embed": 0, "search": 0, "total": 0},
    })


def two_runs(loaded: LoadedDataset, corpus: CorpusInfo):
    """Run R-A1 (EN) and R-A7 (AR) over SYN-T01 (LIFEPAK) and SYN-T02 (decommissioning SOP), overlapping top-10s."""
    lifepak = doc_chunks(corpus, "manuals-lifepak-lifepak-20e", 16)
    sop = doc_chunks(corpus, "sops-decommissioning-medical-devices", 16)
    m1 = manifest(loaded, "R-A1", config_id="A1", variant="EN", scored=("SYN-T01", "SYN-T02"))
    r1 = [record(corpus, "R-A1", "SYN-T01", lifepak[0:10], config_id="A1", variant="EN"),
          record(corpus, "R-A1", "SYN-T02", sop[0:10], config_id="A1", variant="EN")]
    m2 = manifest(loaded, "R-A7", config_id="A7", variant="AR", scored=("SYN-T01", "SYN-T02"))
    r2 = [record(corpus, "R-A7", "SYN-T01", lifepak[5:15], config_id="A7", variant="AR"),
          record(corpus, "R-A7", "SYN-T02", sop[6:16], config_id="A7", variant="AR")]
    return [(m1, r1), (m2, r2)]


def planner_output(run_id: str, topic_id: str, repeat: int, *, variant: str = "AR", tool_called: bool = True,
                   prompt_variant: str = "P0") -> PlannerOutput:
    query = f"SYNTHETIC planner query {topic_id} repeat {repeat}"
    return PlannerOutput.model_validate({
        "schema_version": "imedora.xling.planner_output/1", "run_id": run_id, "topic_id": topic_id,
        "query_id": f"{topic_id}-{variant}", "source_variant": variant, "planner_repeat_id": repeat,
        "prompt_variant": prompt_variant, "tool_called": tool_called,
        "emitted_query": query if tool_called else None,
        "emitted_query_sha256": hashlib.sha256(query.encode()).hexdigest() if tool_called else None,
        "latency_ms": 1.0,
    })


def default_grade(judge_id: str, topic_id: str, chunk_id: str) -> Optional[int]:
    """Deterministic SYNTHETIC grade: identical for both primary judges (no disputes)."""
    return int(hashlib.sha256(f"{topic_id}|{chunk_id}".encode()).hexdigest(), 16) % 4


@dataclass
class Pipeline:
    pool: PoolManifest
    packets: Dict[str, JudgePacket]
    primary: List[JudgmentSet]
    adjudication: Optional[JudgmentSet]
    labels: Optional[FinalLabelSet]


def judge(packet: JudgePacket, pool: PoolManifest, grade_fn: Callable[[str, str, str], Optional[int]],
          submitted_at: datetime = T0 + timedelta(hours=2)) -> JudgmentSet:
    lookup = {item_id_for(pool.pool_sha256, t, c): (t, c) for t, c in pool.items()}
    judgments = []
    for item in packet.items:
        topic_id, chunk_id = lookup[item.item_id]
        grade = grade_fn(packet.judge_id, topic_id, chunk_id)
        judgments.append(Judgment(item_id=item.item_id, grade=grade, cannot_judge=grade is None))
    return seal_judgment_set(packet, judgments, submitted_at)


def run_pipeline(loaded: LoadedDataset, corpus: CorpusInfo, runs, *, grade_fn=default_grade,
                 adjudicator_fn: Optional[Callable[[str, str, str], Optional[int]]] = None,
                 judges: Tuple[str, str, str] = ("SYN-J1", "SYN-J2", "SYN-J3"), seed: int = 7,
                 finalize: bool = True) -> Pipeline:
    pool = build_pool("SYN-POOL-1", T0 + timedelta(hours=1), loaded, corpus, runs)
    packets = {}
    primary = []
    for judge_id in judges[:2]:
        packet = make_packet(pool, loaded, corpus, judge_id=judge_id, shuffle_seed=seed)
        packets[packet.packet_id] = packet
        primary.append(judge(packet, pool, grade_fn))
    adjudication = None
    disputed = disputed_items(pool, packets, primary)
    if disputed and adjudicator_fn is not None:
        packet = make_packet(pool, loaded, corpus, judge_id=judges[2], shuffle_seed=seed,
                             purpose=Purpose.ADJUDICATION, item_keys=disputed)
        packets[packet.packet_id] = packet
        adjudication = judge(packet, pool, adjudicator_fn)
    labels = None
    if finalize:
        labels = finalize_labels("SYN-LABELS-1", T0 + timedelta(hours=3), pool, loaded, packets, primary, adjudication)
    return Pipeline(pool, packets, primary, adjudication, labels)


# ---------------------------------------------------------------------------------------------------------------
# Planner snapshots (Stage 4)
# ---------------------------------------------------------------------------------------------------------------
from ai.evaluation.xling.planner import (  # noqa: E402
    FixturePlanner, PlannerIdentity, PlannerResponse, ToolCall, execute_planner, load_planner_fixture,
    p0_prompt_identity, p1_prompt_identity,
)
from ai.evaluation.xling.results import HarnessInfo, InputVariant  # noqa: E402

PLANNER_FIXTURE = __import__("pathlib").Path(__file__).resolve().parents[1] / "fixtures" / "synthetic_planner_responses.json"
SYN_HARNESS = HarnessInfo(git_commit=SYNTHETIC_COMMIT, dirty=False, stage=2)
P1_PLACEHOLDER = ("SYN-P1-PLACEHOLDER", "SYNTHETIC P1 placeholder prompt - not a real experimental prompt")


class ScriptedPlanner:
    """SYNTHETIC planner: fn(planner_input) -> PlannerResponse or None (missing output)."""

    def __init__(self, fn, identity: Optional[PlannerIdentity] = None):
        self.identity = identity or PlannerIdentity(provider="SYNTHETIC-scripted", model="SYNTHETIC", temperature=0.0)
        self._fn = fn

    def plan(self, planner_input, prompt):
        return self._fn(planner_input)


def search_response(query: str, **args) -> PlannerResponse:
    return PlannerResponse(tool_calls=(ToolCall(tool="search_documents", arguments={"query": query, **args}),),
                           latency_ms=1.0)


def scripted_query(topic_id: str, repeat: int) -> str:
    return f"SYNTHETIC planner query {topic_id} repeat {repeat}"


def layer_c_snapshot(loaded, corpus, run_id: str, topics: Sequence[str], repeats: int, fn=None,
                     variant: str = "AR", created_at: datetime = T0):
    fn = fn or (lambda i: search_response(scripted_query(i.topic_id, i.planner_repeat_id), top_k=10))
    return execute_planner(layer="C", run_id=run_id, snapshot_id=f"SNAP-{run_id}", loaded=loaded, corpus=corpus,
                           planner=ScriptedPlanner(fn), prompt=p0_prompt_identity(), input_variant=InputVariant(variant),
                           repeats=repeats, harness=SYN_HARNESS, created_at=created_at, topic_ids=topics)


def fixture_layer_b_snapshots(loaded, corpus):
    """The Layer B runs that produced the fixture's frozen SYN-T04 AR_mt_en texts (P0 repeats 1-2, P1 repeat 1)."""
    planner = FixturePlanner(load_planner_fixture(PLANNER_FIXTURE))
    common = dict(layer="B", loaded=loaded, corpus=corpus, planner=planner, input_variant=InputVariant.AR,
                  harness=SYN_HARNESS, created_at=T0 - timedelta(hours=1), topic_ids=["SYN-T04"])
    return (execute_planner(run_id="SYN-LAYERB-RUN-0001", snapshot_id="SNAP-LB-0001", prompt=p0_prompt_identity(),
                            repeats=2, **common),
            execute_planner(run_id="SYN-LAYERB-RUN-0002", snapshot_id="SNAP-LB-0002",
                            prompt=p1_prompt_identity(*P1_PLACEHOLDER), repeats=1, **common))


# ---------------------------------------------------------------------------------------------------------------
# Synthetic model snapshots (Stage 6.4) - placeholder bytes, NOT model weights
# ---------------------------------------------------------------------------------------------------------------
def make_fake_snapshot(cache_root, model_key: str, revision: str, files=None, *, with_manifest: bool = True):
    """Create <cache_root>/hub/models--org--name/snapshots/<revision>/ with SYNTHETIC files and (optionally) its
    write-once manifest. Returns the snapshot directory."""
    from pathlib import Path as _P
    from ai.evaluation.xling.model_artifacts import (
        create_model_manifest, snapshot_dir, write_model_manifest,
    )
    from ai.evaluation.xling.model_specs import MODEL_REGISTRY
    files = files or {
        "config.json": b'{"SYNTHETIC": true}', "modules.json": b"[]",
        "model.safetensors": bytes(range(256)) * 16, "1_Pooling/config.json": b'{"SYNTHETIC": "pooling"}',
    }
    directory = snapshot_dir(_P(cache_root), MODEL_REGISTRY[model_key].name, revision)
    directory.mkdir(parents=True)
    for rel, data in files.items():
        target = directory / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    if with_manifest:
        (_P(cache_root) / "manifests").mkdir(exist_ok=True)
        write_model_manifest(cache_root, create_model_manifest(cache_root, model_key, revision, T0))
    return directory
