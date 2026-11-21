"""Stage 8.4: end-to-end DRY RUN of the controlled pilot (topic P18) through the real CLI, one OS process per command.

SYNTHETIC AND TEST-ONLY: every reviewer is a TST-4x fixture alias, every decision is written by this test into copies
under pytest's temporary directory, and the workspace is discarded with it. Nothing here is a human review, nothing
touches the committed dataset, and the result is NOT evaluation data. P18 stays in the `pilot` split, so even the
dry-run "approved" topic can never be final-gate eligible.

Lifecycle: integrity -> workspace -> validation export -> 3 blind copies -> merge -> refused merges / imports
(conflict, independence) -> import -> replay and stale refusals -> approval export -> 2 blind copies -> refused
independence violation -> merge -> import -> refused reviewer-as-coordinator -> status changes -> G0 binding ->
readiness -> history and traceability.
Run with `-s` to print the stage log.
"""
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from ai.evaluation.xling.dataset import load_dataset
from ai.evaluation.xling.pooling import GoldPageState, gold_page_provenance, run_link_problems
from ai.evaluation.xling.review_ops import head
from ai.evaluation.xling.tests.builders import manifest
from ai.evaluation.xling.tests.test_review_workflow import V0, V1, approve_row, fill, validate_row

REPO = Path(__file__).resolve().parents[4]
DATASET, PROVENANCE = V1 / "dataset.json", V0 / "provenance.json"
DOC, PAGE = "sops-medical-equipment-maintenance-programme-overview", 36
EVIDENCE = f"{DOC} p{PAGE}"
GOLD_ROW = f"GOLD-P18-{DOC}-p{PAGE}"
WHY = "Checked section 5.4.1 on page 36: completion rate goal above 90 percent, highest priority over 95 percent."
AR_EDITED = "ما النسبة المستهدفة لمعدل إنجاز الصيانة الوقائية المجدولة؟ وهل لازم تكون أعلى للأجهزة اللي أولويتها عالية؟"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Cli:
    """`python -m ai.evaluation.xling ...` in a fresh process; every call is logged for the stage report."""

    def __init__(self):
        self.log = []

    def __call__(self, *args, expect=0, stage=""):
        proc = subprocess.run([sys.executable, "-m", "ai.evaluation.xling", *map(str, args)], cwd=REPO,
                              capture_output=True, text=True, encoding="utf-8", timeout=300)
        first = (proc.stdout or proc.stderr).strip().splitlines()[:1]
        self.log.append(f"{stage:<28} {args[0]:<24} exit={proc.returncode}  {first[0][:110] if first else ''}")
        assert proc.returncode == expect, (args, proc.stdout, proc.stderr)
        return proc


def _copy(src: Path, dst: Path) -> Path:
    shutil.copytree(src, dst)                         # a reviewer's own copy (folder names never reach the record)
    return dst


def _validate(copy, query_id, alias, native="yes", **kw):
    validate_row(copy, query_id, alias, native=native, evidence=EVIDENCE, rationale=WHY, validated_at=_now(), **kw)


def _gold(copy, alias):
    fill(copy, "gold_page_decisions.csv", GOLD_ROW, reviewer_alias=alias, decision="approved", decided_at=_now(),
         note="Section 5.4.1 states the IPM completion rate goal and the higher goal for highest priority devices.")


def _status(cli, ws, stage):
    return json.loads(cli("review-workspace-status", ws, stage=stage).stdout)


def test_pilot_dry_run_end_to_end(tmp_path, corpus, capsys):
    cli, ws, dataset_before = Cli(), tmp_path / "ws", _sha(DATASET)

    # 1. integrity of the inputs ------------------------------------------------------------------------------------
    cli("verify-corpus", stage="1 integrity")
    assert "(real)" in cli("validate-dataset", DATASET, stage="1 integrity").stdout

    # 2-3. workspace and validation packet -----------------------------------------------------------------------------
    cli("review-workspace-init", ws, "--base", DATASET, stage="2 workspace")
    val = tmp_path / "val"
    cli("review-export", ws, "--provenance", PROVENANCE, "--kind", "validation", "--packet-id", "PKT-PILOT-V1",
        "--out", val, stage="3 validation export")
    other = tmp_path / "val-other"                                     # a second packet from the same (base) version
    cli("review-export", ws, "--provenance", PROVENANCE, "--kind", "validation", "--packet-id", "PKT-PILOT-V1B",
        "--out", other, stage="3 second export")
    _validate(other, "P18-EN", "TST-41", native="no")

    # 4-5. independent blind copies (AI-assisted validation simulation + gold decision) ------------------------------
    en, ar, gold = (_copy(val, tmp_path / f"copy-{n}") for n in ("en", "ar", "gold"))
    _validate(en, "P18-EN", "TST-41", native="no")
    _validate(ar, "P18-AR", "TST-42", final_text=AR_EDITED)            # the validator edits the AI draft
    _validate(ar, "P18-MIX", "TST-42")                                 # ... and accepts this one unchanged
    _gold(gold, "TST-43")
    clash = _copy(val, tmp_path / "copy-clash")
    _validate(clash, "P18-EN", "TST-47", native="no")                  # a row already filled in another copy
    cli("review-merge", "--copies", en, clash, "--out", tmp_path / "m-bad", expect=2, stage="5 merge conflict")
    assert not (tmp_path / "m-bad").exists()
    merged = tmp_path / "merged-v"
    cli("review-merge", "--copies", en, ar, gold, "--out", merged, stage="5 blind merge")
    record = json.loads((merged / "MERGE_RECORD.json").read_text(encoding="utf-8"))
    assert record["rows_by_copy"] == {"VAL-P18-EN": 1, "VAL-P18-AR": 2, "VAL-P18-MIX": 2, GOLD_ROW: 3}
    assert "copy-" not in (merged / "MERGE_RECORD.json").read_text(encoding="utf-8")

    # 6. an independence violation is refused and nothing advances ---------------------------------------------------
    rogue = _copy(val, tmp_path / "copy-rogue")
    _validate(rogue, "P18-AR", "TST-42")
    _gold(rogue, "TST-42")                                             # validator deciding the same topic's gold page
    err = cli("review-import", ws, "--packet", rogue, "--version-id", "V-ROGUE", expect=2,
              stage="6 independence").stderr
    assert "TST-42 holds more than one reviewer role in this topic (validator + gold reviewer)" in err
    assert _status(cli, ws, "6 status")["head_version"] == "BASE" and not (ws / "versions" / "V-ROGUE").exists()

    # 7-8. import, replay and stale refusals ---------------------------------------------------------------------
    cli("review-import", ws, "--packet", merged, "--version-id", "V-001", stage="7 import validation")
    assert "already consumed by version V-001" in cli("review-import", ws, "--packet", merged, "--version-id",
                                                      "V-REPLAY", expect=2, stage="8 replay").stderr
    assert "different dataset version" in cli("review-import", ws, "--packet", other, "--version-id", "V-STALE",
                                              expect=2, stage="8 stale packet").stderr

    # 9. independent approvals: export, blind copies, refused violation, merge, import -------------------------------
    apr = tmp_path / "apr"
    cli("review-export", ws, "--provenance", PROVENANCE, "--kind", "approval", "--packet-id", "PKT-PILOT-A1",
        "--out", apr, stage="9 approval export")
    rows = json.loads((apr / "export_manifest.json").read_text(encoding="utf-8"))["files"]["query_approval.csv"]["rows"]
    assert sorted(rows) == ["APR-P18-AR-R1", "APR-P18-AR-R2", "APR-P18-EN-R1", "APR-P18-MIX-R1", "APR-P18-MIX-R2"]
    r1, r2, bad = (_copy(apr, tmp_path / f"copy-{n}") for n in ("r1", "r2", "bad"))
    for query in ("P18-EN", "P18-AR", "P18-MIX"):
        approve_row(r1, query, 1, "TST-44", at=_now())
    for query in ("P18-AR", "P18-MIX"):
        approve_row(r2, query, 2, "TST-45", at=_now())
    approve_row(bad, "P18-AR", 1, "TST-41", native="no", at=_now())    # the EN validator approving the AR query
    assert "TST-41 holds more than one reviewer role in this topic (validator + approver)" in cli(
        "review-import", ws, "--packet", bad, "--version-id", "V-BAD", expect=2, stage="9 independence").stderr
    merged_a = tmp_path / "merged-a"
    cli("review-merge", "--copies", r1, r2, "--out", merged_a, stage="9 blind merge")
    cli("review-import", ws, "--packet", merged_a, "--version-id", "V-002", stage="9 import approvals")

    # 10. coordinator status changes (the schema refuses `approved` unless every rule is met) -----------------------
    assert "approval rule is not met" in cli("review-status-change", ws, "--topic", "P01", "--status", "approved",
                                             "--by", "TST-46", "--version-id", "V-NOPE", expect=2,
                                             stage="10 refused status").stderr
    assert "the coordinator must not review" in cli("review-status-change", ws, "--topic", "P18", "--status",
                                                    "in_review", "--by", "TST-44", "--version-id", "V-REVIEWER",
                                                    expect=2, stage="10 reviewer as coordinator").stderr
    cli("review-status-change", ws, "--topic", "P18", "--status", "in_review", "--by", "TST-46", "--version-id",
        "V-003", stage="10 status in_review")
    cli("review-status-change", ws, "--topic", "P18", "--status", "approved", "--by", "TST-46", "--version-id",
        "V-004", stage="10 status approved")

    # 11. G0 binding: runs on an older version are stale; the decided gold page is APPROVED -------------------------
    current, original = head(ws, corpus), load_dataset(DATASET, corpus)
    assert any("different dataset version" in p for p in run_link_problems(
        manifest(original, "R-OLD", scored=["P18"]), [], current, corpus))
    assert run_link_problems(manifest(current, "R-NEW", scored=["P18"]), [], current, corpus) == []
    p18 = next(t for t in current.dataset.topics if t.topic_id == "P18")
    pages, late = gold_page_provenance(p18, corpus, datetime.now(timezone.utc))
    assert [(p.document_id, p.page, p.state) for p in pages] == [(DOC, PAGE, GoldPageState.APPROVED)] and not late
    cli.log.append(f"{'11 G0 binding':<28} {'(python API)':<24} stale-run refused; P18 {DOC} p{PAGE} APPROVED")

    # 12. readiness report and final-gate eligibility --------------------------------------------------------------
    head_path = ws / "versions" / "V-004" / "dataset.json"
    report = json.loads(cli("dataset-readiness", head_path, stage="12 readiness").stdout)
    assert "P18" not in report["missing_human_decisions"] and len(report["missing_human_decisions"]) == 21
    assert report["by_status"] == {"approved": 1, "draft": 21} and report["validated_queries"] == 3
    assert report["final_gate_eligible_topics"] == 0                 # pilot split: a dry run never yields final data
    assert "P18 split=pilot status=approved -> not final-gate eligible" in cli(
        "validate-dataset", head_path, stage="12 eligibility").stdout

    # 13. history, orphans, integrity and traceability -------------------------------------------------------------
    status = _status(cli, ws, "13 history")
    assert [e["version_id"] for e in status["chain"]] == ["BASE", "V-001", "V-002", "V-003", "V-004"]
    assert status["orphan_versions"] == status["incomplete_versions"] == status["integrity_problems"] == []
    parent = json.loads((ws / "ledger" / "base.json").read_text(encoding="utf-8"))["dataset_sha256"]
    for vid in ("V-001", "V-002", "V-003", "V-004"):
        rec = json.loads((ws / "versions" / vid / "import_record.json").read_text(encoding="utf-8"))
        assert rec["parent_sha256"] == parent and rec["child_sha256"] == _sha(ws / "versions" / vid / "dataset.json")
        parent = rec["child_sha256"]
    for vid, packet_id in (("V-001", "PKT-PILOT-V1"), ("V-002", "PKT-PILOT-A1")):
        kept = ws / "versions" / vid / "packet"
        assert json.loads((kept / "export_manifest.json").read_text(encoding="utf-8"))["packet_id"] == packet_id
        assert (kept / "MERGE_RECORD.json").is_file()
    p18 = next(t for t in head(ws, corpus).dataset.topics if t.topic_id == "P18")
    assert p18.queries.AR.text == AR_EDITED and p18.queries.AR.ai_draft.text != AR_EDITED   # draft kept verbatim
    assert {r.reviewer_id for r in p18.review.AR} == {r.reviewer_id for r in p18.review.MIX} == {"TST-44", "TST-45"}
    assert p18.review.gold_reviewer_ids == ("TST-43",) and p18.queries.EN.author_id == "TST-41"
    assert _sha(DATASET) == dataset_before                           # the committed dataset was never touched
    assert str(tmp_path) in str(ws.resolve())

    with capsys.disabled():
        print("\n[8.4 dry run - SYNTHETIC, TEST-ONLY] " + f"workspace={ws}\n  " + "\n  ".join(cli.log))
