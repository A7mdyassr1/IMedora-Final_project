"""Stage 8.1 AI-drafted pilot dataset: structure, provenance against the frozen corpus, and that nothing in it is an
approval, judgment or adjudication. These tests describe a DRAFT; they assert no retrieval quality."""
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from ai.evaluation.xling.dataset import load_dataset
from ai.evaluation.xling.eligibility import final_gate_ineligibility
from ai.evaluation.xling.readiness import dataset_readiness

DRAFT_DIR = Path(__file__).resolve().parents[1] / "datasets" / "pilot-draft-v0"
PRIMARY = ("msa", "egyptian", "gulf")
NEG_CLASSES = {"clean_negative", "ambiguous_negative"}


@pytest.fixture(scope="module")
def draft(corpus):
    return load_dataset(DRAFT_DIR / "dataset.json", corpus)          # real dataset: synthetic is NOT allowed


@pytest.fixture(scope="module")
def provenance():
    return json.loads((DRAFT_DIR / "provenance.json").read_text(encoding="utf-8"))


def _positives(draft):
    return [t for t in draft.dataset.topics if t.negative.negative_class.value == "none"]


def test_shape_18_answerable_topics_54_queries_plus_negative_candidates(draft):
    ds = draft.dataset
    assert ds.synthetic is False and draft.warnings == ()
    positives = _positives(draft)
    assert len(positives) == 18 and 3 * len(positives) == 54
    negatives = Counter(t.negative.negative_class.value for t in ds.topics if t not in positives)
    assert negatives == {"out_of_scope_device": 1, "out_of_corpus": 1, "ambiguous": 2}
    assert {t.split.value for t in ds.topics} == {"pilot"}


def test_everything_is_an_unapproved_ai_draft(draft):
    for t in draft.dataset.topics:
        assert t.status.value == "draft" and [s.status.value for s in t.review.status_history] == ["draft"]
        for v in ("EN", "AR", "MIX"):
            q = getattr(t.queries, v)
            assert (q.origin.value, q.author_id) == ("ai_draft", "AI-DRAFT")
        assert t.gold_page_approvals == () and t.negative.adjudication is None
        assert t.review.EN == t.review.AR == t.review.MIX == () and t.review.gold_reviewer_ids == ()
        assert final_gate_ineligibility(t, dataset_synthetic=False)


def test_dialects_are_balanced_and_differ_within_a_topic(draft):
    positives = _positives(draft)
    for v in ("AR", "MIX"):
        assert Counter(getattr(t.queries, v).dialect.value for t in positives) == {d: 6 for d in PRIMARY}
    assert all(t.queries.AR.dialect != t.queries.MIX.dialect for t in draft.dataset.topics)


def test_every_corpus_document_is_covered_and_none_dominates(draft):
    docs = Counter(t.gold_candidates.documents[0].document_id for t in _positives(draft))
    assert len(docs) == 8 and max(docs.values()) <= 3


def test_provenance_matches_the_dataset_and_the_frozen_corpus(draft, provenance, corpus):
    assert provenance["dataset_id"] == draft.dataset.dataset_id
    assert provenance["corpus_sha256"] == corpus.sha256
    assert set(provenance["topics"]) == {t.topic_id for t in draft.dataset.topics}
    for t in draft.dataset.topics:
        p = provenance["topics"][t.topic_id]
        refs = p.get("gold_candidates", []) + p.get("negative_candidates", []) + p.get("pages_to_check_for_an_answer", [])
        for ref in refs:
            assert ref["chunk_ids"], (t.topic_id, ref)
            for chunk_id in ref["chunk_ids"]:
                chunk = corpus.chunks[chunk_id]
                assert (chunk.document_id, chunk.page) == (ref["document_id"], ref["page"]), chunk_id
        for ref in p.get("negative_candidates", []) + p.get("pages_to_check_for_an_answer", []):
            assert ref["proposed_class"] in NEG_CLASSES and ref["reason"]
        if t.gold_candidates.answerable:
            gold = {(d.document_id, pg.page) for d in t.gold_candidates.documents for pg in d.pages}
            assert {(g["document_id"], g["page"]) for g in p["gold_candidates"]} == gold
            assert not gold & {(n["document_id"], n["page"]) for n in p["negative_candidates"]}
            assert p["document_id"] == t.gold_candidates.documents[0].document_id


def test_no_long_verbatim_passages_from_the_manuals(draft, provenance, corpus):
    words = lambda s: re.findall(r"[a-z0-9]+", s.lower())   # noqa: E731
    k = 12
    shingles = set()
    for chunk in corpus.chunks.values():
        w = words(chunk.text)
        shingles.update(tuple(w[i:i + k]) for i in range(len(w) - k + 1))

    def strings(o):
        if isinstance(o, dict):
            for key, v in o.items():
                if key not in ("chunk_ids", "document_id", "corpus_sha256"):
                    yield from strings(v)
        elif isinstance(o, list):
            for v in o:
                yield from strings(v)
        elif isinstance(o, str):
            yield o

    raw = json.loads((DRAFT_DIR / "dataset.json").read_text(encoding="utf-8"))
    for text in list(strings(raw)) + list(strings(provenance)):
        w = words(text)
        assert not any(tuple(w[i:i + k]) in shingles for i in range(len(w) - k + 1)), text[:80]


def test_readiness_reports_every_missing_decision(draft):
    r = dataset_readiness(draft)
    assert (r["topics"], r["queries"], r["final_gate_eligible_topics"]) == (22, 66, 0)
    assert r["gold_pages"] == {"undecided": 23} and r["dialect_decisions_pending"] == 44
    assert r["query_origins"] == {v: {"ai_draft": 22} for v in ("EN", "AR", "MIX")}
    assert r["negatives"]["by_role"] == {"clean_negative": 2, "excluded_ambiguous": 2, "positive": 18}
    missing = r["missing_human_decisions"]
    assert set(missing) == {t.topic_id for t in draft.dataset.topics}
    for tid in ("N03", "N04"):
        assert any("adjudication missing" in m for m in missing[tid])
    for tid, needs in missing.items():
        for v in ("EN", "AR", "MIX"):
            assert any(n.startswith(f"{v}: query is an AI draft") for n in needs), tid
        assert any("no named gold reviewer" in n for n in needs)
        if tid.startswith("P"):
            assert any(n.startswith("gold page ") for n in needs) and \
                "answerable topic has no approved gold page" in needs
