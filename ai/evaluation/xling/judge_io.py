"""Judge packet export / import (Stage 6.2). Blind, pseudonymous, write-once, hash-bound.

Judging workspace (outside ai/; everything write-once through artifacts.py):
    <root>/rounds/<export_id>/packets/<packet_id>.json          blind packet (judging.JudgePacket, self-hashed)
    <root>/rounds/<export_id>/templates/<packet_id>.json        blank submission for the judge to fill in
    <root>/rounds/<export_id>/export_manifest.json              written LAST; self-hashed; lists every packet hash
    <root>/ledger/accepted/<packet_id>.json                     the ONE accepted, sealed judgment set per packet
    <root>/labels/<label_set_id>.json                           frozen final labels

Anonymity: judges are known to the harness only by pseudonymous aliases (`J-` + 1-8 letters/digits). Packets carry
the alias of their own judge only; the alias -> person roster stays with the coordinator, outside the harness.

Import: a filled-in submission (JudgmentSubmission) is checked against the exported packet - export manifest hash,
packet hash, judge alias, purpose, pool, every item judged exactly once, submitted after the export - then sealed
(judging.JudgmentSet) and stored write-once. A second submission for a packet is ALWAYS rejected (an accepted
judgment set is never overwritten or replaced).

Rounds: a primary round exports one packet per primary judge (exactly two distinct aliases). An adjudication round
can only be exported once both primary sets are accepted; it contains exactly the disputed items, for a third alias.
Finalisation applies judging.finalize_labels unchanged (independence, adjudication, lower-of-adjacent, kappa).
"""
import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Dict, List, Literal, Optional, Sequence, Tuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from ai.evaluation.xling.artifacts import create_new_dir, ensure_directory, write_frozen, write_frozen_json
from ai.evaluation.xling.constants import ID_PATTERN, SHA256_PATTERN
from ai.evaluation.xling.corpus import CorpusInfo
from ai.evaluation.xling.dataset import LoadedDataset
from ai.evaluation.xling.determinism import content_sha256
from ai.evaluation.xling.judging import (
    FinalLabelSet, Grade, IncompleteJudgingError, JudgePacket, Judgment, JudgmentSet, Purpose,
    disputed_items, finalize_labels, judgment_set_problems, make_packet, seal_judgment_set,
)
from ai.evaluation.xling.pooling import PoolManifest

Identifier = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
Sha256 = Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]
ALIAS_PATTERN = r"^J-[A-Z0-9]{1,8}$"
ALIAS_RE = re.compile(ALIAS_PATTERN)
JudgeAlias = Annotated[str, StringConstraints(pattern=ALIAS_PATTERN)]

MANIFEST_FILE = "export_manifest.json"


class JudgeIOError(ValueError):
    def __init__(self, problems: List[str]):
        self.problems = problems
        super().__init__(f"{len(problems)} judging I/O problem(s):\n  - " + "\n  - ".join(problems[:20]))


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ExportedPacket(_Strict):
    packet_id: Identifier
    judge_alias: JudgeAlias
    purpose: Purpose
    packet_sha256: Sha256
    item_count: int = Field(ge=1)


class JudgeExportManifest(_Strict):
    schema_version: Literal["imedora.xling.judge_export/1"]
    export_id: Identifier
    round: Purpose
    created_at: AwareDatetime
    pool_sha256: Sha256
    dataset_sha256: Sha256
    corpus_sha256: Literal["e03f461a9d40b7fef750755f4fec9b9adb2e03d18b570278a47d39d688db6ad9"]
    shuffle_seed: int
    packets: Tuple[ExportedPacket, ...] = Field(min_length=1)
    based_on_judgment_sets: Tuple[Sha256, ...] = ()      # adjudication: the accepted primary sets it resolves
    export_sha256: Sha256

    @model_validator(mode="after")
    def _verify(self) -> "JudgeExportManifest":
        aliases = [p.judge_alias for p in self.packets]
        if len(aliases) != len(set(aliases)):
            raise ValueError("one packet per judge alias")
        if any(p.purpose is not self.round for p in self.packets):
            raise ValueError("every packet must belong to the round's purpose")
        if self.round is Purpose.PRIMARY and (len(self.packets) != 2 or self.based_on_judgment_sets):
            raise ValueError("a primary round has exactly two independent judges")
        if self.round is Purpose.ADJUDICATION and (len(self.packets) != 1 or len(self.based_on_judgment_sets) != 2):
            raise ValueError("an adjudication round has one adjudicator and resolves two accepted primary sets")
        digest = content_sha256(self.model_dump(mode="json"), "export_sha256")
        if digest != self.export_sha256:
            raise ValueError(f"export_sha256 mismatch: content hashes to {digest}")
        return self


class SubmittedJudgment(_Strict):
    item_id: Identifier
    grade: Optional[Grade] = None
    cannot_judge: bool = False
    note: str = Field(default="", max_length=1000)


class JudgmentSubmission(_Strict):
    """What a judge returns: the filled-in template. Sealed (hashed) by the harness on import."""
    schema_version: Literal["imedora.xling.judgment_submission/1"]
    export_id: Identifier
    packet_id: Identifier
    packet_sha256: Sha256
    judge_alias: JudgeAlias
    submitted_at: AwareDatetime
    judgments: Tuple[SubmittedJudgment, ...] = Field(min_length=1)


@dataclass(frozen=True)
class AcceptedImport:
    packet_id: str
    judge_alias: str
    path: Path
    judgment_set: JudgmentSet


# ---------------------------------------------------------------------------------------------------------------
# Paths and reading
# ---------------------------------------------------------------------------------------------------------------
def _round_dir(root: Path, export_id: str) -> Path:
    return Path(root) / "rounds" / export_id


def _accepted_path(root: Path, packet_id: str) -> Path:
    return Path(root) / "ledger" / "accepted" / f"{packet_id}.json"


def read_export(root: Path, export_id: str) -> Tuple[JudgeExportManifest, Dict[str, JudgePacket]]:
    """A complete, untampered export round: manifest present and valid, every packet present and matching."""
    directory = _round_dir(root, export_id)
    path = directory / MANIFEST_FILE
    if not path.is_file():
        raise JudgeIOError([f"export {export_id} is missing or incomplete (no {MANIFEST_FILE})"])
    try:
        manifest = JudgeExportManifest.model_validate_json(path.read_bytes())
    except ValidationError as exc:
        raise JudgeIOError([f"export manifest {export_id} is invalid or tampered: {exc.errors()[0]['msg']}"]) from None
    packets: Dict[str, JudgePacket] = {}
    problems: List[str] = []
    for entry in manifest.packets:
        packet_path = directory / "packets" / f"{entry.packet_id}.json"
        try:
            packet = JudgePacket.model_validate_json(packet_path.read_bytes())
        except FileNotFoundError:
            problems.append(f"packet {entry.packet_id} is missing")
            continue
        except ValidationError:
            problems.append(f"packet {entry.packet_id} is invalid or tampered")
            continue
        if (packet.packet_sha256, packet.judge_id, packet.purpose, packet.pool_sha256) != \
                (entry.packet_sha256, entry.judge_alias, entry.purpose, manifest.pool_sha256):
            problems.append(f"packet {entry.packet_id} does not match the export manifest")
            continue
        packets[entry.packet_id] = packet
    if problems:
        raise JudgeIOError(problems)
    return manifest, packets


def _check_aliases(aliases: Sequence[str]) -> None:
    bad = [a for a in aliases if not ALIAS_RE.fullmatch(a)]
    if bad:
        raise JudgeIOError([f"judge alias {a!r} is not a pseudonym of the form J-<1-8 letters/digits>" for a in bad])


def _check_pool(pool: PoolManifest, loaded: LoadedDataset, corpus: CorpusInfo) -> None:
    if pool.dataset_sha256 != loaded.sha256 or pool.corpus_sha256 != corpus.sha256:
        raise JudgeIOError(["pool does not belong to the loaded dataset / verified corpus"])


# ---------------------------------------------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------------------------------------------
def _template(manifest_export_id: str, packet: JudgePacket) -> dict:
    return {"schema_version": "imedora.xling.judgment_submission/1", "export_id": manifest_export_id,
            "packet_id": packet.packet_id, "packet_sha256": packet.packet_sha256, "judge_alias": packet.judge_id,
            "submitted_at": None, "instructions": "Grade every item 0-3 (0 not relevant, 1 related/partial, "
            "2 relevant, 3 fully answers) or set cannot_judge true. Fill submitted_at (ISO 8601 with time zone). "
            "Remove this instructions field before returning.",
            "judgments": [{"item_id": i.item_id, "grade": None, "cannot_judge": False, "note": ""}
                          for i in packet.items]}


def _write_round(root: Path, export_id: str, round_: Purpose, created_at: datetime, pool: PoolManifest,
                 loaded: LoadedDataset, corpus: CorpusInfo, packets: Sequence[JudgePacket], shuffle_seed: int,
                 based_on: Tuple[str, ...] = ()) -> JudgeExportManifest:
    ensure_directory(Path(root))
    ensure_directory(Path(root) / "rounds")
    directory = create_new_dir(_round_dir(root, export_id))        # an export id is never reused
    create_new_dir(directory / "packets")
    create_new_dir(directory / "templates")
    for packet in packets:
        write_frozen(directory / "packets" / f"{packet.packet_id}.json", packet)
        write_frozen_json(directory / "templates" / f"{packet.packet_id}.json", _template(export_id, packet))
    content = dict(
        schema_version="imedora.xling.judge_export/1", export_id=export_id, round=round_, created_at=created_at,
        pool_sha256=pool.pool_sha256, dataset_sha256=loaded.sha256, corpus_sha256=corpus.sha256,
        shuffle_seed=shuffle_seed, based_on_judgment_sets=based_on,
        packets=tuple(ExportedPacket(packet_id=p.packet_id, judge_alias=p.judge_id, purpose=p.purpose,
                                     packet_sha256=p.packet_sha256, item_count=len(p.items)) for p in packets),
    )
    draft = JudgeExportManifest.model_construct(**content, export_sha256="0" * 64)
    dumped = draft.model_dump(mode="json")
    manifest = JudgeExportManifest.model_validate({**dumped, "export_sha256": content_sha256(dumped, "export_sha256")})
    write_frozen(directory / MANIFEST_FILE, manifest)               # last: marks the round complete
    return manifest


def export_primary_round(root: Path, export_id: str, pool: PoolManifest, loaded: LoadedDataset, corpus: CorpusInfo,
                         *, judge_aliases: Tuple[str, str], shuffle_seed: int,
                         created_at: datetime) -> JudgeExportManifest:
    _check_pool(pool, loaded, corpus)
    if len(judge_aliases) != 2 or len(set(judge_aliases)) != 2:
        raise JudgeIOError(["a primary round needs exactly two distinct judge aliases"])
    _check_aliases(judge_aliases)
    packets = [make_packet(pool, loaded, corpus, judge_id=alias, shuffle_seed=shuffle_seed,
                           packet_id=f"{export_id}-{alias}") for alias in judge_aliases]
    return _write_round(root, export_id, Purpose.PRIMARY, created_at, pool, loaded, corpus, packets, shuffle_seed)


def export_adjudication_round(root: Path, export_id: str, primary_export_id: str, pool: PoolManifest,
                              loaded: LoadedDataset, corpus: CorpusInfo, *, adjudicator_alias: str, shuffle_seed: int,
                              created_at: datetime) -> Optional[JudgeExportManifest]:
    """Export the disputed items of an accepted primary round; None when nothing is disputed."""
    _check_pool(pool, loaded, corpus)
    manifest, packets = read_export(root, primary_export_id)
    if manifest.round is not Purpose.PRIMARY or manifest.pool_sha256 != pool.pool_sha256:
        raise JudgeIOError([f"{primary_export_id} is not a primary round of this pool"])
    primary = [read_accepted(root, pid) for pid in sorted(packets)]
    missing = [pid for pid, js in zip(sorted(packets), primary) if js is None]
    if missing:
        raise JudgeIOError([f"primary judgment set not yet accepted for {pid}" for pid in missing])
    _check_aliases([adjudicator_alias])
    if adjudicator_alias in {p.judge_alias for p in manifest.packets}:
        raise JudgeIOError(["the adjudicator must not be one of the primary judges"])
    disputed = disputed_items(pool, packets, primary)
    if not disputed:
        return None
    packet = make_packet(pool, loaded, corpus, judge_id=adjudicator_alias, shuffle_seed=shuffle_seed,
                         purpose=Purpose.ADJUDICATION, item_keys=disputed, packet_id=f"{export_id}-{adjudicator_alias}")
    return _write_round(root, export_id, Purpose.ADJUDICATION, created_at, pool, loaded, corpus, [packet],
                        shuffle_seed, based_on=tuple(sorted(js.judgment_set_sha256 for js in primary)))


# ---------------------------------------------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------------------------------------------
def read_accepted(root: Path, packet_id: str) -> Optional[JudgmentSet]:
    path = _accepted_path(root, packet_id)
    if not path.is_file():
        return None
    return JudgmentSet.model_validate_json(path.read_bytes())   # re-validates the seal


def import_submission(root: Path, submission_path: Path) -> AcceptedImport:
    try:
        raw = json.loads(Path(submission_path).read_text(encoding="utf-8"))
        submission = JudgmentSubmission.model_validate(raw)
    except (ValueError, ValidationError) as exc:
        raise JudgeIOError([f"submission is not a valid judgment submission: {str(exc)[:300]}"]) from None
    manifest, packets = read_export(root, submission.export_id)
    packet = packets.get(submission.packet_id)
    problems: List[str] = []
    if packet is None:
        raise JudgeIOError([f"packet {submission.packet_id} is not part of export {submission.export_id}"])
    if submission.packet_sha256 != packet.packet_sha256:
        problems.append("submission is bound to a different version of the packet")
    if submission.judge_alias != packet.judge_id:
        problems.append("submission comes from a different judge alias than the packet's")
    if submission.submitted_at < manifest.created_at:
        problems.append("submission predates the export")
    if problems:
        raise JudgeIOError(problems)
    existing = _accepted_path(root, packet.packet_id)
    if existing.exists():
        raise JudgeIOError([f"a judgment set was already accepted for {packet.packet_id}; accepted judgments are "
                            "never overwritten or replaced"])
    try:
        judgments = [Judgment(**j.model_dump()) for j in submission.judgments]
    except ValidationError as exc:
        raise JudgeIOError([f"invalid judgment: {exc.errors()[0]['msg']}"]) from None
    sealed = seal_judgment_set(packet, judgments, submission.submitted_at)
    problems = judgment_set_problems(sealed, packet)
    if problems:
        raise JudgeIOError(problems)
    ensure_directory(Path(root) / "ledger")
    ensure_directory(Path(root) / "ledger" / "accepted")
    path = write_frozen(existing, sealed)
    return AcceptedImport(packet_id=packet.packet_id, judge_alias=packet.judge_id, path=path, judgment_set=sealed)


# ---------------------------------------------------------------------------------------------------------------
# Finalisation
# ---------------------------------------------------------------------------------------------------------------
def finalize_from_ledger(root: Path, label_set_id: str, created_at: datetime, pool: PoolManifest,
                         loaded: LoadedDataset, primary_export_id: str,
                         adjudication_export_id: Optional[str] = None) -> FinalLabelSet:
    p_manifest, packets = read_export(root, primary_export_id)
    if p_manifest.pool_sha256 != pool.pool_sha256:
        raise JudgeIOError(["primary round belongs to a different pool"])
    primary = [read_accepted(root, pid) for pid in sorted(packets)]
    missing = [pid for pid, js in zip(sorted(packets), primary) if js is None]
    if missing:
        raise IncompleteJudgingError([f"no accepted judgment set for {pid}" for pid in missing])
    adjudication = None
    if adjudication_export_id is not None:
        a_manifest, a_packets = read_export(root, adjudication_export_id)
        if a_manifest.based_on_judgment_sets != tuple(sorted(js.judgment_set_sha256 for js in primary)):
            raise JudgeIOError(["adjudication round was exported from different primary judgment sets"])
        (a_id,) = a_packets
        adjudication = read_accepted(root, a_id)
        if adjudication is None:
            raise IncompleteJudgingError([f"no accepted adjudication for {a_id}"])
        packets = {**packets, **a_packets}
    labels = finalize_labels(label_set_id, created_at, pool, loaded, packets, primary, adjudication)
    ensure_directory(Path(root) / "labels")
    write_frozen(Path(root) / "labels" / f"{label_set_id}.json", labels)
    return labels

