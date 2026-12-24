"""Which topics may feed FINAL acceptance gates, the restricted view gate code receives, and negative roles.

A topic qualifies only if ALL hold:
  - its dataset is not synthetic;
  - split == final (pilot topics feed only pilot diagnostics; diagnostic topics feed nothing);
  - status == approved;
  - AR and MIX queries use a primary dialect (MSA, Egyptian, Gulf);
  - the reviewer-approval rule is satisfied when re-checked here (the stored status alone is not trusted), including
    Stage 8.4.1 topic-level reviewer independence derived from the stored history; `coordinators` adds the
    coordinator identities of the whole dataset (final_gate_topics passes them).

Gate code receives `GateTopic`, which is built field by field and has no diagnostic_labels and no review data.
Diagnostic labels are reachable only through diagnostics.py, which gate code must not import.

Negative roles (policy): an AMBIGUOUS negative is never a clean negative and never enters a negative analysis
(e.g. a negative AUROC gate) unless a human adjudicated it as `clean_negative`.
"""
from enum import Enum
from typing import AbstractSet, List, Tuple

from pydantic import BaseModel, ConfigDict

from ai.evaluation.xling.constants import PRIMARY_DIALECTS
from ai.evaluation.xling.rules import approval_problems, dataset_coordinators
from ai.evaluation.xling.schemas import (
    Dataset, DerivedQuery, GoldCandidates, Negative, NegativeAdjudicationDecision, NegativeClass, Queries,
    RequiredConcept, RequiredEntity, Split, Topic, TopicStatus,
)


class SyntheticGateInputError(RuntimeError):
    """Synthetic data was offered to final-gate selection."""


class NegativeRole(str, Enum):
    POSITIVE = "positive"                    # answerable: scored by nDCG / Recall / MRR / Hit
    CLEAN_NEGATIVE = "clean_negative"        # may enter negative analyses
    EXCLUDED_AMBIGUOUS = "excluded_ambiguous"  # in no metric and no negative analysis


def negative_role(negative: Negative) -> NegativeRole:
    if negative.negative_class is NegativeClass.NONE:
        return NegativeRole.POSITIVE
    if negative.negative_class is NegativeClass.AMBIGUOUS:
        adjudication = negative.adjudication
        if adjudication is not None and adjudication.decision is NegativeAdjudicationDecision.CLEAN_NEGATIVE:
            return NegativeRole.CLEAN_NEGATIVE
        return NegativeRole.EXCLUDED_AMBIGUOUS
    return NegativeRole.CLEAN_NEGATIVE


class GateTopic(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    topic_id: str
    queries: Queries
    derived_queries: Tuple[DerivedQuery, ...]
    gold_candidates: GoldCandidates
    required_concepts: Tuple[RequiredConcept, ...]
    required_entities: Tuple[RequiredEntity, ...]
    negative: Negative

    @property
    def role(self) -> NegativeRole:
        return negative_role(self.negative)


def final_gate_ineligibility(topic: Topic, *, dataset_synthetic: bool,
                             coordinators: AbstractSet[str] = frozenset()) -> List[str]:
    """Every reason `topic` cannot feed a final acceptance gate. Empty list = eligible."""
    reasons = []
    if dataset_synthetic:
        reasons.append("synthetic dataset")
    if topic.split is not Split.FINAL:
        reasons.append(f"split is {topic.split.value!r}, not 'final'")
    if topic.status is not TopicStatus.APPROVED:
        reasons.append(f"status is {topic.status.value!r}, not 'approved'")
    for variant in ("AR", "MIX"):
        dialect = getattr(topic.queries, variant).dialect
        if dialect is None or dialect.value not in PRIMARY_DIALECTS:
            reasons.append(f"{variant} dialect is not primary (diagnostic only)")
    reasons.extend(approval_problems(topic, coordinators))
    return reasons


def to_gate_topic(topic: Topic) -> GateTopic:
    return GateTopic(
        topic_id=topic.topic_id,
        queries=topic.queries,
        derived_queries=topic.derived_queries,
        gold_candidates=topic.gold_candidates,
        required_concepts=topic.required_concepts,
        required_entities=topic.required_entities,
        negative=topic.negative,
    )


def final_gate_topics(dataset: Dataset) -> Tuple[GateTopic, ...]:
    if dataset.synthetic:
        raise SyntheticGateInputError("synthetic datasets can never feed final acceptance gates")
    coordinators = dataset_coordinators(dataset.topics)
    return tuple(to_gate_topic(t) for t in dataset.topics
                 if not final_gate_ineligibility(t, dataset_synthetic=False, coordinators=coordinators))
