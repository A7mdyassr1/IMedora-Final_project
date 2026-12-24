"""Blind judge packets (whitelist, shuffle, leakage), judgment sets, adjudication rule and weighted kappa."""
import json

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.constants import PILOT_KAPPA_THRESHOLD
from ai.evaluation.xling.judging import (
    AgreementStats, PilotAgreementStatus, pilot_agreement_status, ITEM_FIELDS, PACKET_FIELDS, FinalLabelSet, IncompleteJudgingError, JudgePacket, Judgment, JudgingError,
    LabelRule, PacketItem, Purpose, disputed_items, finalize_labels, item_id_for, judgment_set_problems,
    make_packet, needs_adjudication, seal_judgment_set, weighted_kappa,
)
from ai.evaluation.xling.pooling import build_pool
from ai.evaluation.xling.tests.builders import T0, default_grade, judge, run_pipeline, two_runs


@pytest.fixture
def pool(loaded, corpus):
    return build_pool("SYN-POOL-1", T0, loaded, corpus, two_runs(loaded, corpus))


# ---- packets --------------------------------------------------------------------------------------------------
def test_packet_schema_is_exactly_the_whitelist():
    assert tuple(PacketItem.model_fields) == ITEM_FIELDS
    assert tuple(JudgePacket.model_fields) == PACKET_FIELDS
    with pytest.raises(ValidationError):
        PacketItem(item_id="I-1", topic_id="T", information_need_en="x", information_need_ar="ي", document_name="d",
                   page=1, chunk_text="t", rank=1)


def _keys(obj, out=None):
    out = set() if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(k)
            _keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _keys(v, out)
    return out


def test_packet_leaks_no_run_model_rank_score_or_gold_identity(loaded, corpus, pool):
    runs = two_runs(loaded, corpus)
    packet = make_packet(pool, loaded, corpus, judge_id="SYN-J1", shuffle_seed=7)
    dumped = json.loads(packet.model_dump_json())
    assert _keys(dumped) <= set(PACKET_FIELDS) | set(ITEM_FIELDS)
    text = packet.model_dump_json()
    for m, records in runs:
        for secret in (m.run_id, m.query_config.config_id, m.model.name, m.model.revision, m.index.sha256):
            assert secret not in text
    for secret in ("SYN-POOL-1", "gold_pages", "gold_chunk_ids", "SYN-REVIEWER-GOLD-01", "run_chunk_ids",
                   "empty_result_run_ids", "eligible_for_final_gates"):
        assert secret not in text
    assert {i.item_id for i in packet.items} == {item_id_for(pool.pool_sha256, t, c) for t, c in pool.items()}
    assert all(i.item_id.startswith("I-") and "::" not in i.item_id for i in packet.items)


def test_packet_content_comes_from_dataset_and_corpus(loaded, corpus, pool):
    packet = make_packet(pool, loaded, corpus, judge_id="SYN-J1", shuffle_seed=7)
    lookup = {item_id_for(pool.pool_sha256, t, c): (t, c) for t, c in pool.items()}
    item = packet.items[0]
    topic_id, chunk_id = lookup[item.item_id]
    need = next(t for t in loaded.dataset.topics if t.topic_id == topic_id).information_need
    assert (item.information_need_en, item.information_need_ar) == (need.en, need.ar)
    assert (item.chunk_text, item.page) == (corpus.chunks[chunk_id].text, corpus.chunks[chunk_id].page)


def test_shuffle_is_recorded_reproducible_and_per_judge(loaded, corpus, pool):
    a1 = make_packet(pool, loaded, corpus, judge_id="SYN-J1", shuffle_seed=7)
    a2 = make_packet(pool, loaded, corpus, judge_id="SYN-J1", shuffle_seed=7)
    b = make_packet(pool, loaded, corpus, judge_id="SYN-J2", shuffle_seed=7)
    c = make_packet(pool, loaded, corpus, judge_id="SYN-J1", shuffle_seed=8)
    order = lambda p: [i.item_id for i in p.items]  # noqa: E731
    assert a1.shuffle_seed == 7 and order(a1) == order(a2) and a1.packet_sha256 == a2.packet_sha256
    assert order(a1) != order(b) and order(a1) != order(c)
    assert sorted(order(a1)) == sorted(order(b))
    pooled_order = [item_id_for(pool.pool_sha256, t, ch) for t, ch in pool.items()]
    assert order(a1) != pooled_order


def test_tampered_packet_is_rejected(loaded, corpus, pool):
    raw = json.loads(make_packet(pool, loaded, corpus, judge_id="SYN-J1", shuffle_seed=7).model_dump_json())
    raw["items"][0]["chunk_text"] = "edited"
    with pytest.raises(ValidationError, match="packet_sha256 mismatch"):
        JudgePacket.model_validate(raw)


def test_packet_items_must_be_pooled(loaded, corpus, pool):
    with pytest.raises(JudgingError):
        make_packet(pool, loaded, corpus, judge_id="SYN-J1", shuffle_seed=7, item_keys=[("SYN-T01", "nope")])


# ---- judgment sets --------------------------------------------------------------------------------------------
def test_grade_xor_cannot_judge():
    Judgment(item_id="I-1", grade=2)
    Judgment(item_id="I-1", cannot_judge=True)
    for kwargs in ({}, {"grade": 2, "cannot_judge": True}, {"grade": 4}):
        with pytest.raises(ValidationError):
            Judgment(item_id="I-1", **kwargs)


def test_judgment_set_must_cover_its_packet_exactly(loaded, corpus, pool):
    packet = make_packet(pool, loaded, corpus, judge_id="SYN-J1", shuffle_seed=7)
    full = judge(packet, pool, default_grade)
    assert judgment_set_problems(full, packet) == []
    partial = seal_judgment_set(packet, full.judgments[1:], T0)
    assert "missing 1" in judgment_set_problems(partial, packet)[0]
    doubled = seal_judgment_set(packet, full.judgments + full.judgments[:1], T0)
    assert any("more than once" in p for p in judgment_set_problems(doubled, packet))
    other = make_packet(pool, loaded, corpus, judge_id="SYN-J2", shuffle_seed=7)
    assert judgment_set_problems(full, other)


# ---- adjudication ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("g1,g2,expected", [(0, 0, False), (0, 1, False), (3, 2, False), (0, 2, True), (3, 0, True),
                                            (None, 2, True), (1, None, True)])
def test_adjudication_rule(g1, g2, expected):
    assert needs_adjudication(g1, g2) is expected


def _split_grades(gap_items):
    """J1 = base grade; J2 differs by 1 on some items and by 3 on `gap_items`."""
    def grade(judge_id, topic_id, chunk_id):
        base = default_grade(judge_id, topic_id, chunk_id)
        if judge_id != "SYN-J2":
            return base
        if (topic_id, chunk_id) in gap_items:
            return 3 if base == 0 else 0 if base == 3 else None  # gap >= 2, or cannot_judge
        return max(0, base - 1)
    return grade


def test_labels_agreement_lower_adjacent_and_adjudicated(loaded, corpus):
    runs = two_runs(loaded, corpus)
    gap = set(run_pipeline(loaded, corpus, runs, finalize=False).pool.items()[:3])
    p = run_pipeline(loaded, corpus, runs, grade_fn=_split_grades(gap), adjudicator_fn=lambda j, t, c: 2)
    by_key = {(l.topic_id, l.chunk_id): l for l in p.labels.labels}
    for key, label in by_key.items():
        g1, g2 = label.primary_grades
        if key in gap:
            assert label.rule is LabelRule.ADJUDICATED and label.final_grade == 2 and label.adjudicator_id == "SYN-J3"
        elif g1 == g2:
            assert label.rule is LabelRule.AGREEMENT and label.final_grade == g1
        else:
            assert label.rule is LabelRule.LOWER_OF_ADJACENT and label.final_grade == min(g1, g2)
    assert p.labels.agreement.n_adjudicated == 3
    adjudication_packet = p.packets[p.adjudication.packet_id]
    assert adjudication_packet.purpose is Purpose.ADJUDICATION and len(adjudication_packet.items) == 3


def test_missing_adjudication_blocks_freezing(loaded, corpus):
    runs = two_runs(loaded, corpus)
    p = run_pipeline(loaded, corpus, runs, finalize=False)
    gap = set(p.pool.items()[:2])
    p = run_pipeline(loaded, corpus, runs, grade_fn=_split_grades(gap), finalize=False)
    assert set(disputed_items(p.pool, p.packets, p.primary)) == gap
    with pytest.raises(IncompleteJudgingError) as exc:
        finalize_labels("SYN-L", T0, p.pool, loaded, p.packets, p.primary)
    assert set(exc.value.disputed) == gap


def test_adjudicator_rules(loaded, corpus):
    runs = two_runs(loaded, corpus)
    gap = set(run_pipeline(loaded, corpus, runs, finalize=False).pool.items()[:2])
    grade = _split_grades(gap)
    same_judge = run_pipeline(loaded, corpus, runs, grade_fn=grade, adjudicator_fn=lambda j, t, c: 1,
                              judges=("SYN-J1", "SYN-J2", "SYN-J1"), finalize=False)
    with pytest.raises(IncompleteJudgingError, match="must not be one of the primary judges"):
        finalize_labels("SYN-L", T0, same_judge.pool, loaded, same_judge.packets, same_judge.primary,
                        same_judge.adjudication)
    unresolved = run_pipeline(loaded, corpus, runs, grade_fn=grade, adjudicator_fn=lambda j, t, c: None,
                              finalize=False)
    with pytest.raises(IncompleteJudgingError, match="still have no grade"):
        finalize_labels("SYN-L", T0, unresolved.pool, loaded, unresolved.packets, unresolved.primary,
                        unresolved.adjudication)


def test_adjudication_packet_must_hold_exactly_the_disputed_items(loaded, corpus):
    runs = two_runs(loaded, corpus)
    gap = set(run_pipeline(loaded, corpus, runs, finalize=False).pool.items()[:2])
    p = run_pipeline(loaded, corpus, runs, grade_fn=_split_grades(gap), finalize=False)
    wide = make_packet(p.pool, loaded, corpus, judge_id="SYN-J3", shuffle_seed=7, purpose=Purpose.ADJUDICATION,
                       item_keys=p.pool.items()[:4])
    adjudication = judge(wide, p.pool, lambda j, t, c: 1)
    with pytest.raises(IncompleteJudgingError, match="exactly the disputed items"):
        finalize_labels("SYN-L", T0, p.pool, loaded, {**p.packets, wide.packet_id: wide}, p.primary, adjudication)


def test_primary_judges_must_differ_and_cover_the_pool(loaded, corpus):
    runs = two_runs(loaded, corpus)
    with pytest.raises(JudgingError, match="different people"):
        run_pipeline(loaded, corpus, runs, judges=("SYN-J1", "SYN-J1", "SYN-J3"), finalize=False)
    ok = run_pipeline(loaded, corpus, runs, finalize=False)
    with pytest.raises(JudgingError, match="no item is disputed"):
        finalize_labels("SYN-L", T0, ok.pool, loaded, ok.packets, ok.primary, ok.primary[0])


def test_label_set_is_frozen_and_self_verifying(loaded, corpus):
    p = run_pipeline(loaded, corpus, two_runs(loaded, corpus))
    raw = json.loads(p.labels.model_dump_json())
    assert FinalLabelSet.model_validate(raw).label_set_sha256 == p.labels.label_set_sha256
    raw["labels"][0]["final_grade"] = (raw["labels"][0]["final_grade"] + 1) % 4
    with pytest.raises(ValidationError):
        FinalLabelSet.model_validate(raw)
    assert p.labels.pool_sha256 == p.pool.pool_sha256
    assert set(p.labels.judgment_set_sha256s) == {js.judgment_set_sha256 for js in p.primary}


# ---- weighted kappa -------------------------------------------------------------------------------------------
PAIRS = [(0, 0), (0, 1), (1, 1), (2, 3), (3, 3), (3, 2)]


def test_weighted_kappa_hand_computed():
    # marginals A = [2,1,1,2], B = [1,2,1,2]; observed sum (i-j)^2 = 3, expected sum a_i b_j (i-j)^2 = 102
    # quadratic: 1 - (3/(9*6)) / (102/(9*36)) = 14/17 ; linear: observed |i-j| = 3, expected 48 -> 1 - 18/48
    assert weighted_kappa(PAIRS, "quadratic") == pytest.approx(14 / 17)
    assert weighted_kappa(PAIRS, "linear") == pytest.approx(30 / 48)


def test_weighted_kappa_edge_cases():
    assert weighted_kappa([(0, 0), (1, 1), (2, 2), (3, 3)]) == pytest.approx(1.0)
    assert weighted_kappa([(0, 3), (3, 0)]) == pytest.approx(-1.0)   # quadratic: maximal disagreement
    assert weighted_kappa([(2, 2), (2, 2)]) is None                  # no expected disagreement: undefined
    assert weighted_kappa([]) is None
    with pytest.raises(ValueError):
        weighted_kappa([(0, 4)])
    with pytest.raises(ValueError):
        weighted_kappa(PAIRS, "cubic")  # type: ignore[arg-type]


def test_label_set_kappa_excludes_cannot_judge(loaded, corpus):
    runs = two_runs(loaded, corpus)
    gap = set(run_pipeline(loaded, corpus, runs, finalize=False).pool.items()[:5])
    p = run_pipeline(loaded, corpus, runs, grade_fn=_split_grades(gap), adjudicator_fn=lambda j, t, c: 1)
    stats = p.labels.agreement
    g1, g2 = p.primary[0].grades(), p.primary[1].grades()
    pairs = [(g1[i], g2[i]) for i in g1 if g1[i] is not None and g2[i] is not None]
    assert stats.n_pairs_for_kappa == len(pairs) and stats.n_cannot_judge == stats.n_items - len(pairs)
    assert stats.kappa_quadratic == pytest.approx(weighted_kappa(pairs, "quadratic"))


# ---- agreement policy: quadratic primary (pilot threshold 0.60), linear secondary ------------------------------
def test_pilot_agreement_policy_constants():
    assert PILOT_KAPPA_THRESHOLD == 0.60
    assert pilot_agreement_status(0.60) is PilotAgreementStatus.MEETS_THRESHOLD
    assert pilot_agreement_status(0.5999) is PilotAgreementStatus.BELOW_THRESHOLD
    assert pilot_agreement_status(None) is PilotAgreementStatus.UNDEFINED


def test_label_set_reports_quadratic_primary_and_linear_secondary(loaded, corpus):
    p = run_pipeline(loaded, corpus, two_runs(loaded, corpus))
    stats = p.labels.agreement
    g1, g2 = p.primary[0].grades(), p.primary[1].grades()
    pairs = [(g1[i], g2[i]) for i in g1]
    assert stats.primary_measure == "quadratic_weighted_kappa"
    assert stats.kappa_quadratic == pytest.approx(weighted_kappa(pairs, "quadratic"))
    assert stats.kappa_linear == pytest.approx(weighted_kappa(pairs, "linear"))
    assert stats.pilot_threshold == 0.60 and stats.pilot_status is PilotAgreementStatus.MEETS_THRESHOLD


def test_pilot_status_follows_quadratic_not_linear():
    # Both raters use each grade twice; 6 adjacent disagreements out of 8.
    # quadratic: 1 - (6/(9*8)) / (4*40/(9*64)) = 0.7 ; linear: 1 - (6/(3*8)) / (4*20/(3*64)) = 0.4
    pairs = [(0, 1), (1, 0), (2, 3), (3, 2), (1, 2), (2, 1), (0, 0), (3, 3)]
    q, l = weighted_kappa(pairs, "quadratic"), weighted_kappa(pairs, "linear")
    assert q == pytest.approx(0.7) and l == pytest.approx(0.4)
    assert pilot_agreement_status(q) is PilotAgreementStatus.MEETS_THRESHOLD   # linear alone would say "below"
    assert pilot_agreement_status(l) is PilotAgreementStatus.BELOW_THRESHOLD


def test_agreement_stats_reject_policy_drift():
    base = dict(n_items=4, n_pairs_for_kappa=4, n_cannot_judge=0, n_adjudicated=0, kappa_quadratic=0.5,
                kappa_linear=0.7, pilot_threshold=0.60, pilot_status="below_threshold")
    AgreementStats(**base)
    with pytest.raises(ValidationError, match="fixed at"):
        AgreementStats(**{**base, "pilot_threshold": 0.4})
    with pytest.raises(ValidationError, match="quadratic"):
        AgreementStats(**{**base, "pilot_status": "meets_threshold"})   # linear 0.7 must not decide
    with pytest.raises(ValidationError):
        AgreementStats(**{**base, "primary_measure": "linear_weighted_kappa"})


def test_lower_grade_rule_for_adjacent_grades_is_retained(loaded, corpus):
    runs = two_runs(loaded, corpus)
    p = run_pipeline(loaded, corpus, runs, grade_fn=lambda j, t, c: 2 if j == "SYN-J1" else 3)
    assert {(l.rule, l.final_grade) for l in p.labels.labels} == {(LabelRule.LOWER_OF_ADJACENT, 2)}
