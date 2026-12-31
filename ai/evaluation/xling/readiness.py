"""Dataset readiness report (Stage 7.2). Read-only: describes a validated dataset and lists the human decisions that
are still missing. It applies only the existing rules (schemas, rules.approval_problems, eligibility) - it never
approves, adjudicates or fills anything in, and it sets no new threshold.

Planning reference (NOT a gate): the reviewed proposal is 54 queries = 18 topics x EN/AR/MIX (pilot). The Stage 1
spec recommends an expanded final held-out split (>= 60 topics, preferably 100); that sizing is a pending human
decision, so it is reported, never enforced.
"""
import re
from collections import Counter
from typing import Any, Dict, List

from ai.evaluation.xling.constants import PRIMARY_DIALECTS
from ai.evaluation.xling.dataset import LoadedDataset
from ai.evaluation.xling.eligibility import NegativeRole, final_gate_ineligibility, negative_role
from ai.evaluation.xling.rules import approval_advisories, approval_problems, dataset_coordinators, stale_reviews
from ai.evaluation.xling.schemas import GoldApprovalStatus, NegativeClass, effective_gold_page_decisions

PLANNED_PILOT_TOPICS = 18
PLANNED_PILOT_QUERIES = 54
RECOMMENDED_FINAL_TOPICS = 60      # recommendation from the Stage 1 spec; approval pending


def _counter(values) -> Dict[str, int]:
    return dict(sorted(Counter(values).items()))


def dataset_readiness(loaded: LoadedDataset) -> Dict[str, Any]:
    ds = loaded.dataset
    topics = ds.topics
    missing: Dict[str, List[str]] = {}
    gold = Counter()
    eligible = 0
    ineligibility = Counter()
    coordinators = dataset_coordinators(topics)
    for t in topics:
        needs: List[str] = []
        for (doc, page), decision in sorted(effective_gold_page_decisions(t).items()):
            state = "undecided" if decision is None else decision.status.value
            gold[state] += 1
            if decision is None:
                needs.append(f"gold page {doc} p{page}: no approval decision")
        if t.gold_candidates.answerable and not any(
                d is not None and d.status is GoldApprovalStatus.APPROVED
                for d in effective_gold_page_decisions(t).values()):
            needs.append("answerable topic has no approved gold page")
        if t.negative.negative_class is NegativeClass.AMBIGUOUS and t.negative.adjudication is None:
            needs.append("ambiguous negative: adjudication missing (excluded from every metric until decided)")
        needs.extend(approval_problems(t, coordinators))
        for flag in t.review_flags:
            unvalidated = [v for v in ("EN", "AR", "MIX") if getattr(t.queries, v).origin.value == "ai_draft"]
            if unvalidated:
                needs.append(f"review flag {flag.flag_id}: must be acknowledged by the validator of "
                             f"{', '.join(unvalidated)} ({flag.message[:80]}...)")
        for v in ("AR", "MIX"):
            q = getattr(t.queries, v)
            if q.origin.value == "ai_draft":
                needs.append(f"{v}: dialect {q.dialect.value!r} is an AI-proposed assignment; the native-Arabic "
                             "author must confirm or change it")
        reasons = final_gate_ineligibility(t, dataset_synthetic=ds.synthetic, coordinators=coordinators)
        eligible += not reasons
        ineligibility.update(re.sub(r"\d+", "#", r) for r in reasons)   # group by rule, counts masked
        if needs:
            missing[t.topic_id] = needs
    dialects = {v: _counter(getattr(t.queries, v).dialect.value for t in topics) for v in ("AR", "MIX")}
    n = len(topics)
    return {
        "dataset_id": ds.dataset_id, "dataset_sha256": loaded.sha256, "synthetic": ds.synthetic,
        "topics": n, "queries": 3 * n,
        "planning_reference": {"pilot_topics": PLANNED_PILOT_TOPICS, "pilot_queries": PLANNED_PILOT_QUERIES,
                               "recommended_final_topics": RECOMMENDED_FINAL_TOPICS,
                               "final_split_topics": sum(t.split.value == "final" for t in topics),
                               "note": "reference only; final sizing is a pending human decision"},
        "by_split": _counter(t.split.value for t in topics),
        "by_status": _counter(t.status.value for t in topics),
        "by_category": _counter(t.category.value for t in topics),
        "dialects": dialects,
        "query_origins": {v: _counter(getattr(t.queries, v).origin.value for t in topics) for v in ("EN", "AR", "MIX")},
        "dialect_decisions_pending": sum(getattr(t.queries, v).origin.value == "ai_draft"
                                         for t in topics for v in ("AR", "MIX")),
        "non_primary_dialect_topics": sorted(t.topic_id for t in topics if any(
            getattr(t.queries, v).dialect.value not in PRIMARY_DIALECTS for v in ("AR", "MIX"))),
        "negatives": {"by_class": _counter(t.negative.negative_class.value for t in topics),
                      "by_role": _counter(negative_role(t.negative).value for t in topics),
                      "positive_topics": sum(negative_role(t.negative) is NegativeRole.POSITIVE for t in topics)},
        "primary_gold_documents": _counter(d.document_id for t in topics for d in t.gold_candidates.documents
                                           if d.role.value == "primary"),
        "gold_pages": dict(sorted(gold.items())),
        "final_gate_eligible_topics": eligible,
        "final_gate_ineligibility_reasons": dict(sorted(ineligibility.items())),
        "missing_human_decisions": missing,
        "review_flags": {t.topic_id: [f.flag_id for f in t.review_flags] for t in topics if t.review_flags},
        "validated_queries": sum(getattr(t.queries, v).origin.value == "ai_assisted_human_validated"
                                 for t in topics for v in ("EN", "AR", "MIX")),
        "lineage": [{"change": e.change, "parent_sha256": e.parent_sha256} for e in ds.lineage],
        "stale_reviews_ignored": {t.topic_id: stale_reviews(t) for t in topics if stale_reviews(t)},
        "author_notes": {t.topic_id: t.diagnostic_labels.notes for t in topics if t.diagnostic_labels.notes},
        "advisories": {t.topic_id: approval_advisories(t) for t in topics if approval_advisories(t)},
        "load_warnings": list(loaded.warnings),
    }
