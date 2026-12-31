"""Blind relevance judging (spec section 1.3, step 6).

Judge packets
  A packet item carries ONLY the fields in ITEM_FIELDS: an opaque item_id, the topic_id, the information need
  (EN and AR), the document name, the page and the chunk text. No model, configuration, run, rank, score,
  pool provenance or gold-candidate flag can be represented (models forbid extra fields; tests enforce the list).
  Item order is shuffled per judge and purpose with SplitMix64 seeded from the recorded `shuffle_seed`:
  topic order is shuffled, then items within each topic.

Grades: 0 not relevant, 1 related/partial, 2 relevant, 3 fully answers. A judge may mark `cannot_judge`.

Final labels
  Two primary judges grade every pooled item. An item goes to a third (adjudicating) judge when either primary
  judge could not judge it or the grades differ by >= ADJUDICATION_GAP (2). Otherwise:
    equal grades        -> that grade                      (rule "agreement")
    grades differ by 1  -> the LOWER grade                 (rule "lower_of_adjacent", conservative)
  The adjudicator sees a blind packet of the disputed items only (not the primary grades); their grade is final.
  Judges must be three different people. Final labels are frozen in a FinalLabelSet with its own hash, linked to
  the pool hash and the hashes of every judgment set used.

Agreement (approved policy): QUADRATIC weighted Cohen's kappa on the two primary judges' grades is the primary
pilot agreement measure, with pilot threshold PILOT_KAPPA_THRESHOLD (0.60); LINEAR weighted kappa is reported as a
secondary diagnostic only. Items with a cannot_judge are excluded from kappa and counted. The pilot status is a
pilot diagnostic, not a final acceptance gate.
"""
import hashlib
from datetime import datetime
from enum import Enum
from typing import Annotated, Dict, List, Literal, Mapping, Optional, Sequence, Tuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ai.evaluation.xling.constants import (
    ADJUDICATION_GAP, CORPUS_SHA256, GRADES, ID_PATTERN, PILOT_KAPPA_THRESHOLD, SHA256_PATTERN,
)
from ai.evaluation.xling.corpus import CorpusInfo
from ai.evaluation.xling.dataset import LoadedDataset
from ai.evaluation.xling.determinism import SplitMix64, content_sha256, derive_seed
from ai.evaluation.xling.pooling import PoolManifest

Identifier = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
Sha256 = Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]
Grade = Annotated[int, Field(ge=0, le=3)]

ITEM_FIELDS = ("item_id", "topic_id", "information_need_en", "information_need_ar", "document_name", "page",
               "chunk_text")
PACKET_FIELDS = ("schema_version", "packet_id", "purpose", "judge_id", "pool_sha256", "shuffle_seed", "items",
                 "packet_sha256")


class JudgingError(ValueError):
    def __init__(self, problems: List[str]):
        self.problems = problems
        super().__init__(f"{len(problems)} judging problem(s):\n  - " + "\n  - ".join(problems[:20]))


class IncompleteJudgingError(JudgingError):
    """Items still need a (third-judge) adjudication before labels can be frozen."""

    def __init__(self, problems: List[str], disputed: Sequence[Tuple[str, str]] = ()):
        super().__init__(problems)
        self.disputed = tuple(disputed)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Purpose(str, Enum):
    PRIMARY = "primary"
    ADJUDICATION = "adjudication"


def item_id_for(pool_sha256: str, topic_id: str, chunk_id: str) -> str:
    digest = hashlib.sha256(f"{pool_sha256}\x00{topic_id}\x00{chunk_id}".encode("utf-8")).hexdigest()
    return f"I-{digest[:24]}"


def _seal(model_cls, content: dict, hash_field: str):
    draft = model_cls.model_construct(**content, **{hash_field: "0" * 64})
    dumped = draft.model_dump(mode="json")
    return model_cls.model_validate({**dumped, hash_field: content_sha256(dumped, hash_field)})


def _verify_hash(model: BaseModel, hash_field: str) -> None:
    expected = content_sha256(model.model_dump(mode="json"), hash_field)
    if expected != getattr(model, hash_field):
        raise ValueError(f"{hash_field} mismatch: content hashes to {expected}")


# ---------------------------------------------------------------------------------------------------------------
# Packets
# ---------------------------------------------------------------------------------------------------------------
class PacketItem(_Strict):
    item_id: Identifier
    topic_id: Identifier
    information_need_en: str
    information_need_ar: str
    document_name: str
    page: Optional[int]
    chunk_text: str


class JudgePacket(_Strict):
    schema_version: Literal["imedora.xling.judge_packet/1"]
    packet_id: Identifier
    purpose: Purpose
    judge_id: Identifier
    pool_sha256: Sha256
    shuffle_seed: int
    items: Tuple[PacketItem, ...] = Field(min_length=1)
    packet_sha256: Sha256

    @model_validator(mode="after")
    def _verify(self) -> "JudgePacket":
        if len({i.item_id for i in self.items}) != len(self.items):
            raise ValueError("duplicate item in packet")
        _verify_hash(self, "packet_sha256")
        return self


def make_packet(pool: PoolManifest, loaded: LoadedDataset, corpus: CorpusInfo, *, judge_id: str, shuffle_seed: int,
                purpose: Purpose = Purpose.PRIMARY, item_keys: Optional[Sequence[Tuple[str, str]]] = None,
                packet_id: Optional[str] = None) -> JudgePacket:
    """Blind packet for one judge. `item_keys` (topic_id, chunk_id) restricts it (used for adjudication)."""
    if pool.dataset_sha256 != loaded.sha256 or pool.corpus_sha256 != corpus.sha256:
        raise JudgingError(["pool does not match the loaded dataset / verified corpus"])
    pooled = set(pool.items())
    keys = list(pool.items()) if item_keys is None else list(item_keys)
    unknown = [k for k in keys if k not in pooled]
    if unknown or not keys or len(set(keys)) != len(keys):
        raise JudgingError([f"packet items must be unique pooled items; not pooled: {unknown[:3]}"])

    topics = {t.topic_id: t for t in loaded.dataset.topics}
    by_topic: Dict[str, List[str]] = {}
    for topic_id, chunk_id in sorted(keys):
        by_topic.setdefault(topic_id, []).append(chunk_id)
    rng = SplitMix64(derive_seed(shuffle_seed, f"{pool.pool_sha256}:{judge_id}:{purpose.value}"))
    items = []
    for topic_id in rng.shuffled(sorted(by_topic)):
        need = topics[topic_id].information_need
        for chunk_id in rng.shuffled(by_topic[topic_id]):
            chunk = corpus.chunks[chunk_id]
            items.append(PacketItem(
                item_id=item_id_for(pool.pool_sha256, topic_id, chunk_id), topic_id=topic_id,
                information_need_en=need.en, information_need_ar=need.ar,
                document_name=chunk.document_name, page=chunk.page, chunk_text=chunk.text,
            ))
    content = dict(
        schema_version="imedora.xling.judge_packet/1",
        packet_id=packet_id or f"PKT-{purpose.value}-{judge_id}-{pool.pool_sha256[:12]}",
        purpose=purpose, judge_id=judge_id, pool_sha256=pool.pool_sha256, shuffle_seed=int(shuffle_seed),
        items=tuple(items),
    )
    return _seal(JudgePacket, content, "packet_sha256")


# ---------------------------------------------------------------------------------------------------------------
# Judgments
# ---------------------------------------------------------------------------------------------------------------
class Judgment(_Strict):
    item_id: Identifier
    grade: Optional[Grade] = None
    cannot_judge: bool = False
    note: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def _grade_or_cannot(self) -> "Judgment":
        if self.cannot_judge == (self.grade is not None):
            raise ValueError(f"{self.item_id}: give exactly one of grade or cannot_judge")
        return self


class JudgmentSet(_Strict):
    schema_version: Literal["imedora.xling.judgment_set/1"]
    packet_id: Identifier
    packet_sha256: Sha256
    pool_sha256: Sha256
    judge_id: Identifier
    purpose: Purpose
    submitted_at: AwareDatetime
    judgments: Tuple[Judgment, ...] = Field(min_length=1)
    judgment_set_sha256: Sha256

    @model_validator(mode="after")
    def _verify(self) -> "JudgmentSet":
        _verify_hash(self, "judgment_set_sha256")
        return self

    def grades(self) -> Dict[str, Optional[int]]:
        return {j.item_id: j.grade for j in self.judgments}


def seal_judgment_set(packet: JudgePacket, judgments: Sequence[Judgment], submitted_at: datetime) -> JudgmentSet:
    content = dict(
        schema_version="imedora.xling.judgment_set/1", packet_id=packet.packet_id,
        packet_sha256=packet.packet_sha256, pool_sha256=packet.pool_sha256, judge_id=packet.judge_id,
        purpose=packet.purpose, submitted_at=submitted_at, judgments=tuple(sorted(judgments, key=lambda j: j.item_id)),
    )
    return _seal(JudgmentSet, content, "judgment_set_sha256")


def judgment_set_problems(js: JudgmentSet, packet: JudgePacket) -> List[str]:
    p = []
    if (js.packet_id, js.packet_sha256, js.pool_sha256, js.judge_id, js.purpose) != \
            (packet.packet_id, packet.packet_sha256, packet.pool_sha256, packet.judge_id, packet.purpose):
        p.append(f"{js.packet_id}/{js.judge_id}: judgment set is not linked to this packet (id/hash/judge/purpose)")
    ids = [j.item_id for j in js.judgments]
    expected = {i.item_id for i in packet.items}
    if len(ids) != len(set(ids)):
        p.append(f"{js.judge_id}: an item was judged more than once")
    if set(ids) != expected:
        p.append(f"{js.judge_id}: judged items differ from the packet "
                 f"(missing {len(expected - set(ids))}, unknown {len(set(ids) - expected)})")
    return p


# ---------------------------------------------------------------------------------------------------------------
# Agreement
# ---------------------------------------------------------------------------------------------------------------
def weighted_kappa(pairs: Sequence[Tuple[int, int]], weights: Literal["quadratic", "linear"] = "quadratic") -> Optional[float]:
    """Cohen's weighted kappa over the ordinal grades 0-3. None when undefined (no pairs / no expected disagreement)."""
    k = len(GRADES)
    if not pairs:
        return None
    for a, b in pairs:
        if a not in GRADES or b not in GRADES:
            raise ValueError("grades must be 0-3")

    def w(i: int, j: int) -> float:
        d = abs(i - j) / (k - 1)
        return d * d if weights == "quadratic" else d

    if weights not in ("quadratic", "linear"):
        raise ValueError("weights must be 'quadratic' or 'linear'")
    n = len(pairs)
    row = [sum(1 for a, _ in pairs if a == g) for g in GRADES]
    col = [sum(1 for _, b in pairs if b == g) for g in GRADES]
    observed = sum(w(a, b) for a, b in pairs) / n
    expected = sum(w(i, j) * row[i] * col[j] for i in GRADES for j in GRADES) / (n * n)
    if expected == 0:
        return None
    return 1.0 - observed / expected


# ---------------------------------------------------------------------------------------------------------------
# Final labels
# ---------------------------------------------------------------------------------------------------------------
class LabelRule(str, Enum):
    AGREEMENT = "agreement"
    LOWER_OF_ADJACENT = "lower_of_adjacent"
    ADJUDICATED = "adjudicated"


class FinalLabel(_Strict):
    item_id: Identifier
    topic_id: Identifier
    chunk_id: str
    final_grade: Grade
    primary_judge_ids: Tuple[Identifier, Identifier]
    primary_grades: Tuple[Optional[Grade], Optional[Grade]]
    adjudicator_id: Optional[Identifier] = None
    rule: LabelRule

    @model_validator(mode="after")
    def _rule(self) -> "FinalLabel":
        g1, g2 = self.primary_grades
        disputed = needs_adjudication(g1, g2)
        if disputed != (self.rule is LabelRule.ADJUDICATED) or disputed != (self.adjudicator_id is not None):
            raise ValueError(f"{self.item_id}: rule/adjudicator inconsistent with the primary grades")
        if not disputed and self.final_grade != min(g1, g2):
            raise ValueError(f"{self.item_id}: final grade must be the agreed or lower adjacent grade")
        return self


class PilotAgreementStatus(str, Enum):
    MEETS_THRESHOLD = "meets_threshold"
    BELOW_THRESHOLD = "below_threshold"
    UNDEFINED = "undefined"   # kappa cannot be computed (no pairs, or no expected disagreement)


def pilot_agreement_status(kappa_quadratic: Optional[float]) -> PilotAgreementStatus:
    """Decided by the PRIMARY measure (quadratic weighted kappa) only."""
    if kappa_quadratic is None:
        return PilotAgreementStatus.UNDEFINED
    if kappa_quadratic >= PILOT_KAPPA_THRESHOLD:
        return PilotAgreementStatus.MEETS_THRESHOLD
    return PilotAgreementStatus.BELOW_THRESHOLD


class AgreementStats(_Strict):
    n_items: int
    n_pairs_for_kappa: int
    n_cannot_judge: int
    n_adjudicated: int
    primary_measure: Literal["quadratic_weighted_kappa"] = "quadratic_weighted_kappa"
    kappa_quadratic: Optional[float]                 # primary
    kappa_linear: Optional[float]                    # secondary diagnostic only
    pilot_threshold: float
    pilot_status: PilotAgreementStatus

    @model_validator(mode="after")
    def _policy(self) -> "AgreementStats":
        if self.pilot_threshold != PILOT_KAPPA_THRESHOLD:
            raise ValueError(f"pilot agreement threshold is fixed at {PILOT_KAPPA_THRESHOLD}")
        if self.pilot_status is not pilot_agreement_status(self.kappa_quadratic):
            raise ValueError("pilot_status must follow the quadratic weighted kappa")
        return self


class FinalLabelSet(_Strict):
    schema_version: Literal["imedora.xling.label_set/2"]
    label_set_id: Identifier
    created_at: AwareDatetime
    pool_sha256: Sha256
    dataset_sha256: Sha256
    corpus_sha256: Literal["e03f461a9d40b7fef750755f4fec9b9adb2e03d18b570278a47d39d688db6ad9"]
    judgment_set_sha256s: Tuple[Sha256, ...] = Field(min_length=2)
    agreement: AgreementStats
    labels: Tuple[FinalLabel, ...] = Field(min_length=1)
    label_set_sha256: Sha256

    @model_validator(mode="after")
    def _verify(self) -> "FinalLabelSet":
        keys = [(l.topic_id, l.chunk_id) for l in self.labels]
        if keys != sorted(set(keys)):
            raise ValueError("labels must be unique and sorted by (topic_id, chunk_id)")
        for label in self.labels:
            if label.item_id != item_id_for(self.pool_sha256, label.topic_id, label.chunk_id):
                raise ValueError(f"{label.item_id}: item_id does not belong to this pool")
        _verify_hash(self, "label_set_sha256")
        return self

    def labels_by_topic(self) -> Dict[str, Dict[str, int]]:
        out: Dict[str, Dict[str, int]] = {}
        for label in self.labels:
            out.setdefault(label.topic_id, {})[label.chunk_id] = label.final_grade
        return out


def needs_adjudication(g1: Optional[int], g2: Optional[int]) -> bool:
    return g1 is None or g2 is None or abs(g1 - g2) >= ADJUDICATION_GAP


def _check_primary(pool: PoolManifest, packets: Mapping[str, JudgePacket],
                   primary: Sequence[JudgmentSet]) -> Tuple[List[str], Dict[str, Tuple[str, str]]]:
    problems: List[str] = []
    if len(primary) != 2:
        problems.append(f"exactly two primary judgment sets are required, got {len(primary)}")
    if len({js.judge_id for js in primary}) != len(primary):
        problems.append("the two primary judges must be different people")
    expected_ids = {item_id_for(pool.pool_sha256, t, c): (t, c) for t, c in pool.items()}
    for js in primary:
        packet = packets.get(js.packet_id)
        if packet is None:
            problems.append(f"{js.packet_id}: packet not provided")
            continue
        if js.purpose is not Purpose.PRIMARY:
            problems.append(f"{js.packet_id}: not a primary judgment set")
        if packet.pool_sha256 != pool.pool_sha256:
            problems.append(f"{js.packet_id}: packet belongs to a different pool")
        problems.extend(judgment_set_problems(js, packet))
        if {i.item_id for i in packet.items} != set(expected_ids):
            problems.append(f"{js.packet_id}: a primary packet must cover every pooled item")
    return problems, expected_ids


def disputed_items(pool: PoolManifest, packets: Mapping[str, JudgePacket],
                   primary: Sequence[JudgmentSet]) -> List[Tuple[str, str]]:
    """(topic_id, chunk_id) of every item that needs a third judge. Use it to build the adjudication packet."""
    problems, ids = _check_primary(pool, packets, primary)
    if problems:
        raise JudgingError(problems)
    g1, g2 = primary[0].grades(), primary[1].grades()
    return sorted(ids[i] for i in ids if needs_adjudication(g1[i], g2[i]))


def finalize_labels(label_set_id: str, created_at: datetime, pool: PoolManifest, loaded: LoadedDataset,
                    packets: Mapping[str, JudgePacket], primary: Sequence[JudgmentSet],
                    adjudication: Optional[JudgmentSet] = None) -> FinalLabelSet:
    problems, ids = _check_primary(pool, packets, primary)
    if pool.dataset_sha256 != loaded.sha256:
        problems.append("pool was built from a different dataset version")
    if problems:
        raise JudgingError(problems)
    first, second = sorted(primary, key=lambda js: js.judge_id)
    g1, g2 = first.grades(), second.grades()
    disputed = {i for i in ids if needs_adjudication(g1[i], g2[i])}

    adjudicated: Dict[str, int] = {}
    if disputed:
        if adjudication is None:
            raise IncompleteJudgingError([f"{len(disputed)} item(s) need a third-judge adjudication"],
                                         sorted(ids[i] for i in disputed))
        packet = packets.get(adjudication.packet_id)
        p: List[str] = []
        if packet is None:
            p.append(f"{adjudication.packet_id}: adjudication packet not provided")
        else:
            p.extend(judgment_set_problems(adjudication, packet))
            if {i.item_id for i in packet.items} != disputed:
                p.append("the adjudication packet must contain exactly the disputed items")
        if adjudication.purpose is not Purpose.ADJUDICATION:
            p.append("adjudication set is not marked as adjudication")
        if adjudication.judge_id in (first.judge_id, second.judge_id):
            p.append("the adjudicator must not be one of the primary judges")
        unresolved = [j.item_id for j in adjudication.judgments if j.grade is None]
        if unresolved:
            p.append(f"{len(unresolved)} disputed item(s) still have no grade after adjudication")
        if p:
            raise IncompleteJudgingError(p, sorted(ids[i] for i in disputed))
        adjudicated = {i: g for i, g in adjudication.grades().items() if g is not None}
    elif adjudication is not None:
        raise JudgingError(["an adjudication set was given but no item is disputed"])

    labels = []
    for item_id, (topic_id, chunk_id) in ids.items():
        a, b = g1[item_id], g2[item_id]
        if item_id in disputed:
            final, rule, adjudicator = adjudicated[item_id], LabelRule.ADJUDICATED, adjudication.judge_id
        else:
            final, adjudicator = min(a, b), None
            rule = LabelRule.AGREEMENT if a == b else LabelRule.LOWER_OF_ADJACENT
        labels.append(FinalLabel(item_id=item_id, topic_id=topic_id, chunk_id=chunk_id, final_grade=final,
                                 primary_judge_ids=(first.judge_id, second.judge_id), primary_grades=(a, b),
                                 adjudicator_id=adjudicator, rule=rule))

    pairs = [(g1[i], g2[i]) for i in ids if g1[i] is not None and g2[i] is not None]
    kappa_q = weighted_kappa(pairs, "quadratic")
    agreement = AgreementStats(
        n_items=len(ids), n_pairs_for_kappa=len(pairs), n_cannot_judge=len(ids) - len(pairs),
        n_adjudicated=len(disputed), kappa_quadratic=kappa_q, kappa_linear=weighted_kappa(pairs, "linear"),
        pilot_threshold=PILOT_KAPPA_THRESHOLD, pilot_status=pilot_agreement_status(kappa_q),
    )
    used = [first.judgment_set_sha256, second.judgment_set_sha256] + \
           ([adjudication.judgment_set_sha256] if adjudication is not None else [])
    content = dict(
        schema_version="imedora.xling.label_set/2", label_set_id=label_set_id, created_at=created_at,
        pool_sha256=pool.pool_sha256, dataset_sha256=loaded.sha256, corpus_sha256=CORPUS_SHA256,
        judgment_set_sha256s=tuple(used), agreement=agreement,
        labels=tuple(sorted(labels, key=lambda l: (l.topic_id, l.chunk_id))),
    )
    return _seal(FinalLabelSet, content, "label_set_sha256")
