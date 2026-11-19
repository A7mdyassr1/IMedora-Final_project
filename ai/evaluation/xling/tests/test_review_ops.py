"""Stage 8.3 reviewer operations: interruption, recovery, replay, concurrency, alias conflicts, privacy, merging.
Everything runs in temporary directories with SYNTHETIC reviewers (TST-xx); nothing here is a real review."""
import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path

import pytest

from ai.evaluation.xling import review_ops, review_workflow
from ai.evaluation.xling.artifacts import ArtifactWriteError
from ai.evaluation.xling.review_ops import (
    WorkspaceError, head, import_into_workspace, init_workspace, merge_packets, status_change_into_workspace,
    verify_workspace, workspace_status,
)
from ai.evaluation.xling.review_workflow import ReviewWorkflowError, contains_direct_identifier
from ai.evaluation.xling.tests.test_review_workflow import (  # noqa: F401  (v1 is a fixture)
    EXPORTED, IMPORTED, approve_row, export, fill, gold_row, read_rows, v1, validate_row, write_rows,
)

T0 = datetime(2026, 11, 30, tzinfo=timezone.utc)
P104 = ("P01", "manuals-anesthesia-machine-anesthesia", 104)


def at(day, hour=8):
    return datetime(2026, 12, day, hour, tzinfo=timezone.utc)


@pytest.fixture
def ws(v1, tmp_path):
    return init_workspace(tmp_path / "ws", v1, T0)


def snapshot(root: Path):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def assert_prior_files_untouched(before, after):
    assert {k: after.get(k) for k in before} == before                   # nothing modified or deleted


def gold_packet(loaded, tmp_path, name, packet_id, alias="TST-04"):
    packet = export(loaded, tmp_path, packet_id=packet_id, name=name)
    gold_row(packet, *P104, alias)
    return packet


# --- interrupted export ------------------------------------------------------------------------------------------------
def test_interrupted_export_leaves_a_visibly_incomplete_packet(v1, corpus, ws, tmp_path, monkeypatch):
    order = []
    real = review_workflow.write_new_bytes

    def crash_on_manifest(path, data):
        order.append(Path(path).name)
        if Path(path).name == "export_manifest.json":
            raise OSError("simulated crash during export")
        return real(path, data)

    monkeypatch.setattr(review_workflow, "write_new_bytes", crash_on_manifest)
    with pytest.raises(OSError):
        export(v1, tmp_path, name="partial")
    monkeypatch.undo()
    assert order[-1] == "export_manifest.json" and not (tmp_path / "partial" / "export_manifest.json").exists()
    before = snapshot(tmp_path / "partial")
    with pytest.raises(WorkspaceError, match="re-export"):
        import_into_workspace(ws, corpus, tmp_path / "partial", "V-1", IMPORTED)
    assert snapshot(tmp_path / "partial") == before
    with pytest.raises(ArtifactWriteError):
        export(v1, tmp_path, name="partial")                            # never overwritten
    import_into_workspace(ws, corpus, gold_packet(v1, tmp_path, "fresh", "PKT-02"), "V-1", IMPORTED)
    assert workspace_status(ws)["head_version"] == "V-1"


# --- interrupted import and partial artifacts ------------------------------------------------------------------------
def test_interrupted_import_before_the_seal_is_incomplete_and_recoverable(v1, corpus, ws, tmp_path, monkeypatch):
    packet = gold_packet(v1, tmp_path, "p1", "PKT-01")
    monkeypatch.setattr(review_ops, "_seal", lambda *a, **k: (_ for _ in ()).throw(OSError("simulated crash")))
    with pytest.raises(OSError):
        import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    monkeypatch.undo()
    status = workspace_status(ws)
    assert status["incomplete_versions"] == ["V-1"] and status["head_version"] == "BASE"
    before = snapshot(ws)
    import_into_workspace(ws, corpus, packet, "V-2", IMPORTED)            # retry with a NEW version id
    assert_prior_files_untouched(before, snapshot(ws))
    status = workspace_status(ws)
    assert status["head_version"] == "V-2" and status["incomplete_versions"] == ["V-1"]
    assert status["integrity_problems"] == []


def test_crash_between_seal_and_claim_leaves_an_orphan(v1, corpus, ws, tmp_path, monkeypatch):
    packet = gold_packet(v1, tmp_path, "p1", "PKT-01")
    monkeypatch.setattr(review_ops, "_claim", lambda *a, **k: (_ for _ in ()).throw(OSError("simulated crash")))
    with pytest.raises(OSError):
        import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    monkeypatch.undo()
    assert workspace_status(ws)["orphan_versions"] == ["V-1"]
    import_into_workspace(ws, corpus, packet, "V-2", IMPORTED)
    assert workspace_status(ws)["head_version"] == "V-2" and head(ws, corpus).sha256 != v1.sha256


def test_partially_written_version_dir_blocks_reuse_of_its_id_only(v1, corpus, ws, tmp_path):
    (ws / "versions" / "V-1").mkdir()
    (ws / "versions" / "V-1" / "dataset.json").write_bytes(b'{"truncated": ')
    packet = gold_packet(v1, tmp_path, "p1", "PKT-01")
    with pytest.raises(ArtifactWriteError, match="never reused"):
        import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    import_into_workspace(ws, corpus, packet, "V-2", IMPORTED)
    status = workspace_status(ws)
    assert status["incomplete_versions"] == ["V-1"] and status["head_version"] == "V-2"
    assert (ws / "versions" / "V-1" / "dataset.json").read_bytes() == b'{"truncated": '


# --- replay and concurrency ------------------------------------------------------------------------------------------
def test_a_consumed_packet_can_never_be_imported_again(v1, corpus, ws, tmp_path):
    packet = gold_packet(v1, tmp_path, "p1", "PKT-01")
    import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    with pytest.raises(WorkspaceError, match="already consumed by version V-1"):
        import_into_workspace(ws, corpus, packet, "V-2", IMPORTED)
    assert workspace_status(ws)["chain"][-1]["version_id"] == "V-1"


def test_a_packet_from_an_older_version_is_stale(v1, corpus, ws, tmp_path):
    a, b = gold_packet(v1, tmp_path, "pa", "PKT-A"), gold_packet(v1, tmp_path, "pb", "PKT-B", alias="TST-05")
    import_into_workspace(ws, corpus, a, "V-1", IMPORTED)
    with pytest.raises(ReviewWorkflowError, match="different dataset version"):
        import_into_workspace(ws, corpus, b, "V-2", IMPORTED)


def test_concurrent_imports_against_the_same_parent_never_fork(v1, corpus, ws, tmp_path):
    packets = [gold_packet(v1, tmp_path, f"p{i}", f"PKT-{i}", alias=f"TST-1{i}") for i in range(2)]
    barrier, outcomes = threading.Barrier(2), {}
    real_claim = review_ops._claim

    def synchronised_claim(*args, **kwargs):
        barrier.wait(timeout=30)                                          # both attempts reach the claim together
        return real_claim(*args, **kwargs)

    review_ops._claim = synchronised_claim
    try:
        def run(i):
            try:
                import_into_workspace(ws, corpus, packets[i], f"V-{i}", IMPORTED)
                outcomes[i] = "ok"
            except WorkspaceError as exc:
                outcomes[i] = str(exc)
        threads = [threading.Thread(target=run, args=(i,)) for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
    finally:
        review_ops._claim = real_claim
    assert sorted(o == "ok" for o in outcomes.values()) == [False, True]
    loser = next(o for o in outcomes.values() if o != "ok")
    assert "already recorded" in loser and "NOT applied" in loser
    status = workspace_status(ws)
    assert len(status["chain"]) == 2 and len(status["orphan_versions"]) == 1 and status["integrity_problems"] == []


# --- manifests and lineage -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("damage,message", [
    (lambda m: m.unlink(), "re-export"),
    (lambda m: m.write_text("{not json", encoding="utf-8"), "re-export"),
    (lambda m: m.write_text(m.read_text(encoding="utf-8").replace('"kind": "validation"', '"kind": "approval"'),
                            encoding="utf-8"), "manifest hash mismatch"),
])
def test_missing_or_corrupted_manifests_are_refused(v1, corpus, ws, tmp_path, damage, message):
    packet = gold_packet(v1, tmp_path, "p1", "PKT-01")
    damage(packet / "export_manifest.json")
    before = snapshot(ws)
    with pytest.raises(ReviewWorkflowError, match=message):
        import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    assert snapshot(ws) == before                                         # nothing written at all


def test_tampered_history_and_lineage_mismatch_are_detected(v1, corpus, ws, tmp_path):
    import_into_workspace(ws, corpus, gold_packet(v1, tmp_path, "p1", "PKT-01"), "V-1", IMPORTED)
    assert verify_workspace(ws) == []
    stored = ws / "versions" / "V-1" / "dataset.json"
    obj = json.loads(stored.read_bytes())
    obj["lineage"][-1]["parent_sha256"] = "f" * 64
    stored.write_bytes(json.dumps(obj).encode("utf-8"))                   # simulated tampering of a stored version
    assert any("seal missing or files changed" in p for p in verify_workspace(ws))
    with pytest.raises(WorkspaceError, match="not intact"):
        head(ws, corpus)


def test_lineage_mismatch_is_reported_even_with_a_valid_seal(v1, corpus, ws, tmp_path):
    vdir, _ = import_into_workspace(ws, corpus, gold_packet(v1, tmp_path, "p1", "PKT-01"), "V-1", IMPORTED)
    obj = json.loads((vdir / "dataset.json").read_bytes())
    obj["lineage"][-1]["parent_sha256"] = "e" * 64                       # names a version that is not its parent
    forged = ws / "versions" / "V-FORGED"
    forged.mkdir()
    data = json.dumps(obj).encode("utf-8")
    (forged / "dataset.json").write_bytes(data)
    (forged / "import_record.json").write_bytes((vdir / "import_record.json").read_bytes())
    review_ops._seal(forged, "V-FORGED", ["dataset.json", "import_record.json"])   # a VALID seal
    v1_sha = json.loads((ws / "ledger" / "children" / f"{v1.sha256}.json").read_bytes())["child_sha256"]
    (ws / "ledger" / "children" / f"{v1_sha}.json").write_text(json.dumps({
        "version_id": "V-FORGED", "kind": "review_import", "parent_sha256": v1_sha,
        "child_sha256": hashlib.sha256(data).hexdigest(), "packet_manifest_sha256": None, "at": "2026-12-06T00:00:00Z"}),
        encoding="utf-8")
    problems = verify_workspace(ws)
    assert any("lineage does not name the previous version" in p for p in problems)
    assert any("import record does not match the ledger" in p for p in problems)


# --- reviewer identity: alias conflicts and privacy -------------------------------------------------------------------
def test_an_alias_cannot_change_its_self_declared_native_status(v1, corpus, ws, tmp_path):
    packet = export(v1, tmp_path, name="p1")
    validate_row(packet, "P01-AR", "TST-02")                              # TST-02: native Arabic
    validate_row(packet, "P01-EN", "TST-02", native="no")                 # same alias, now "not native"
    with pytest.raises(ReviewWorkflowError, match="alias conflict"):
        import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    packet = export(v1, tmp_path, name="p2")
    validate_row(packet, "P01-AR", "TST-02")
    validate_row(packet, "P01-MIX", "TST-03")
    import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    apr = export(head(ws, corpus), tmp_path, "approval", "PKT-A", "apr")
    approve_row(apr, "P01-MIX", 1, "TST-02", native="no", at="2026-12-06T09:00:00Z")
    with pytest.raises(ReviewWorkflowError, match="alias conflict"):
        import_into_workspace(ws, corpus, apr, "V-2", at(7))


SENSITIVE = ["Ahmed Yasser", "reviewer.one@hospital.example", "+966 55 123 4567", "Dr. Samira", "الدكتور أحمد"]


@pytest.mark.parametrize("cells", [
    {"validator_alias": "Ahmed Yasser"},
    {"validator_alias": "reviewer.one@hospital.example"},
    {"rationale": "Checked p104 with reviewer.one@hospital.example who agreed it is fine for engineers."},
    {"rationale": "Checked p104 table; call +966 55 123 4567 for questions about this leakage test row."},
    {"biomedical_role": "biomedical engineer, assistant of Dr. Samira"},
    {"biomedical_role": "مهندس طبي مع الدكتور أحمد"},
])
def test_direct_identifiers_are_refused_and_never_echoed(v1, corpus, ws, tmp_path, cells):
    packet = export(v1, tmp_path, name="p1")
    validate_row(packet, "P01-AR", cells.pop("validator_alias", "TST-02"), **cells)
    with pytest.raises(ReviewWorkflowError) as err:
        import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    message = str(err.value)
    assert "withheld" in message
    assert not any(s in message for s in SENSITIVE)
    written = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in ws.rglob("*") if p.is_file())
    assert not any(s in written for s in SENSITIVE)                       # nothing reached the workspace


def test_identifier_screen_does_not_flag_technical_content():
    for text in ("10 mmHg (1.3 kPa)", "MX400/450/500/550", "2026-12-02T09:00:00Z", "IPM completion rate above 90%",
                 "manuals-anesthesia-machine-anesthesia p104", "Instructions for Use 453665138101",
                 "Drager Perseus A500"):
        assert not contains_direct_identifier(text), text


# --- gold and negative decisions -------------------------------------------------------------------------------------
def test_duplicate_gold_decisions_are_refused_but_a_new_decision_supersedes(v1, corpus, ws, tmp_path):
    import_into_workspace(ws, corpus, gold_packet(v1, tmp_path, "p1", "PKT-01"), "V-1", IMPORTED)
    again = export(head(ws, corpus), tmp_path, packet_id="PKT-02", name="p2")
    gold_row(again, *P104, "TST-04", at="2026-12-05T09:00:00Z")           # same reviewer, same decision
    with pytest.raises(ReviewWorkflowError, match="duplicate gold decision"):
        import_into_workspace(ws, corpus, again, "V-2", at(6))
    other = export(head(ws, corpus), tmp_path, packet_id="PKT-03", name="p3")
    gold_row(other, *P104, "TST-08", decision="rejected", at="2026-12-05T09:00:00Z")
    import_into_workspace(ws, corpus, other, "V-2", at(6))
    approvals = head(ws, corpus).dataset.topics[0].gold_page_approvals
    assert [(a.reviewer_id, a.status.value) for a in approvals] == [("TST-04", "approved"), ("TST-08", "rejected")]


def test_deferred_negative_decisions_stay_visible_and_unapplied(v1, corpus, ws, tmp_path):
    packet = export(v1, tmp_path, name="p1")
    fill(packet, "negative_decisions.csv", "NEG-N01", reviewer_alias="TST-07", decision="reclassify",
         rationale="An infusion pump section might exist in a future corpus; flag for coordinator review.",
         decided_at="2026-12-02T11:00:00Z")
    import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    import_into_workspace(ws, corpus, gold_packet(head(ws, corpus), tmp_path, "p2", "PKT-02"), "V-2", at(6))
    deferred = workspace_status(ws)["deferred_decisions"]
    assert len(deferred) == 1 and deferred[0]["version_id"] == "V-1" and "NOT applied" in deferred[0]["decision"]
    current = head(ws, corpus)
    n01 = next(t for t in current.dataset.topics if t.topic_id == "N01")
    assert n01.negative.negative_class.value == "out_of_scope_device" and not n01.review.gold_reviewer_ids
    nxt = export(current, tmp_path, packet_id="PKT-03", name="p3")
    assert "NEG-N01" in json.loads((nxt / "export_manifest.json").read_text(encoding="utf-8"))[
        "files"]["negative_decisions.csv"]["rows"]                      # still offered: not decided


# --- status changes ------------------------------------------------------------------------------------------------
def test_status_change_cannot_approve_an_unreviewed_topic(v1, corpus, ws, tmp_path):
    before = snapshot(ws)
    with pytest.raises(ReviewWorkflowError, match="approval rule is not met"):
        status_change_into_workspace(ws, corpus, "P01", "approved", "TST-09", "V-1", IMPORTED)
    assert snapshot(ws) == before
    status_change_into_workspace(ws, corpus, "P01", "in_review", "TST-09", "V-1", IMPORTED)
    assert workspace_status(ws)["chain"][-1]["kind"] == "status_change"
    assert head(ws, corpus).dataset.topics[0].status.value == "in_review"


# --- merging parallel blind copies -------------------------------------------------------------------------------------
def _copies(loaded, tmp_path, n):
    blank = export(loaded, tmp_path, "approval", "PKT-A", "blank")
    copies = []
    for i in range(n):
        d = tmp_path / f"copy-of-Ahmed-{i}"                               # folder names may contain real names
        d.mkdir()
        for f in blank.iterdir():
            (d / f.name).write_bytes(f.read_bytes())
        copies.append(d)
    return copies


def _validated_ws(v1, corpus, ws, tmp_path):
    packet = export(v1, tmp_path, name="val")
    validate_row(packet, "P01-EN", "TST-01", native="no")
    validate_row(packet, "P01-AR", "TST-02")
    validate_row(packet, "P01-MIX", "TST-03")
    import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    return head(ws, corpus)


def test_parallel_copies_merge_and_import(v1, corpus, ws, tmp_path):
    loaded = _validated_ws(v1, corpus, ws, tmp_path)
    a, b = _copies(loaded, tmp_path, 2)
    approve_row(a, "P01-AR", 1, "TST-05", at="2026-12-06T09:00:00Z")
    approve_row(b, "P01-AR", 2, "TST-06", at="2026-12-06T10:00:00Z")
    merged = merge_packets([a, b], tmp_path / "merged")
    record = json.loads((merged / "MERGE_RECORD.json").read_text(encoding="utf-8"))
    assert record["rows_by_copy"] == {"APR-P01-AR-R1": 1, "APR-P01-AR-R2": 2}
    assert "Ahmed" not in (merged / "MERGE_RECORD.json").read_text(encoding="utf-8")
    vdir, result = import_into_workspace(ws, corpus, merged, "V-2", at(7))
    assert result.record["merge_record_sha256"] and (vdir / "packet" / "MERGE_RECORD.json").exists()
    assert {r.reviewer_id for r in head(ws, corpus).dataset.topics[0].review.AR} == {"TST-05", "TST-06"}


def test_merge_refuses_conflicting_or_tampered_copies(v1, corpus, ws, tmp_path):
    loaded = _validated_ws(v1, corpus, ws, tmp_path)
    a, b = _copies(loaded, tmp_path, 2)
    approve_row(a, "P01-AR", 1, "TST-05", at="2026-12-06T09:00:00Z")
    approve_row(b, "P01-AR", 1, "TST-06", at="2026-12-06T10:00:00Z")
    with pytest.raises(WorkspaceError, match="filled in copies #1, #2"):
        merge_packets([a, b], tmp_path / "m1")
    assert not (tmp_path / "m1").exists()
    approve_row(b, "P01-AR", 1, "", at="")                                # B clears its row ...
    fill(b, "query_approval.csv", "APR-P01-AR-R1", decision="", equivalent_to_en="", natural="", native_arabic="",
         biomedical_role="", note="")
    header, rows = read_rows(b / "query_approval.csv")
    rows[0][header.index("query_text")] = "tampered text"                 # ... but tampers a fixed cell
    write_rows(b / "query_approval.csv", header, rows)
    with pytest.raises(WorkspaceError, match="tampered"):
        merge_packets([a, b], tmp_path / "m2")


def test_a_rejected_draft_can_be_validated_in_a_later_round(v1, corpus, ws, tmp_path):
    from ai.evaluation.xling.readiness import dataset_readiness
    packet = export(v1, tmp_path, name="r1")
    validate_row(packet, "P01-EN", "TST-08", native="no", decision="reject",
                 rationale="Draft wording is ambiguous about which test is meant; rewrite needed.")
    import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    blocked = dataset_readiness(head(ws, corpus))["missing_human_decisions"]["P01"]
    assert "EN: outstanding revise/reject from TST-08" in blocked
    second = export(head(ws, corpus), tmp_path, packet_id="PKT-02", name="r2")
    validate_row(second, "P01-EN", "TST-01", native="no", validated_at="2026-12-05T09:00:00Z",
                 final_text="Perseus A500: when must the automatic leakage test be run, and how long does it take?")
    import_into_workspace(ws, corpus, second, "V-2", at(6))
    r = dataset_readiness(head(ws, corpus))
    assert not any("outstanding" in n for n in r["missing_human_decisions"]["P01"])
    assert r["stale_reviews_ignored"] == {"P01": {"EN": ["TST-08"]}}       # the rejection stays visible
