"""Stage 6.2: judge packet export / import. Simulated judges fill the exported templates (SYNTHETIC grades)."""
import json
from datetime import timedelta

import pytest

from ai.evaluation.xling.artifacts import ArtifactWriteError
from ai.evaluation.xling.constants import AI_PACKAGE_DIR
from ai.evaluation.xling.judge_io import (
    JudgeIOError, export_adjudication_round, export_primary_round, finalize_from_ledger, import_submission,
    read_accepted, read_export,
)
from ai.evaluation.xling.judging import (
    IncompleteJudgingError, ITEM_FIELDS, PACKET_FIELDS, Purpose, finalize_labels, item_id_for, make_packet,
)
from ai.evaluation.xling.pooling import build_pool
from ai.evaluation.xling.tests.builders import T0, default_grade, two_runs

EXPORTED_AT = T0 + timedelta(hours=1)
SUBMITTED_AT = "2026-11-19T05:00:00Z"


@pytest.fixture
def pool(loaded, corpus):
    return build_pool("SYN-POOL-IO", T0, loaded, corpus, two_runs(loaded, corpus))


@pytest.fixture
def root(tmp_path):
    return tmp_path / "judging"


def _export(root, pool, loaded, corpus, export_id="R1", aliases=("J-01", "J-02")):
    return export_primary_round(root, export_id, pool, loaded, corpus, judge_aliases=aliases, shuffle_seed=7,
                                created_at=EXPORTED_AT)


def _fill(root, pool, export_id, packet_id, grade_fn, out, **overrides):
    """A judge fills in the exported template and returns it as a file."""
    template = json.loads((root / "rounds" / export_id / "templates" / f"{packet_id}.json").read_text("utf-8"))
    template.pop("instructions")
    lookup = {item_id_for(pool.pool_sha256, t, c): (t, c) for t, c in pool.items()}
    for j in template["judgments"]:
        grade = grade_fn(template["judge_alias"], *lookup[j["item_id"]])
        j.update(grade=grade, cannot_judge=grade is None)
    template["submitted_at"] = SUBMITTED_AT
    template.update(overrides)
    out.write_text(json.dumps(template, ensure_ascii=False), encoding="utf-8")
    return out


def _import_both(root, pool, tmp_path, grade_fn=default_grade, export_id="R1"):
    manifest, packets = read_export(root, export_id)
    for pid in sorted(packets):
        import_submission(root, _fill(root, pool, export_id, pid, grade_fn, tmp_path / f"{pid}.json"))
    return manifest, packets


# ---- export ---------------------------------------------------------------------------------------------------
def test_export_writes_blind_pseudonymous_packets_and_templates(root, pool, loaded, corpus):
    manifest = _export(root, pool, loaded, corpus)
    m, packets = read_export(root, "R1")
    assert m == manifest and m.round is Purpose.PRIMARY and {p.judge_alias for p in m.packets} == {"J-01", "J-02"}
    for pid, packet in packets.items():
        assert packet == make_packet(pool, loaded, corpus, judge_id=packet.judge_id, shuffle_seed=7, packet_id=pid)
        assert tuple(json.loads(packet.model_dump_json())) == PACKET_FIELDS
        assert all(tuple(i.model_dump()) == ITEM_FIELDS for i in packet.items)
        other = ({"J-01", "J-02"} - {packet.judge_id}).pop()
        raw = (root / "rounds" / "R1" / "packets" / f"{pid}.json").read_text("utf-8")
        assert other not in raw and "R-A1" not in raw and "SYNTHETIC-model" not in raw
        template = json.loads((root / "rounds" / "R1" / "templates" / f"{pid}.json").read_text("utf-8"))
        assert all(j["grade"] is None for j in template["judgments"]) and template["packet_sha256"] == packet.packet_sha256


@pytest.mark.parametrize("aliases", [("J-01", "J-01"), ("alice@example.org", "J-02"), ("Dr Smith", "J-02"),
                                     ("J-", "J-02"), ("J-01",)])
def test_aliases_must_be_two_distinct_pseudonyms(root, pool, loaded, corpus, aliases):
    with pytest.raises(JudgeIOError):
        _export(root, pool, loaded, corpus, aliases=aliases)


def test_export_is_write_once_and_never_inside_ai(root, pool, loaded, corpus):
    _export(root, pool, loaded, corpus)
    with pytest.raises(ArtifactWriteError, match="never reused"):
        _export(root, pool, loaded, corpus)
    with pytest.raises(ArtifactWriteError, match="inside the ai/ package tree"):
        _export(AI_PACKAGE_DIR / "evaluation" / "judging-tmp", pool, loaded, corpus)
    assert not (AI_PACKAGE_DIR / "evaluation" / "judging-tmp").exists()


def test_export_is_deterministic(tmp_path, pool, loaded, corpus):
    a = _export(tmp_path / "a", pool, loaded, corpus)
    b = _export(tmp_path / "b", pool, loaded, corpus)
    assert a == b
    for p in a.packets:
        assert (tmp_path / "a" / "rounds" / "R1" / "packets" / f"{p.packet_id}.json").read_bytes() == \
            (tmp_path / "b" / "rounds" / "R1" / "packets" / f"{p.packet_id}.json").read_bytes()


# ---- import -------------------------------------------------------------------------------------------------
def test_import_accepts_and_seals_once(root, pool, loaded, corpus, tmp_path):
    _export(root, pool, loaded, corpus)
    pid = "R1-J-01"
    sub = _fill(root, pool, "R1", pid, default_grade, tmp_path / "s.json")
    accepted = import_submission(root, sub)
    assert accepted.path.name == f"{pid}.json" and read_accepted(root, pid) == accepted.judgment_set
    before = accepted.path.read_bytes()
    with pytest.raises(JudgeIOError, match="already accepted"):
        import_submission(root, sub)
    changed = _fill(root, pool, "R1", pid, lambda *a: 0, tmp_path / "s2.json")
    with pytest.raises(JudgeIOError, match="never overwritten"):
        import_submission(root, changed)
    assert accepted.path.read_bytes() == before


def _edit(path, fn):
    raw = json.loads(path.read_text("utf-8"))
    fn(raw)
    path.write_text(json.dumps(raw), encoding="utf-8")
    return path


@pytest.mark.parametrize("mutate,match", [
    (lambda r: r.update(packet_sha256="0" * 64), "different version of the packet"),
    (lambda r: r.update(judge_alias="J-02"), "different judge alias"),
    (lambda r: r.update(submitted_at="2026-11-18T00:00:00Z"), "predates the export"),
    (lambda r: r["judgments"].pop(), "missing 1"),
    (lambda r: r["judgments"].append(dict(r["judgments"][0])), "more than once"),
    (lambda r: r["judgments"].__setitem__(0, {**r["judgments"][0], "item_id": "I-unknown"}), "unknown 1"),
    (lambda r: r["judgments"][0].update(grade=5), "not a valid judgment submission"),
    (lambda r: r["judgments"][0].update(grade=2, cannot_judge=True), "exactly one of grade or cannot_judge"),
    (lambda r: r.update(instructions="left in"), "not a valid judgment submission"),
    (lambda r: r.update(export_id="R9"), "missing or incomplete"),
    (lambda r: r.update(packet_id="R1-J-99"), "not part of export"),
])
def test_bad_submissions_are_rejected(root, pool, loaded, corpus, tmp_path, mutate, match):
    _export(root, pool, loaded, corpus)
    sub = _edit(_fill(root, pool, "R1", "R1-J-01", default_grade, tmp_path / "s.json"), mutate)
    with pytest.raises(JudgeIOError, match=match):
        import_submission(root, sub)
    assert read_accepted(root, "R1-J-01") is None


def test_malformed_json_is_rejected(root, pool, loaded, corpus, tmp_path):
    _export(root, pool, loaded, corpus)
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(JudgeIOError, match="not a valid judgment submission"):
        import_submission(root, bad)


def test_tampered_or_incomplete_rounds_are_rejected(root, pool, loaded, corpus, tmp_path):
    _export(root, pool, loaded, corpus)
    sub = _fill(root, pool, "R1", "R1-J-01", default_grade, tmp_path / "s.json")
    packet_file = root / "rounds" / "R1" / "packets" / "R1-J-01.json"
    original = packet_file.read_bytes()
    _edit(packet_file, lambda r: r["items"][0].update(chunk_text="edited"))
    with pytest.raises(JudgeIOError, match="invalid or tampered"):
        import_submission(root, sub)
    packet_file.write_bytes(original)
    manifest_file = root / "rounds" / "R1" / "export_manifest.json"
    _edit(manifest_file, lambda r: r.update(shuffle_seed=8))
    with pytest.raises(JudgeIOError, match="invalid or tampered"):
        import_submission(root, sub)
    manifest_file.unlink()
    with pytest.raises(JudgeIOError, match="missing or incomplete"):
        import_submission(root, sub)


# ---- adjudication and finalisation ----------------------------------------------------------------------------
def _split(gap_items):
    def grade(alias, topic_id, chunk_id):
        base = default_grade(alias, topic_id, chunk_id)
        if alias != "J-02":
            return base
        if (topic_id, chunk_id) in gap_items:
            return 3 if base == 0 else 0 if base == 3 else None
        return max(0, base - 1)
    return grade


def test_adjudication_round_and_finalisation_match_direct_finalize(root, pool, loaded, corpus, tmp_path):
    gap = set(pool.items()[:3])
    _export(root, pool, loaded, corpus)
    manifest, packets = read_export(root, "R1")
    import_submission(root, _fill(root, pool, "R1", "R1-J-01", _split(gap), tmp_path / "a.json"))
    with pytest.raises(JudgeIOError, match="not yet accepted"):
        export_adjudication_round(root, "R1-ADJ", "R1", pool, loaded, corpus, adjudicator_alias="J-03",
                                  shuffle_seed=7, created_at=EXPORTED_AT)
    import_submission(root, _fill(root, pool, "R1", "R1-J-02", _split(gap), tmp_path / "b.json"))
    with pytest.raises(JudgeIOError, match="must not be one of the primary judges"):
        export_adjudication_round(root, "R1-ADJ", "R1", pool, loaded, corpus, adjudicator_alias="J-01",
                                  shuffle_seed=7, created_at=EXPORTED_AT)
    adj = export_adjudication_round(root, "R1-ADJ", "R1", pool, loaded, corpus, adjudicator_alias="J-03",
                                    shuffle_seed=7, created_at=EXPORTED_AT)
    (adj_packet_meta,) = adj.packets
    assert adj.round is Purpose.ADJUDICATION and adj_packet_meta.item_count == 3
    with pytest.raises(IncompleteJudgingError, match="no accepted adjudication"):
        finalize_from_ledger(root, "SYN-LABELS", T0 + timedelta(hours=6), pool, loaded, "R1", "R1-ADJ")
    import_submission(root, _fill(root, pool, "R1-ADJ", adj_packet_meta.packet_id, lambda *a: 2,
                                  tmp_path / "c.json"))
    labels = finalize_from_ledger(root, "SYN-LABELS", T0 + timedelta(hours=6), pool, loaded, "R1", "R1-ADJ")
    _, adj_packets = read_export(root, "R1-ADJ")
    direct = finalize_labels("SYN-LABELS", T0 + timedelta(hours=6), pool, loaded, {**packets, **adj_packets},
                             [read_accepted(root, p) for p in sorted(packets)],
                             read_accepted(root, adj_packet_meta.packet_id))
    assert labels == direct and labels.agreement.n_adjudicated == 3
    with pytest.raises(ArtifactWriteError):
        finalize_from_ledger(root, "SYN-LABELS", T0 + timedelta(hours=6), pool, loaded, "R1", "R1-ADJ")


def test_no_disputes_needs_no_adjudication(root, pool, loaded, corpus, tmp_path):
    _export(root, pool, loaded, corpus)
    _import_both(root, pool, tmp_path)
    assert export_adjudication_round(root, "R1-ADJ", "R1", pool, loaded, corpus, adjudicator_alias="J-03",
                                     shuffle_seed=7, created_at=EXPORTED_AT) is None
    labels = finalize_from_ledger(root, "SYN-LABELS", T0 + timedelta(hours=6), pool, loaded, "R1")
    assert labels.agreement.n_adjudicated == 0 and len(labels.labels) == len(pool.items())


def test_finalisation_requires_every_primary_set(root, pool, loaded, corpus, tmp_path):
    _export(root, pool, loaded, corpus)
    import_submission(root, _fill(root, pool, "R1", "R1-J-01", default_grade, tmp_path / "a.json"))
    with pytest.raises(IncompleteJudgingError, match="no accepted judgment set for R1-J-02"):
        finalize_from_ledger(root, "SYN-LABELS", T0 + timedelta(hours=6), pool, loaded, "R1")
