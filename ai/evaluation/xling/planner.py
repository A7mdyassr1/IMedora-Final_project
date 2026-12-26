"""Planner evaluation core (Stage 4): prompt identity, planner protocol, fixture planner, exact planner records,
automated validation and the frozen, hash-verified PlannerSnapshot shared by Layer B and Layer C.

Nothing here imports or calls production code. The production planner's tool-call shape is mirrored
(`tool` + `arguments`) and the production search tool's argument names are listed so planner output can be checked.

Every search_documents call of a planner response is analysed in its ORIGINAL ORDER with the production rules
(search_contract.py): validation, duplicate removal and the per-message tool-call budget. Each call gets a
disposition - valid (executed), invalid (production returns INVALID_INPUT), duplicate (identical call, run once),
over_budget (dropped by production) - and, when valid, its effective retrieval configuration (stripped query,
top_k, min_score, filters). Nothing is dropped from the record.

Statuses of an expected (topic, repeat) - every expected key is present exactly once:
  completed          at least one valid search call
  no_tool_call       no search call was executed (none issued, or all dropped over budget)
  invalid_tool_call  search calls were issued but every one is invalid
  missing_output     no planner output exists for the key (never invented, never substituted)

Automated validation (structured, reproducible; NOT human judgment): output language of the emitted query, whether
it is English, required entities / concepts preserved or missing, and possibly invented numbers / acronyms (tokens
absent from the user's message and the topic's required entities and concepts). Human adequacy/fluency ratings are
a separate artifact (layer_b.PlannerHumanRating).

Final-gate blockers are computed from the snapshot itself (synthetic data or planner, experimental prompt, dirty
harness, missing outputs, invalid search calls, and for Layer C several executed search calls in one response,
because production defines no ranking-level aggregation of several calls).
"""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from enum import Enum
from typing import Annotated, Any, Dict, List, Literal, Mapping, Optional, Protocol, Sequence, Tuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from ai.evaluation.xling.constants import AI_PACKAGE_DIR, CORPUS_SHA256, ID_PATTERN, POOL_DEPTH, SHA256_PATTERN
from ai.evaluation.xling.corpus import CorpusInfo
from ai.evaluation.xling.dataset import LoadedDataset
from ai.evaluation.xling.determinism import content_sha256
from ai.evaluation.xling.prompt_variants import P0, PromptVariantId
from ai.evaluation.xling.results import HarnessInfo, InputVariant, PlannerOutput
from ai.evaluation.xling.rules import has_arabic, has_latin
from ai.evaluation.xling.schemas import Topic
from ai.evaluation.xling.search_contract import (
    FILTER_PARAMETERS, PRODUCTION_MAX_TOOL_CALLS, SEARCH_PARAMETERS, SEARCH_TOOL, call_key, effective_search,
    validate_search_arguments,
)

Identifier = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
Sha256 = Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]

SEARCH_ARGUMENTS = SEARCH_PARAMETERS
FILTER_ARGUMENTS = FILTER_PARAMETERS
AUTHORED = (InputVariant.EN, InputVariant.AR, InputVariant.MIX)
SYNTHETIC_PROVIDER_PREFIX = "SYNTHETIC-"


class PlannerError(ValueError):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------------------------------------------
# Prompt and planner identity
# ---------------------------------------------------------------------------------------------------------------
class PromptIdentity(_Strict):
    """P0: the unchanged production prompt files, by path and SHA-256 (read-only). P1: an experimental prompt held
    outside production, identified by id + SHA-256 of its text. P1 content itself is a pending human decision."""
    variant: PromptVariantId
    production: bool
    files: Dict[str, Sha256] = Field(default_factory=dict)
    experimental_prompt_id: Optional[Identifier] = None
    experimental_prompt_sha256: Optional[Sha256] = None

    @model_validator(mode="after")
    def _policy(self) -> "PromptIdentity":
        if self.variant is PromptVariantId.P0:
            if not self.production or set(self.files) != set(P0.prompt_files) or self.experimental_prompt_id:
                raise ValueError("P0 must be the production prompt files, by path and hash, and nothing else")
        else:
            if self.production or self.files or not (self.experimental_prompt_id and self.experimental_prompt_sha256):
                raise ValueError("P1 is experimental: no production files, an experimental id and hash are required")
        return self

    def manifest_hashes(self) -> Dict[str, str]:
        if self.variant is PromptVariantId.P0:
            return dict(self.files)
        return {f"experimental:{self.experimental_prompt_id}": self.experimental_prompt_sha256}


def p0_prompt_identity() -> PromptIdentity:
    """Hash the production prompt files READ-ONLY. They are never modified by the harness."""
    repo = AI_PACKAGE_DIR.parent
    return PromptIdentity(variant=PromptVariantId.P0, production=True,
                          files={rel: hashlib.sha256((repo / rel).read_bytes()).hexdigest() for rel in P0.prompt_files})


def p1_prompt_identity(prompt_id: str, prompt_text: str) -> PromptIdentity:
    return PromptIdentity(variant=PromptVariantId.P1, production=False, experimental_prompt_id=prompt_id,
                          experimental_prompt_sha256=sha256_text(prompt_text))


class PlannerIdentity(_Strict):
    provider: str
    model: str
    model_version: Optional[str] = None
    temperature: float = Field(ge=0)

    @property
    def synthetic(self) -> bool:
        return self.provider.startswith(SYNTHETIC_PROVIDER_PREFIX)


# ---------------------------------------------------------------------------------------------------------------
# Planner protocol and fixture planner
# ---------------------------------------------------------------------------------------------------------------
JSONValue = Any


class ToolCall(_Strict):
    tool: str
    arguments: Dict[str, JSONValue] = Field(default_factory=dict)

    @field_validator("arguments")
    @classmethod
    def _json_safe(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        json.dumps(value, allow_nan=False)  # raises on non-JSON values
        return value


class PlannerInput(_Strict):
    topic_id: Identifier
    query_id: Identifier
    source_variant: Literal["EN", "AR", "MIX"]
    planner_repeat_id: int = Field(ge=1)
    prompt_variant: PromptVariantId
    user_message: str
    user_message_sha256: Sha256

    @model_validator(mode="after")
    def _consistent(self) -> "PlannerInput":
        if self.query_id != f"{self.topic_id}-{self.source_variant}":
            raise ValueError("query_id must be <topic>-<variant>")
        if sha256_text(self.user_message) != self.user_message_sha256:
            raise ValueError("user_message_sha256 does not match the exact user message")
        return self


class PlannerResponse(_Strict):
    response_text: Optional[str] = None
    tool_calls: Tuple[ToolCall, ...] = ()
    latency_ms: float = Field(ge=0)
    input_tokens: Optional[int] = Field(default=None, ge=0)
    output_tokens: Optional[int] = Field(default=None, ge=0)


class Planner(Protocol):
    identity: PlannerIdentity

    def plan(self, planner_input: PlannerInput, prompt: PromptIdentity) -> Optional[PlannerResponse]:
        """The planner's response, or None when no output exists (recorded as missing_output)."""


class FixtureEntry(_Strict):
    topic_id: Identifier
    source_variant: Literal["EN", "AR", "MIX"]
    planner_repeat_id: int = Field(ge=1)
    prompt_variant: PromptVariantId
    response: PlannerResponse


class PlannerFixture(_Strict):
    schema_version: Literal["imedora.xling.planner_fixture/1"]
    fixture_id: Identifier
    synthetic: Literal[True]
    notice: str
    planner: PlannerIdentity
    entries: Tuple[FixtureEntry, ...]

    @model_validator(mode="after")
    def _unique(self) -> "PlannerFixture":
        if not self.planner.synthetic:
            raise ValueError("a planner fixture must use a SYNTHETIC- provider")
        keys = [(e.topic_id, e.source_variant, e.planner_repeat_id, e.prompt_variant) for e in self.entries]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate fixture entry")
        return self


class FixturePlanner:
    """Replays frozen fixture responses. A key without an entry yields None (missing_output) - never a guess."""

    def __init__(self, fixture: PlannerFixture):
        self.identity = fixture.planner
        self._entries = {(e.topic_id, e.source_variant, e.planner_repeat_id, e.prompt_variant): e.response
                         for e in fixture.entries}

    def plan(self, planner_input: PlannerInput, prompt: PromptIdentity) -> Optional[PlannerResponse]:
        return self._entries.get((planner_input.topic_id, planner_input.source_variant,
                                  planner_input.planner_repeat_id, prompt.variant))


def load_planner_fixture(path) -> PlannerFixture:
    return PlannerFixture.model_validate_json(Path(path).read_bytes())


# ---------------------------------------------------------------------------------------------------------------
# Automated validation
# ---------------------------------------------------------------------------------------------------------------
_TOKEN = re.compile(r"[\w-]+", re.UNICODE)


def detect_language(text: str) -> Literal["en", "ar", "mixed", "unknown"]:
    ar, la = has_arabic(text), has_latin(text)
    return "mixed" if ar and la else "ar" if ar else "en" if la else "unknown"


def _is_number(token: str) -> bool:
    return any(ch.isdigit() for ch in token)


def _is_acronym(token: str) -> bool:
    letters = [c for c in token if c.isalpha()]
    return len(letters) >= 2 and all("A" <= c <= "Z" for c in letters)


class AutomatedValidation(_Strict):
    checks_version: Literal["planner-auto/1"] = "planner-auto/1"
    output_language: Literal["en", "ar", "mixed", "unknown"]
    query_is_english: bool
    entities_preserved: Tuple[str, ...] = ()
    entities_missing: Tuple[str, ...] = ()
    concepts_preserved: Tuple[str, ...] = ()
    concepts_missing: Tuple[str, ...] = ()
    invented_numbers: Tuple[str, ...] = ()
    invented_terms: Tuple[str, ...] = ()


def validate_emitted_query(topic: Topic, user_message: str, emitted: str) -> AutomatedValidation:
    lowered = emitted.casefold()
    vocab = {t.casefold() for t in _TOKEN.findall(user_message)}
    for entity in topic.required_entities:
        vocab.update(t.casefold() for t in _TOKEN.findall(entity.canonical))
    for concept in topic.required_concepts:
        for alias in concept.en + concept.ar:
            vocab.update(t.casefold() for t in _TOKEN.findall(alias))
    tokens = _TOKEN.findall(emitted)
    must = [e for e in topic.required_entities if e.must_survive_translation]
    language = detect_language(emitted)
    return AutomatedValidation(
        output_language=language, query_is_english=language == "en",
        entities_preserved=tuple(e.entity_id for e in must if e.canonical.casefold() in lowered),
        entities_missing=tuple(e.entity_id for e in must if e.canonical.casefold() not in lowered),
        concepts_preserved=tuple(c.concept_id for c in topic.required_concepts
                                 if any(a.casefold() in lowered for a in c.en + c.ar)),
        concepts_missing=tuple(c.concept_id for c in topic.required_concepts
                               if not any(a.casefold() in lowered for a in c.en + c.ar)),
        invented_numbers=tuple(sorted({t for t in tokens if _is_number(t) and t.casefold() not in vocab})),
        invented_terms=tuple(sorted({t for t in tokens if _is_acronym(t) and t.casefold() not in vocab})),
    )


# ---------------------------------------------------------------------------------------------------------------
# Planner records and snapshot
# ---------------------------------------------------------------------------------------------------------------
class PlannerStatus(str, Enum):
    COMPLETED = "completed"
    NO_TOOL_CALL = "no_tool_call"
    INVALID_TOOL_CALL = "invalid_tool_call"
    MISSING_OUTPUT = "missing_output"


class CallDisposition(str, Enum):
    VALID = "valid"              # executed against the retriever
    INVALID = "invalid"          # production: INVALID_INPUT, nothing retrieved
    DUPLICATE = "duplicate"      # identical to an earlier call: production runs it once
    OVER_BUDGET = "over_budget"  # beyond the per-message tool-call budget: production drops it


class SearchCall(_Strict):
    """One search_documents call, in the planner's original order, with its production disposition."""
    call_index: int = Field(ge=0)                 # position in the response's tool_calls
    disposition: CallDisposition
    duplicate_of: Optional[int] = None
    problems: Tuple[str, ...] = ()
    query: Optional[str] = None                   # effective (validated, stripped) query of a valid call
    requested_top_k: Optional[JSONValue] = None   # raw value as the planner sent it (None when absent)
    validated_top_k: Optional[int] = None         # production's top_k (default applied)
    effective_top_k: Optional[int] = None         # min(validated, POOL_DEPTH): evaluation depth
    top_k_capped: bool = False
    effective_min_score: Optional[float] = None
    filters: Dict[str, str] = Field(default_factory=dict)
    validation: Optional[AutomatedValidation] = None


def analyse_tool_calls(tool_calls: Sequence[ToolCall]) -> List[SearchCall]:
    """Production disposition of every search call (validation, de-duplication, budget). No validation field."""
    seen: Dict[Tuple[str, str], int] = {}
    executed = 0
    out: List[SearchCall] = []
    for index, call in enumerate(tool_calls):
        key = call_key(call.tool, call.arguments)
        duplicate_of = seen.get(key)
        if duplicate_of is None:
            seen[key] = index
            executed += 1
        if call.tool != SEARCH_TOOL:
            continue
        common = dict(call_index=index, requested_top_k=call.arguments.get("top_k"))
        if duplicate_of is not None:
            out.append(SearchCall(**common, disposition=CallDisposition.DUPLICATE, duplicate_of=duplicate_of))
            continue
        if executed > PRODUCTION_MAX_TOOL_CALLS:
            out.append(SearchCall(**common, disposition=CallDisposition.OVER_BUDGET))
            continue
        clean, problems = validate_search_arguments(call.arguments)
        if clean is None:
            out.append(SearchCall(**common, disposition=CallDisposition.INVALID, problems=tuple(problems)))
            continue
        eff = effective_search(clean)
        out.append(SearchCall(**common, disposition=CallDisposition.VALID, query=eff["query"],
                              validated_top_k=eff["top_k"], effective_top_k=min(eff["top_k"], POOL_DEPTH),
                              top_k_capped=eff["top_k"] > POOL_DEPTH, effective_min_score=eff["min_score"],
                              filters=eff["filters"]))
    return out


def _status_for(calls: Sequence[SearchCall]) -> PlannerStatus:
    if any(c.disposition is CallDisposition.VALID for c in calls):
        return PlannerStatus.COMPLETED
    if any(c.disposition is CallDisposition.INVALID for c in calls):
        return PlannerStatus.INVALID_TOOL_CALL
    return PlannerStatus.NO_TOOL_CALL


class PlannerRecord(_Strict):
    input: PlannerInput
    status: PlannerStatus
    response_text: Optional[str] = None
    tool_calls: Tuple[ToolCall, ...] = ()
    search_calls: Tuple[SearchCall, ...] = ()
    latency_ms: Optional[float] = Field(default=None, ge=0)
    input_tokens: Optional[int] = Field(default=None, ge=0)
    output_tokens: Optional[int] = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _status_rules(self) -> "PlannerRecord":
        if self.status is PlannerStatus.MISSING_OUTPUT:
            if self.response_text is not None or self.tool_calls or self.search_calls or self.latency_ms is not None:
                raise ValueError("missing_output records carry no planner output")
            return self
        if self.latency_ms is None:
            raise ValueError("a recorded planner output needs its latency")
        expected = analyse_tool_calls(self.tool_calls)
        stripped = [c.model_copy(update={"validation": None}) for c in self.search_calls]
        if stripped != expected:
            raise ValueError("search_calls do not match the production analysis of the recorded tool calls")
        for c in self.search_calls:
            if (c.disposition is CallDisposition.VALID) != (c.validation is not None):
                raise ValueError("every valid search call (and only those) carries an automated validation")
        if self.status is not _status_for(self.search_calls):
            raise ValueError("status does not follow from the recorded search calls")
        return self

    @property
    def key(self) -> Tuple[str, int]:
        return (self.input.topic_id, self.input.planner_repeat_id)

    @property
    def valid_calls(self) -> Tuple[SearchCall, ...]:
        return tuple(c for c in self.search_calls if c.disposition is CallDisposition.VALID)

    @property
    def single_valid_call(self) -> Optional[SearchCall]:
        calls = self.valid_calls
        return calls[0] if len(calls) == 1 else None

    @property
    def emitted_query(self) -> Optional[str]:
        """The effective query when exactly one search call was executed; None otherwise (see search_calls)."""
        call = self.single_valid_call
        return call.query if call is not None else None

    @property
    def validation(self) -> Optional[AutomatedValidation]:
        call = self.single_valid_call
        return call.validation if call is not None else None

    @property
    def search_call_index(self) -> Optional[int]:
        return self.search_calls[0].call_index if self.search_calls else None

    @property
    def n_search_calls(self) -> int:
        return len(self.search_calls)

    @property
    def problems(self) -> Tuple[str, ...]:
        return tuple(p for c in self.search_calls for p in c.problems)


def make_record(topic: Topic, planner_input: PlannerInput, response: Optional[PlannerResponse]) -> PlannerRecord:
    if response is None:
        return PlannerRecord(input=planner_input, status=PlannerStatus.MISSING_OUTPUT)
    calls = [c.model_copy(update={"validation": validate_emitted_query(topic, planner_input.user_message, c.query)})
             if c.disposition is CallDisposition.VALID else c for c in analyse_tool_calls(response.tool_calls)]
    return PlannerRecord(input=planner_input, status=_status_for(calls), response_text=response.response_text,
                         tool_calls=response.tool_calls, search_calls=tuple(calls), latency_ms=response.latency_ms,
                         input_tokens=response.input_tokens, output_tokens=response.output_tokens)


def compute_blockers(*, layer: str, dataset_synthetic: bool, planner: PlannerIdentity, prompt: PromptIdentity,
                     harness: HarnessInfo, records: Sequence[PlannerRecord]) -> Tuple[str, ...]:
    blockers = []
    if dataset_synthetic:
        blockers.append("synthetic dataset")
    if planner.synthetic:
        blockers.append("synthetic (fixture) planner")
    if prompt.variant is not PromptVariantId.P0:
        blockers.append("experimental prompt variant (P1)")
    if harness.dirty:
        blockers.append("harness working tree was dirty")
    count = lambda s: sum(1 for r in records if r.status is s)  # noqa: E731
    if count(PlannerStatus.MISSING_OUTPUT):
        blockers.append(f"{count(PlannerStatus.MISSING_OUTPUT)} missing planner output(s)")
    invalid = sum(1 for r in records for c in r.search_calls if c.disposition is CallDisposition.INVALID)
    if invalid:
        blockers.append(f"{invalid} invalid search call(s)")
    if layer == "C":
        multi = sum(1 for r in records if len(r.valid_calls) > 1)
        if multi:
            blockers.append(f"{multi} planner response(s) executed several search calls; production defines no "
                            "ranking-level aggregation, so these repeats have no topic-level score")
    return tuple(blockers)


class PlannerSnapshot(_Strict):
    schema_version: Literal["imedora.xling.planner_snapshot/1"]
    snapshot_id: Identifier
    created_at: AwareDatetime
    layer: Literal["B", "C"]
    run_id: Identifier
    input_variant: Literal["EN", "AR", "MIX"]
    repeats: int = Field(ge=1)
    scored_topic_ids: Tuple[Identifier, ...] = Field(min_length=1)
    dataset_id: Identifier
    dataset_sha256: Sha256
    dataset_synthetic: bool
    corpus_sha256: Literal["e03f461a9d40b7fef750755f4fec9b9adb2e03d18b570278a47d39d688db6ad9"]
    harness: HarnessInfo
    planner: PlannerIdentity
    prompt: PromptIdentity
    records: Tuple[PlannerRecord, ...]
    final_gate_blockers: Tuple[str, ...]
    snapshot_sha256: Sha256

    @model_validator(mode="after")
    def _verify(self) -> "PlannerSnapshot":
        if list(self.scored_topic_ids) != sorted(set(self.scored_topic_ids)):
            raise ValueError("scored_topic_ids must be unique and sorted")
        expected = [(t, r) for t in self.scored_topic_ids for r in range(1, self.repeats + 1)]
        keys = [rec.key for rec in self.records]
        if keys != expected:
            missing = sorted(set(expected) - set(keys))
            extra = sorted(set(keys) - set(expected))
            dupes = len(keys) - len(set(keys))
            raise ValueError(f"records must cover every expected (topic, repeat) exactly once, in order "
                             f"(missing {missing[:3]}, unexpected {extra[:3]}, duplicates {dupes})")
        for rec in self.records:
            if rec.input.source_variant != self.input_variant or rec.input.prompt_variant is not self.prompt.variant:
                raise ValueError(f"{rec.key}: record language variant or prompt variant differs from the snapshot")
        blockers = compute_blockers(layer=self.layer, dataset_synthetic=self.dataset_synthetic, planner=self.planner,
                                    prompt=self.prompt, harness=self.harness, records=self.records)
        if blockers != self.final_gate_blockers:
            raise ValueError("final_gate_blockers do not match the snapshot content")
        digest = content_sha256(self.model_dump(mode="json"), "snapshot_sha256")
        if digest != self.snapshot_sha256:
            raise ValueError(f"snapshot_sha256 mismatch: content hashes to {digest}")
        return self

    def record(self, topic_id: str, repeat: int) -> Optional[PlannerRecord]:
        return next((r for r in self.records if r.key == (topic_id, repeat)), None)

    def counts(self) -> Dict[str, int]:
        return {s.value: sum(1 for r in self.records if r.status is s) for s in PlannerStatus}

    def planner_outputs(self) -> Tuple[PlannerOutput, ...]:
        """Stage 1 PlannerOutput view of no_tool_call records and records with exactly ONE executed search call. The
        Stage 1 schema cannot express invalid, missing or several calls; those stay in the snapshot (authoritative)."""
        out = []
        for r in self.records:
            single = r.single_valid_call
            if not (r.status is PlannerStatus.NO_TOOL_CALL or single is not None):
                continue
            completed = single is not None
            v = r.validation
            out.append(PlannerOutput.model_validate({
                "schema_version": "imedora.xling.planner_output/1", "run_id": self.run_id,
                "topic_id": r.input.topic_id, "query_id": r.input.query_id, "source_variant": r.input.source_variant,
                "planner_repeat_id": r.input.planner_repeat_id, "prompt_variant": r.input.prompt_variant,
                "tool_called": completed,
                "search_arguments": dict(r.tool_calls[single.call_index].arguments) if completed else None,
                "emitted_query": r.emitted_query, "emitted_query_sha256": sha256_text(r.emitted_query) if completed else None,
                "output_contains_arabic": has_arabic(r.emitted_query) if completed else None,
                "concepts_preserved": v.concepts_preserved if v else (), "concepts_missing": v.concepts_missing if v else (),
                "entities_preserved": v.entities_preserved if v else (), "entities_missing": v.entities_missing if v else (),
                "latency_ms": r.latency_ms, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
            }))
        return tuple(out)


def verify_snapshot_hash(snapshot: PlannerSnapshot) -> bool:
    """Recompute (detects edits made through model_copy/model_construct, which skip validation)."""
    return content_sha256(snapshot.model_dump(mode="json"), "snapshot_sha256") == snapshot.snapshot_sha256


def execute_planner(*, layer: Literal["B", "C"], run_id: str, snapshot_id: str, loaded: LoadedDataset,
                    corpus: CorpusInfo, planner: Planner, prompt: PromptIdentity, input_variant: InputVariant,
                    repeats: int, harness: HarnessInfo, created_at: datetime,
                    topic_ids: Optional[Sequence[str]] = None) -> PlannerSnapshot:
    if input_variant not in AUTHORED:
        raise PlannerError("the planner receives the user's authored EN, AR or MIX query")
    if corpus.sha256 != CORPUS_SHA256:  # pragma: no cover
        raise PlannerError("corpus is not the frozen evaluation corpus")
    topics = {t.topic_id: t for t in loaded.dataset.topics}
    selected = sorted(set(topic_ids) if topic_ids is not None else topics)
    if not selected or any(t not in topics for t in selected):
        raise PlannerError("unknown or empty topic selection")
    if repeats < 1:
        raise PlannerError("repeats must be >= 1")
    records = []
    for topic_id in selected:
        query = getattr(topics[topic_id].queries, input_variant.value)
        for repeat in range(1, repeats + 1):
            planner_input = PlannerInput(
                topic_id=topic_id, query_id=query.query_id, source_variant=input_variant.value,
                planner_repeat_id=repeat, prompt_variant=prompt.variant, user_message=query.text,
                user_message_sha256=sha256_text(query.text))
            records.append(make_record(topics[topic_id], planner_input, planner.plan(planner_input, prompt)))
    content = dict(
        schema_version="imedora.xling.planner_snapshot/1", snapshot_id=snapshot_id, created_at=created_at,
        layer=layer, run_id=run_id, input_variant=input_variant.value, repeats=repeats,
        scored_topic_ids=tuple(selected), dataset_id=loaded.dataset.dataset_id, dataset_sha256=loaded.sha256,
        dataset_synthetic=loaded.dataset.synthetic, corpus_sha256=CORPUS_SHA256, harness=harness,
        planner=planner.identity, prompt=prompt, records=tuple(records),
        final_gate_blockers=compute_blockers(layer=layer, dataset_synthetic=loaded.dataset.synthetic,
                                             planner=planner.identity, prompt=prompt, harness=harness,
                                             records=records),
    )
    draft = PlannerSnapshot.model_construct(**content, snapshot_sha256="0" * 64)
    dumped = draft.model_dump(mode="json")
    return PlannerSnapshot.model_validate({**dumped, "snapshot_sha256": content_sha256(dumped, "snapshot_sha256")})
