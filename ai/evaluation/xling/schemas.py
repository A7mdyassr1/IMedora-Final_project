"""Evaluation dataset schema, version imedora.xling.dataset/1.

One JSON document = a dataset envelope + its topics. A topic is one information need with three authored
queries (EN, AR, MIX); relevance is later judged per topic, so the three variants share one set of labels.

Separation of data kinds:
  - `split`: pilot (pilot diagnostic thresholds), final (the only split that can reach final acceptance gates),
    diagnostic (never gated).
  - `diagnostic_labels`: descriptive breakdown labels. Gate code never sees them (see eligibility.py).
  - `synthetic` datasets: test fixtures. Their IDs carry the SYN- prefix, they can never hold an approved topic,
    and they can never feed a gate.

All models forbid unknown fields and are immutable after validation.
"""
import hashlib
from datetime import datetime
from enum import Enum
from typing import Annotated, Dict, List, Literal, Optional, Tuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from ai.evaluation.xling.constants import (
    CORPUS_SHA256, DATASET_SCHEMA_VERSION, ID_PATTERN, PRIMARY_DIALECTS, SHA256_PATTERN, SYNTHETIC_DATASET_ID_PREFIX,
    SYNTHETIC_ID_PREFIX, SYNTHETIC_NOTICE_MARKER,
)
from ai.evaluation.xling.prompt_variants import PromptVariantId
from ai.evaluation.xling.rules import (
    BLOCKING, approval_problems, has_arabic, has_latin, iter_free_text, patient_information_findings, trivial_rationale,
)

_DATASET_SCHEMA_LITERAL = "imedora.xling.dataset/1"
_CORPUS_SHA256_LITERAL = "e03f461a9d40b7fef750755f4fec9b9adb2e03d18b570278a47d39d688db6ad9"
if (_DATASET_SCHEMA_LITERAL, _CORPUS_SHA256_LITERAL) != (DATASET_SCHEMA_VERSION, CORPUS_SHA256):
    raise ImportError("schemas.py literals are out of sync with constants.py")

Identifier = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
Text = Annotated[str, StringConstraints(min_length=1, max_length=4000)]
Sha256 = Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=False)


def _non_blank(value: str, what: str) -> str:
    if not value.strip():
        raise ValueError(f"{what} must not be blank")
    if value != value.strip():
        raise ValueError(f"{what} must not have leading/trailing whitespace")
    return value


# ---------------------------------------------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------------------------------------------
class Split(str, Enum):
    PILOT = "pilot"
    FINAL = "final"
    DIAGNOSTIC = "diagnostic"


class TopicStatus(str, Enum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    RETIRED = "retired"


class QueryVariant(str, Enum):
    EN = "EN"
    AR = "AR"
    MIX = "MIX"


class DerivedVariant(str, Enum):
    AR_MT_EN = "AR_mt_en"    # planner output for the AR query (frozen Layer B snapshot)
    MIX_MT_EN = "MIX_mt_en"  # planner output for the MIX query
    AR_REF_EN = "AR_ref_en"  # optional human reference translation of the AR query


class QueryOrigin(str, Enum):
    HUMAN_AUTHORED = "human_authored"
    HUMAN_AUTHORED_NATIVE = "human_authored_native"
    # Stage 8.1: drafted by an AI assistant for human review. Never approvable (rules.approval_problems) and so never
    # final-gate eligible; a human author (a native Arabic speaker for AR / MIX) must write or adopt the query first.
    AI_DRAFT = "ai_draft"
    # Stage 8.2 (approved decision): an AI draft that a qualified, independent human reviewer has verified (information
    # need, answerability against the corpus, technical correctness, language / terminology / dialect), possibly
    # edited, and explicitly accepted responsibility for. The original draft stays recorded (`ai_draft`) for good;
    # this is never relabelled as human_authored.
    AI_ASSISTED_HUMAN_VALIDATED = "ai_assisted_human_validated"


class Dialect(str, Enum):
    MSA = "msa"
    EGYPTIAN = "egyptian"
    GULF = "gulf"
    LEVANTINE = "levantine"
    MAGHREBI = "maghrebi"
    IRAQI = "iraqi"


class TopicCategory(str, Enum):
    PROCEDURE = "procedure"
    ALARM = "alarm"
    SPECIFICATION = "specification"
    SAFETY = "safety"
    SOP_POLICY = "sop_policy"
    MAINTENANCE = "maintenance"


class EntityType(str, Enum):
    DEVICE_MODEL = "device_model"
    ERROR_CODE = "error_code"
    NUMBER_UNIT = "number_unit"
    PART = "part"
    STANDARD = "standard"


class GoldRole(str, Enum):
    PRIMARY = "primary"
    SECONDARY = "secondary"


class NegativeClass(str, Enum):
    NONE = "none"
    OUT_OF_CORPUS = "out_of_corpus"
    OUT_OF_SCOPE_DEVICE = "out_of_scope_device"
    AMBIGUOUS = "ambiguous"


class ExpectedRetrieval(str, Enum):
    RELEVANT_EXISTS = "relevant_exists"
    NO_RELEVANT_CHUNK = "no_relevant_chunk"


class ReviewDecision(str, Enum):
    APPROVE = "approve"
    REVISE = "revise"
    REJECT = "reject"


class ReviewRole(str, Enum):
    """Stage 8.4.1: the assignment a review record came from (set by the importer from the packet kind).
    VALIDATOR - a validator's rejection of an AI draft (accepted validations live in `AuthoredQuery.validation`);
    APPROVER  - any decision (approve, revise or reject) from an approval assignment."""
    VALIDATOR = "validator"
    APPROVER = "approver"


# ---------------------------------------------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------------------------------------------
class InformationNeed(_Strict):
    """Judge-facing statement of what a relevant chunk must contain (EN and AR)."""
    en: Text
    ar: Text

    @model_validator(mode="after")
    def _scripts(self) -> "InformationNeed":
        _non_blank(self.en, "information_need.en")
        _non_blank(self.ar, "information_need.ar")
        if has_arabic(self.en):
            raise ValueError("information_need.en must not contain Arabic script")
        if not has_arabic(self.ar):
            raise ValueError("information_need.ar must contain Arabic script")
        return self


class AiDraftRecord(_Strict):
    """The original AI draft of a query, preserved verbatim once a human has validated it (Stage 8.2)."""
    text: Text
    author_id: Identifier
    dialect: Optional[Dialect] = None
    code_switched_terms: Tuple[Text, ...] = ()
    source_dataset_id: Identifier
    source_dataset_sha256: Sha256


class EvidenceRef(_Strict):
    document_id: Identifier
    page: int = Field(ge=1)


class HumanValidation(_Strict):
    """A human's validation of an AI draft. Every check must be explicitly affirmed and the rationale must say what was
    checked: a rubber stamp is rejected. The validator becomes the query's responsible author (`author_id`), so the
    existing approval rules still require independent approvers on top of the validator."""
    validator_id: Identifier
    native_arabic: bool
    biomedical_role: str = Field(max_length=200)
    information_need_verified: bool
    answerability_verified: bool
    technical_correctness_verified: bool
    language_dialect_verified: bool
    responsibility_accepted: bool
    evidence_checked: Tuple[EvidenceRef, ...] = Field(min_length=1)
    flags_acknowledged: Tuple[Identifier, ...] = ()
    rationale: Text
    at: AwareDatetime
    packet_id: Identifier
    row_digest: Sha256

    @model_validator(mode="after")
    def _not_a_rubber_stamp(self) -> "HumanValidation":
        unchecked = [name for name in ("information_need_verified", "answerability_verified",
                                       "technical_correctness_verified", "language_dialect_verified",
                                       "responsibility_accepted") if getattr(self, name) is not True]
        if unchecked:
            raise ValueError(f"validation by {self.validator_id} is incomplete: {', '.join(unchecked)} not affirmed")
        if not self.biomedical_role.strip():
            raise ValueError(f"validation by {self.validator_id}: the validator's biomedical role is required")
        if trivial_rationale(self.rationale):
            raise ValueError(f"validation by {self.validator_id}: the rationale does not describe a meaningful review")
        return self


class AuthoredQuery(_Strict):
    query_id: Identifier
    text: Text
    origin: QueryOrigin
    author_id: Identifier
    dialect: Optional[Dialect] = None
    code_switched_terms: Tuple[Text, ...] = ()
    ai_draft: Optional[AiDraftRecord] = None          # Stage 8.2: only for ai_assisted_human_validated
    validation: Optional[HumanValidation] = None      # Stage 8.2: only for ai_assisted_human_validated

    @field_validator("text")
    @classmethod
    def _text(cls, value: str) -> str:
        return _non_blank(value, "query text")

    @model_validator(mode="after")
    def _provenance(self) -> "AuthoredQuery":
        validated = self.origin is QueryOrigin.AI_ASSISTED_HUMAN_VALIDATED
        if not validated:
            if self.ai_draft is not None or self.validation is not None:
                raise ValueError(f"{self.query_id}: ai_draft / validation records belong only to "
                                 "ai_assisted_human_validated queries (no silent relabelling of AI content)")
            return self
        if self.ai_draft is None or self.validation is None:
            raise ValueError(f"{self.query_id}: an ai_assisted_human_validated query must keep its original AI draft "
                             "and the human validation record")
        if self.validation.validator_id != self.author_id:
            raise ValueError(f"{self.query_id}: the validator must be the responsible author (author_id)")
        if self.validation.validator_id == self.ai_draft.author_id:
            raise ValueError(f"{self.query_id}: the AI drafter cannot validate its own draft")
        return self


class Queries(_Strict):
    EN: AuthoredQuery
    AR: AuthoredQuery
    MIX: AuthoredQuery

    @model_validator(mode="after")
    def _variant_rules(self) -> "Queries":
        en, ar, mix = self.EN, self.AR, self.MIX
        if has_arabic(en.text):
            raise ValueError("EN query must not contain Arabic script")
        if en.origin not in (QueryOrigin.HUMAN_AUTHORED, QueryOrigin.AI_DRAFT, QueryOrigin.AI_ASSISTED_HUMAN_VALIDATED) \
                or en.dialect or en.code_switched_terms:
            raise ValueError("EN query: origin must be human_authored (or ai_draft / ai_assisted_human_validated), "
                             "with no dialect or code_switched_terms")
        if not has_arabic(ar.text):
            raise ValueError("AR query must contain Arabic script")
        if ar.code_switched_terms:
            raise ValueError("AR query must not declare code_switched_terms (that is the MIX variant)")
        if not (has_arabic(mix.text) and has_latin(mix.text)):
            raise ValueError("MIX query must contain both Arabic and Latin script")
        if not mix.code_switched_terms:
            raise ValueError("MIX query must list its code_switched_terms")
        for term in mix.code_switched_terms:
            if term.casefold() not in mix.text.casefold():
                raise ValueError(f"MIX code_switched_term {term!r} does not occur in the MIX query text")
        for variant in (ar, mix):
            if variant.origin not in (QueryOrigin.HUMAN_AUTHORED_NATIVE, QueryOrigin.AI_DRAFT,
                                      QueryOrigin.AI_ASSISTED_HUMAN_VALIDATED):
                raise ValueError("AR and MIX queries must be human_authored_native (authored by a native Arabic "
                                 "speaker), an unapprovable ai_draft, or ai_assisted_human_validated")
            if variant.validation is not None and not variant.validation.native_arabic:
                raise ValueError(f"{variant.query_id}: AR / MIX validation requires a native-Arabic validator")
            if variant.dialect is None:
                raise ValueError("AR and MIX queries must record their dialect")
        if len({en.text, ar.text, mix.text}) != 3:
            raise ValueError("EN, AR and MIX query texts must differ")
        return self


class PlannerProducer(_Strict):
    """Which planner output a frozen *_mt_en text came from. Repeat IDs keep repeats independently evaluable."""
    layer_b_run_id: Identifier
    planner_repeat_id: int = Field(ge=1)
    prompt_variant: PromptVariantId


class DerivedQuery(_Strict):
    derivation_id: Identifier
    variant: DerivedVariant
    source_query_id: Identifier
    text: Text
    sha256: Sha256
    frozen_at: datetime
    producer: Optional[PlannerProducer] = None  # required for *_mt_en
    translator_id: Optional[Identifier] = None   # required for AR_ref_en

    @model_validator(mode="after")
    def _provenance(self) -> "DerivedQuery":
        _non_blank(self.text, "derived query text")
        if hashlib.sha256(self.text.encode("utf-8")).hexdigest() != self.sha256:
            raise ValueError(f"{self.derivation_id}: sha256 does not match the frozen text")
        if self.variant is DerivedVariant.AR_REF_EN:
            if self.translator_id is None or self.producer is not None:
                raise ValueError(f"{self.derivation_id}: AR_ref_en needs translator_id and no planner producer")
            if has_arabic(self.text):
                raise ValueError(f"{self.derivation_id}: a human reference translation must be English")
        else:
            if self.producer is None or self.translator_id is not None:
                raise ValueError(f"{self.derivation_id}: {self.variant.value} needs a planner producer and no translator_id")
        return self


# ---------------------------------------------------------------------------------------------------------------
# Gold candidates, required concepts/entities, negatives
# ---------------------------------------------------------------------------------------------------------------
class PageRef(_Strict):
    page: int = Field(ge=1)
    note: str = Field(default="", max_length=500)


class GoldDocument(_Strict):
    document_id: Identifier
    role: GoldRole
    pages: Tuple[PageRef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_pages(self) -> "GoldDocument":
        pages = [p.page for p in self.pages]
        if len(pages) != len(set(pages)):
            raise ValueError(f"{self.document_id}: duplicate gold page")
        return self


class GoldCandidates(_Strict):
    """Pre-judging candidates. NOT relevance labels: labels come only from blind pooled judging (Stage 2)."""
    answerable: bool
    documents: Tuple[GoldDocument, ...] = ()

    @model_validator(mode="after")
    def _consistent(self) -> "GoldCandidates":
        ids = [d.document_id for d in self.documents]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate gold document")
        if self.answerable and not any(d.role is GoldRole.PRIMARY for d in self.documents):
            raise ValueError("an answerable topic needs at least one primary gold document")
        if not self.answerable and self.documents:
            raise ValueError("an unanswerable topic must not list gold documents")
        return self


class GoldApprovalStatus(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    REVOKED = "revoked"   # withdraws an approval that was in effect


class GoldPageApproval(_Strict):
    """Explicit decision on ONE gold candidate page. Pooling uses only pages whose latest decision is `approved`.

    Gold approval is never inferred from topic approval, query review or `review.gold_reviewer_ids`.
    """
    topic_id: Identifier
    document_id: Identifier
    page: int = Field(ge=1)
    reviewer_id: Identifier
    status: GoldApprovalStatus
    at: AwareDatetime
    note: str = Field(default="", max_length=500)


def effective_gold_page_decisions(topic: "Topic") -> Dict[Tuple[str, int], Optional[GoldPageApproval]]:
    """For every gold candidate page of the topic: its latest decision, or None when it was never decided."""
    decisions: Dict[Tuple[str, int], Optional[GoldPageApproval]] = {
        (d.document_id, p.page): None for d in topic.gold_candidates.documents for p in d.pages}
    for approval in sorted(topic.gold_page_approvals, key=lambda a: a.at):
        decisions[(approval.document_id, approval.page)] = approval
    return decisions


class RequiredConcept(_Strict):
    concept_id: Identifier
    en: Tuple[Text, ...] = Field(min_length=1)
    ar: Tuple[Text, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _scripts(self) -> "RequiredConcept":
        if any(has_arabic(t) for t in self.en):
            raise ValueError(f"{self.concept_id}: English aliases must not contain Arabic script")
        if not all(has_arabic(t) for t in self.ar):
            raise ValueError(f"{self.concept_id}: every Arabic alias must contain Arabic script")
        return self


class RequiredEntity(_Strict):
    entity_id: Identifier
    type: EntityType
    canonical: Text
    must_survive_translation: bool = True


class NegativeAdjudicationDecision(str, Enum):
    CLEAN_NEGATIVE = "clean_negative"  # a human confirmed the corpus holds no answer: may enter negative analyses
    EXCLUDE = "exclude"                # stays out of every negative analysis


class NegativeAdjudication(_Strict):
    """Explicit human adjudication of an AMBIGUOUS negative. Without it an ambiguous topic is never a clean negative."""
    decision: NegativeAdjudicationDecision
    adjudicator_id: Identifier
    at: datetime
    rationale: Text


class Negative(_Strict):
    negative_class: NegativeClass
    expected: ExpectedRetrieval
    adjudication: Optional[NegativeAdjudication] = None

    @model_validator(mode="after")
    def _adjudication_only_for_ambiguous(self) -> "Negative":
        if self.adjudication is not None and self.negative_class is not NegativeClass.AMBIGUOUS:
            raise ValueError("negative.adjudication is only valid for negative_class 'ambiguous'")
        return self


# ---------------------------------------------------------------------------------------------------------------
# Diagnostic-only labels (never read by gate code)
# ---------------------------------------------------------------------------------------------------------------
class DiagnosticLabels(_Strict):
    difficulty: Optional[Literal["easy", "medium", "hard"]] = None
    lexical_overlap_en: Optional[Literal["low", "mid", "high"]] = None
    has_numbers: Optional[bool] = None
    transliterated_terms: Tuple[Text, ...] = ()
    query_length_bucket: Optional[Literal["short", "long"]] = None
    notes: str = Field(default="", max_length=1000)


# ---------------------------------------------------------------------------------------------------------------
# Review
# ---------------------------------------------------------------------------------------------------------------
class ReviewRecord(_Strict):
    reviewer_id: Identifier
    native_arabic: bool
    biomedical_role: str = Field(default="", max_length=200)
    decision: ReviewDecision
    equivalent_to_en: Optional[bool] = None  # AR/MIX: does it express the same information need as EN?
    natural: Optional[bool] = None           # AR/MIX: would a native biomedical user phrase it this way?
    at: datetime
    note: str = Field(default="", max_length=1000)
    # Stage 8.2: SHA-256 of the exact query text reviewed (UTF-8). Required for an approval of an
    # ai_assisted_human_validated query to count; an approval of different text is stale.
    reviewed_text_sha256: Optional[Sha256] = None
    # Stage 8.4.1: role from the packet assignment. Optional for backward compatibility: on a human-authored query
    # every review is an approval; on an AI-assisted query a record without a role is unverifiable history (G2).
    role: Optional[ReviewRole] = None


class StatusChange(_Strict):
    status: TopicStatus
    by: Identifier
    at: datetime


class Review(_Strict):
    EN: Tuple[ReviewRecord, ...] = ()
    AR: Tuple[ReviewRecord, ...] = ()
    MIX: Tuple[ReviewRecord, ...] = ()
    gold_reviewer_ids: Tuple[Identifier, ...] = ()
    status_history: Tuple[StatusChange, ...] = ()

    @model_validator(mode="after")
    def _chronological(self) -> "Review":
        times = [s.at for s in self.status_history]
        if times != sorted(times):
            raise ValueError("status_history must be in chronological order")
        return self


# ---------------------------------------------------------------------------------------------------------------
# Topic and dataset
# ---------------------------------------------------------------------------------------------------------------
class ReviewFlag(_Strict):
    """A topic-specific warning every validator of the topic's queries must explicitly acknowledge (Stage 8.2)."""
    flag_id: Identifier
    message: Text


class Topic(_Strict):
    topic_id: Identifier
    split: Split
    status: TopicStatus
    category: TopicCategory
    information_need: InformationNeed
    queries: Queries
    derived_queries: Tuple[DerivedQuery, ...] = ()
    gold_candidates: GoldCandidates
    gold_page_approvals: Tuple[GoldPageApproval, ...] = ()
    required_concepts: Tuple[RequiredConcept, ...] = ()
    required_entities: Tuple[RequiredEntity, ...] = ()
    negative: Negative
    diagnostic_labels: DiagnosticLabels = DiagnosticLabels()
    review: Review = Review()
    review_flags: Tuple[ReviewFlag, ...] = ()

    @model_validator(mode="after")
    def _integrity(self) -> "Topic":
        tid = self.topic_id
        self._check_gold_page_approvals()
        self._check_validations()
        for variant in QueryVariant:
            expected = f"{tid}-{variant.value}"
            if getattr(self.queries, variant.value).query_id != expected:
                raise ValueError(f"{tid}: {variant.value} query_id must be {expected!r}")

        source_for = {DerivedVariant.AR_MT_EN: self.queries.AR.query_id,
                      DerivedVariant.AR_REF_EN: self.queries.AR.query_id,
                      DerivedVariant.MIX_MT_EN: self.queries.MIX.query_id}
        derivation_ids, producer_keys, translator_keys = set(), set(), set()
        for d in self.derived_queries:
            if d.source_query_id != source_for[d.variant]:
                raise ValueError(f"{d.derivation_id}: {d.variant.value} must derive from {source_for[d.variant]}")
            if d.derivation_id in derivation_ids:
                raise ValueError(f"{tid}: duplicate derivation_id {d.derivation_id}")
            derivation_ids.add(d.derivation_id)
            if d.producer is not None:
                key = (d.variant, d.producer.layer_b_run_id, d.producer.planner_repeat_id, d.producer.prompt_variant)
                if key in producer_keys:
                    raise ValueError(f"{tid}: two derived queries from the same run/repeat/prompt for {d.variant.value}")
                producer_keys.add(key)
            else:
                key2 = (d.variant, d.translator_id)
                if key2 in translator_keys:
                    raise ValueError(f"{tid}: duplicate reference translation by {d.translator_id}")
                translator_keys.add(key2)

        if self.split is Split.FINAL:
            for variant in ("AR", "MIX"):
                dialect = getattr(self.queries, variant).dialect
                if dialect is None or dialect.value not in PRIMARY_DIALECTS:
                    raise ValueError(f"{tid}: final-split {variant} query must use a primary dialect "
                                     f"({', '.join(sorted(PRIMARY_DIALECTS))}); other dialects are diagnostic only")

        positive = self.negative.negative_class is NegativeClass.NONE
        if positive:
            if self.negative.expected is not ExpectedRetrieval.RELEVANT_EXISTS or not self.gold_candidates.answerable:
                raise ValueError(f"{tid}: negative_class 'none' requires expected=relevant_exists and answerable gold")
            if not self.required_concepts:
                raise ValueError(f"{tid}: an answerable topic needs at least one required concept")
        else:
            if self.negative.expected is not ExpectedRetrieval.NO_RELEVANT_CHUNK or self.gold_candidates.answerable:
                raise ValueError(f"{tid}: a negative topic requires expected=no_relevant_chunk and answerable=false")

        for name, items, attr in (("concept", self.required_concepts, "concept_id"),
                                  ("entity", self.required_entities, "entity_id")):
            ids = [getattr(i, attr) for i in items]
            if len(ids) != len(set(ids)):
                raise ValueError(f"{tid}: duplicate {name} id")

        if self.status is TopicStatus.APPROVED:
            problems = approval_problems(self)
            if problems:
                raise ValueError(f"{tid}: status 'approved' but the approval rule is not met: " + "; ".join(problems))
        return self

    def _check_validations(self) -> None:
        """An AI-assisted query must have been checked against this topic's evidence and every review flag."""
        tid = self.topic_id
        flags = {f.flag_id for f in self.review_flags}
        if len(flags) != len(self.review_flags):
            raise ValueError(f"{tid}: duplicate review flag id")
        gold = {(d.document_id, p.page) for d in self.gold_candidates.documents for p in d.pages}
        for variant in QueryVariant:
            v = getattr(self.queries, variant.value).validation
            if v is None:
                continue
            missing = sorted(flags - set(v.flags_acknowledged))
            if missing:
                raise ValueError(f"{tid}-{variant.value}: review flag(s) {missing} not acknowledged by the validator")
            if set(v.flags_acknowledged) - flags:
                raise ValueError(f"{tid}-{variant.value}: acknowledges unknown review flag(s)")
            if self.gold_candidates.answerable and not {(e.document_id, e.page) for e in v.evidence_checked} & gold:
                raise ValueError(f"{tid}-{variant.value}: answerability must be checked against at least one gold "
                                 "candidate page")

    def _check_gold_page_approvals(self) -> None:
        """Invalid approval records are rejected: wrong topic, not a gold candidate page, simultaneous conflicting
        decisions on one page, or a revocation of a page that was not approved at that moment."""
        tid = self.topic_id
        candidates = {(d.document_id, p.page) for d in self.gold_candidates.documents for p in d.pages}
        by_page: Dict[Tuple[str, int], List[GoldPageApproval]] = {}
        for a in self.gold_page_approvals:
            if a.topic_id != tid:
                raise ValueError(f"{tid}: gold page approval names topic {a.topic_id}")
            if (a.document_id, a.page) not in candidates:
                raise ValueError(f"{tid}: gold page approval for {a.document_id} p{a.page}, "
                                 "which is not a gold candidate page of this topic")
            by_page.setdefault((a.document_id, a.page), []).append(a)
        for (doc, page), records in by_page.items():
            records.sort(key=lambda r: r.at)
            if len({r.at for r in records}) != len(records):
                raise ValueError(f"{tid}: {doc} p{page} has two gold decisions with the same timestamp")
            in_effect: Optional[GoldApprovalStatus] = None
            for r in records:
                if r.status is GoldApprovalStatus.REVOKED and in_effect is not GoldApprovalStatus.APPROVED:
                    raise ValueError(f"{tid}: {doc} p{page} revoked by {r.reviewer_id} but no approval was in effect")
                in_effect = r.status


class LineageEntry(_Strict):
    """One step of a dataset's version history (Stage 8.2). A new version is always a new file; nothing is edited in
    place. `change` says what produced this version from the parent."""
    parent_dataset_id: Identifier
    parent_sha256: Sha256
    change: Literal["structured_review_flags", "review_import", "status_change"]
    import_id: Optional[Identifier] = None
    packet_manifest_sha256: Optional[Sha256] = None
    at: AwareDatetime


class Dataset(_Strict):
    schema_version: Literal["imedora.xling.dataset/1"]
    dataset_id: Identifier
    description: Text
    synthetic: bool
    synthetic_notice: Optional[Text] = None
    corpus_sha256: Literal["e03f461a9d40b7fef750755f4fec9b9adb2e03d18b570278a47d39d688db6ad9"]
    contains_patient_information: Literal[False]
    created_at: datetime
    topics: Tuple[Topic, ...] = Field(min_length=1)
    lineage: Tuple[LineageEntry, ...] = ()

    @model_validator(mode="after")
    def _integrity(self) -> "Dataset":
        topic_ids = [t.topic_id for t in self.topics]
        if len(topic_ids) != len(set(topic_ids)):
            raise ValueError("duplicate topic_id")
        query_ids = [getattr(t.queries, v.value).query_id for t in self.topics for v in QueryVariant]
        derivation_ids = [d.derivation_id for t in self.topics for d in t.derived_queries]
        if len(query_ids) != len(set(query_ids)) or len(derivation_ids) != len(set(derivation_ids)):
            raise ValueError("duplicate query_id or derivation_id across topics")

        synthetic_ids = [t for t in topic_ids if t.startswith(SYNTHETIC_ID_PREFIX)]
        if self.synthetic:
            if not self.dataset_id.startswith(SYNTHETIC_DATASET_ID_PREFIX):
                raise ValueError(f"a synthetic dataset_id must start with {SYNTHETIC_DATASET_ID_PREFIX!r}")
            if not self.synthetic_notice or SYNTHETIC_NOTICE_MARKER not in self.synthetic_notice:
                raise ValueError(f"a synthetic dataset needs a synthetic_notice containing {SYNTHETIC_NOTICE_MARKER!r}")
            if len(synthetic_ids) != len(topic_ids):
                raise ValueError(f"every topic in a synthetic dataset must use the {SYNTHETIC_ID_PREFIX!r} prefix")
            if any(t.status is TopicStatus.APPROVED for t in self.topics):
                raise ValueError("a synthetic dataset must not contain approved topics")
        else:
            if self.dataset_id.startswith(SYNTHETIC_DATASET_ID_PREFIX) or synthetic_ids or self.synthetic_notice:
                raise ValueError("a non-synthetic dataset must not carry synthetic markers")

        # Strong evidence of patient data blocks the whole dataset pending review. Weak signals (digit runs,
        # e-mail addresses) are warnings only: see dataset.load_dataset / LoadedDataset.warnings.
        blocking = patient_information_findings(iter_free_text(self.model_dump(mode="json")), BLOCKING)
        if blocking:
            raise ValueError("dataset BLOCKED pending review - strong evidence of patient information: "
                             + "; ".join(blocking[:10]))
        return self
