"""Stage 8.2 review workflow: versioned derivation, tamper-evident packets, verified imports, G0 integrity and final
eligibility. Every reviewer alias here (TST-xx) is a TEST FIXTURE in a temporary directory, never a real reviewer."""
import copy
import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from ai.evaluation.xling.artifacts import ArtifactWriteError
from ai.evaluation.xling.dataset import load_dataset
from ai.evaluation.xling.eligibility import NegativeRole, final_gate_ineligibility, negative_role
from ai.evaluation.xling.pooling import GoldPageState, gold_page_provenance, run_link_problems
from ai.evaluation.xling.readiness import dataset_readiness
from ai.evaluation.xling.review_workflow import (
    RESPONSIBILITY_STATEMENT, ReviewWorkflowError, apply_status_change, export_packet, import_packet,
    provenance_violations, text_sha256, write_import, write_packet,
)
from ai.evaluation.xling.schemas import Dataset
from ai.evaluation.xling.tests.builders import manifest

XLING = Path(__file__).resolve().parents[1]
V0 = XLING / "datasets" / "pilot-draft-v0"
V1 = XLING / "datasets" / "pilot-draft-v1"
PROVENANCE = json.loads((V0 / "provenance.json").read_text(encoding="utf-8"))
EXPORTED = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
IMPORTED = datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc)
WHY = "Checked page 104 test table: automatic leakage test, about two minutes, after absorber or hose changes."


@pytest.fixture(scope="module")
def v1(corpus):
    return load_dataset(V1 / "dataset.json", corpus)


# --- packet helpers ------------------------------------------------------------------------------------------------
def export(loaded, tmp_path, kind="validation", packet_id="PKT-01", name="packet"):
    return write_packet(export_packet(loaded, PROVENANCE, kind, packet_id, EXPORTED), tmp_path / name)


def read_rows(path):
    text = path.read_text(encoding="utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    return rows[0], rows[1:]


def write_rows(path, header, rows):
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerows([header] + rows)     # spreadsheet-style re-save
    path.write_bytes(("﻿" + buf.getvalue()).encode("utf-8"))


def fill(packet, name, row_id, **cells):
    header, rows = read_rows(packet / name)
    for r in rows:
        if r[0] == row_id:
            for col, value in cells.items():
                r[next(i for i, h in enumerate(header) if h == col or h.startswith(col + " "))] = value
            break
    else:
        raise KeyError(row_id)
    write_rows(packet / name, header, rows)


def validate_row(packet, query_id, alias, *, native="yes", evidence="manuals-anesthesia-machine-anesthesia p104",
                 final_text=None, flags="", statement=RESPONSIBILITY_STATEMENT, rationale=WHY, **overrides):
    cells = dict(validator_alias=alias, native_arabic=native, biomedical_role="biomedical engineer",
                 information_need_verified="yes", answerability_verified="yes", technical_correctness_verified="yes",
                 language_dialect_verified="yes", evidence_checked=evidence, flags_acknowledged=flags,
                 responsibility_statement=statement, decision="validate", rationale=rationale,
                 validated_at="2026-12-02T09:00:00Z")
    if final_text is not None:
        cells["final_query_text"] = final_text
    cells.update(overrides)
    fill(packet, "query_validation.csv", f"VAL-{query_id}", **cells)


def gold_row(packet, topic, doc, page, alias, decision="approved", at="2026-12-02T10:00:00Z"):
    fill(packet, "gold_page_decisions.csv", f"GOLD-{topic}-{doc}-p{page}", reviewer_alias=alias, decision=decision,
         note="Page states the leakage test is automatic and lasts about two minutes.", decided_at=at)


def approve_row(packet, query_id, slot, alias, *, native="yes", at="2026-12-03T09:00:00Z"):
    fill(packet, "query_approval.csv", f"APR-{query_id}-R{slot}", reviewer_alias=alias, native_arabic=native,
         biomedical_role="clinical engineer", decision="approve", equivalent_to_en="yes", natural="yes",
         note="Same information need as EN, natural phrasing, terminology correct.", reviewed_at=at)


def do_import(parent, corpus, packet, import_id="IMP-01", at=IMPORTED):
    return import_packet(parent, corpus, packet, import_id, at)


def as_loaded(result, corpus, tmp_path, name):
    out = write_import(result, tmp_path / name)
    return load_dataset(out / "dataset.json", corpus)


# --- versioned derivation --------------------------------------------------------------------------------------------
def test_v1_is_v0_plus_structured_flags_only(v1, corpus):
    v0 = load_dataset(V0 / "dataset.json", corpus)
    assert provenance_violations(v0, v1.dataset) == []
    (entry,) = v1.dataset.lineage
    assert (entry.change, entry.parent_sha256, entry.parent_dataset_id) == \
        ("structured_review_flags", v0.sha256, v0.dataset.dataset_id)
    a, b = v0.dataset.model_dump(mode="json"), v1.dataset.model_dump(mode="json")
    flags = {t["topic_id"]: [f["flag_id"] for f in t["review_flags"]] for t in b["topics"] if t["review_flags"]}
    assert flags == {"P06": ["P06-CLINICAL-SCOPE"], "P09": ["P09-MODEL-NAMING"],
                     "N03": ["N03-AMBIGUOUS-DEVICE"], "N04": ["N04-AMBIGUOUS-GENERIC"]}
    for ta, tb in zip(a["topics"], b["topics"]):
        tb = {**tb, "review_flags": []}
        assert ta == tb                                    # P06 / P09 queries unchanged: no edit without review
    assert all(getattr(t.queries, v).origin.value == "ai_draft" for t in v1.dataset.topics for v in ("EN", "AR", "MIX"))


def test_validation_packet_contents(v1, tmp_path):
    packet = export(v1, tmp_path)
    m = json.loads((packet / "export_manifest.json").read_text(encoding="utf-8"))
    assert (m["dataset_sha256"], m["kind"]) == (v1.sha256, "validation")
    assert {n: len(f["rows"]) for n, f in m["files"].items()} == {
        "query_validation.csv": 66, "gold_page_decisions.csv": 23, "negative_decisions.csv": 4}
    header, rows = read_rows(packet / "query_validation.csv")
    row = dict(zip(header, next(r for r in rows if r[0] == "VAL-P09-EN")))
    assert row["final_query_text"] == row["ai_draft_text"]               # editable, prefilled with the AI draft
    assert row["review_flags"].startswith("P09-MODEL-NAMING: Model naming") and row["gold_candidate_pages"]
    assert row["decision (validate|reject)"] == "" and row["validator_alias"] == ""
    assert not export_packet(v1, PROVENANCE, "approval", "PKT-A", EXPORTED)["query_approval.csv"].count("\nAPR-")


# --- import: provenance preserved ------------------------------------------------------------------------------------
def test_validation_import_preserves_the_ai_draft_and_writes_a_new_version(v1, corpus, tmp_path):
    packet = export(v1, tmp_path)
    edited = "Perseus A500: when must the automatic leakage test be run, and how long does it take?"
    validate_row(packet, "P01-EN", "TST-01", native="no", final_text=edited)
    validate_row(packet, "P01-AR", "TST-02")
    gold_row(packet, "P01", "manuals-anesthesia-machine-anesthesia", 104, "TST-03")
    result = do_import(v1, corpus, packet)
    child = as_loaded(result, corpus, tmp_path, "imp1")
    assert child.sha256 == result.child_sha256 != v1.sha256
    assert hashlib.sha256((V1 / "dataset.json").read_bytes()).hexdigest() == v1.sha256         # parent untouched
    en, ar = child.dataset.topics[0].queries.EN, child.dataset.topics[0].queries.AR
    v1_en = v1.dataset.topics[0].queries.EN
    assert en.origin.value == "ai_assisted_human_validated" and en.text == edited and en.author_id == "TST-01"
    assert (en.ai_draft.text, en.ai_draft.author_id, en.ai_draft.source_dataset_sha256) == \
        (v1_en.text, "AI-DRAFT", v1.sha256)
    assert ar.text == ar.ai_draft.text and ar.validation.native_arabic                      # validated unchanged
    assert child.dataset.lineage[-1].change == "review_import" and child.dataset.lineage[-1].parent_sha256 == v1.sha256
    assert provenance_violations(v1, child.dataset) == []
    rec = result.record
    assert rec["parent_sha256"] == v1.sha256 and rec["child_sha256"] == child.sha256
    assert any("validated by TST-01 (edited)" in a for a in rec["applied"])
    stored = json.loads((tmp_path / "imp1" / "import_record.json").read_text(encoding="utf-8"))
    assert stored == rec and (tmp_path / "imp1" / "packet" / "query_validation.csv").exists()
    r = dataset_readiness(child)
    assert r["validated_queries"] == 2 and r["final_gate_eligible_topics"] == 0


def test_provenance_violations_catch_relabelling_and_lost_drafts(v1, corpus, tmp_path):
    packet = export(v1, tmp_path)
    validate_row(packet, "P01-EN", "TST-01", native="no", final_text="Edited leakage test question for Perseus A500?")
    child = as_loaded(do_import(v1, corpus, packet), corpus, tmp_path, "imp")
    obj = child.dataset.model_dump(mode="json")
    obj["lineage"] = obj["lineage"][:-1] + [{**obj["lineage"][-1], "parent_sha256": v1.sha256}]
    lost = copy.deepcopy(obj)
    lost["topics"][0]["queries"]["EN"]["ai_draft"]["text"] = "something else entirely"
    assert any("not preserved verbatim" in p for p in provenance_violations(v1, Dataset.model_validate(lost)))
    neg = copy.deepcopy(obj)
    n01 = next(t for t in neg["topics"] if t["topic_id"] == "N01")
    n01["negative"] = {"negative_class": "none", "expected": "relevant_exists", "adjudication": None}
    with pytest.raises(Exception):
        Dataset.model_validate(neg)                                   # schema already refuses an answerable negative


# --- rubber stamps and human validation requirements ------------------------------------------------------------------
@pytest.mark.parametrize("overrides,message", [
    ({"rationale": "ok"}, "meaningful review"),
    ({"rationale": "Approved."}, "meaningful review"),
    ({"statement": "yes"}, "responsibility statement"),
    ({"statement": ""}, "responsibility statement"),
    ({"answerability_verified": "no"}, "answerability_verified not affirmed"),
    ({"evidence": ""}, "evidence_checked is required"),
    ({"evidence": "manuals-anesthesia-machine-anesthesia p51"}, "gold candidate page"),
    ({"evidence": "manuals-anesthesia-machine-anesthesia p104; manuals-anesthesia-machine-anesthesia p999"},
     "not in the frozen corpus"),
    ({"native": "no"}, "native-Arabic validator"),
])
def test_invalid_validations_are_refused(v1, corpus, tmp_path, overrides, message):
    packet = export(v1, tmp_path)
    validate_row(packet, "P01-AR", "TST-02", **overrides)
    with pytest.raises(ReviewWorkflowError, match=message):
        do_import(v1, corpus, packet)


def test_review_flags_must_be_acknowledged_on_import(v1, corpus, tmp_path):
    packet = export(v1, tmp_path)
    validate_row(packet, "P09-EN", "TST-01", native="no", evidence="manuals-monitoring-patient-monitoring p93")
    with pytest.raises(ReviewWorkflowError, match="not acknowledged"):
        do_import(v1, corpus, packet)
    validate_row(packet, "P09-EN", "TST-01", native="no", evidence="manuals-monitoring-patient-monitoring p93",
                 flags="P09-MODEL-NAMING")
    child = do_import(v1, corpus, packet)
    assert child.child_sha256


# --- independence and pseudonymity -----------------------------------------------------------------------------------
@pytest.mark.parametrize("alias", ["Ahmed Yasser", "reviewer@example.org", "AI-DRAFT", "rev-01", ""])
def test_only_pseudonymous_aliases_are_accepted(v1, corpus, tmp_path, alias):
    packet = export(v1, tmp_path)
    validate_row(packet, "P01-AR", alias or " ")
    with pytest.raises(ReviewWorkflowError, match="pseudonym"):
        do_import(v1, corpus, packet)


def _validated_p01(v1, corpus, tmp_path):
    packet = export(v1, tmp_path)
    validate_row(packet, "P01-EN", "TST-01", native="no")
    validate_row(packet, "P01-AR", "TST-02")
    validate_row(packet, "P01-MIX", "TST-03")
    gold_row(packet, "P01", "manuals-anesthesia-machine-anesthesia", 104, "TST-04")
    return as_loaded(do_import(v1, corpus, packet), corpus, tmp_path, "val")


def test_validator_cannot_approve_and_one_reviewer_cannot_fill_two_slots(v1, corpus, tmp_path):
    child = _validated_p01(v1, corpus, tmp_path)
    packet = export(child, tmp_path, "approval", "PKT-A1", "apr1")
    approve_row(packet, "P01-AR", 1, "TST-02")                          # TST-02 validated P01-AR
    with pytest.raises(ReviewWorkflowError, match="independence"):
        do_import(child, corpus, packet, "IMP-A1")
    packet = export(child, tmp_path, "approval", "PKT-A2", "apr2")
    approve_row(packet, "P01-AR", 1, "TST-05")
    approve_row(packet, "P01-AR", 2, "TST-05")
    with pytest.raises(ReviewWorkflowError, match="twice in this packet"):
        do_import(child, corpus, packet, "IMP-A2")


def test_conflicting_repeat_reviews_are_refused(v1, corpus, tmp_path):
    child = _validated_p01(v1, corpus, tmp_path)
    packet = export(child, tmp_path, "approval", "PKT-A1", "apr1")
    approve_row(packet, "P01-EN", 1, "TST-05")
    child2 = as_loaded(do_import(child, corpus, packet, "IMP-A1"), corpus, tmp_path, "c2")
    packet2 = export(child2, tmp_path, "approval", "PKT-A2", "apr2")
    approve_row(packet2, "P01-EN", 1, "TST-05")                         # same reviewer, same timestamp
    with pytest.raises(ReviewWorkflowError, match="conflict"):
        do_import(child2, corpus, packet2, "IMP-A2")


def test_gold_decisions_conflict_on_the_same_timestamp(v1, corpus, tmp_path):
    child = _validated_p01(v1, corpus, tmp_path)
    packet = export(child, tmp_path, "validation", "PKT-V2", "v2")
    gold_row(packet, "P01", "manuals-anesthesia-machine-anesthesia", 104, "TST-06", decision="rejected")
    with pytest.raises(ReviewWorkflowError, match="same timestamp"):
        do_import(child, corpus, packet, "IMP-V2")


# --- tampering -------------------------------------------------------------------------------------------------------
def _tamper_cell(packet, column, value, row_id="VAL-P01-EN"):
    header, rows = read_rows(packet / "query_validation.csv")
    i = header.index(column)
    for r in rows:
        if r[0] == row_id:
            r[i] = value
    write_rows(packet / "query_validation.csv", header, rows)


@pytest.mark.parametrize("tamper,message", [
    (lambda p: _tamper_cell(p, "ai_draft_text", "a different draft"), "fixed cells"),
    (lambda p: _tamper_cell(p, "information_need_en", "a different need"), "fixed cells"),
    (lambda p: _tamper_cell(p, "row_id", "VAL-P99-EN"), "unknown row"),
    (lambda p: write_rows(p / "query_validation.csv", ["x"] + read_rows(p / "query_validation.csv")[0][1:],
                          read_rows(p / "query_validation.csv")[1]), "header changed"),
    (lambda p: write_rows(p / "query_validation.csv", read_rows(p / "query_validation.csv")[0],
                          read_rows(p / "query_validation.csv")[1] + read_rows(p / "query_validation.csv")[1][:1]),
     "duplicate row"),
    (lambda p: (p / "export_manifest.json").write_text(
        (p / "export_manifest.json").read_text(encoding="utf-8").replace('"kind": "validation"', '"kind": "approval"'),
        encoding="utf-8"), "manifest hash mismatch"),
    (lambda p: (p / "negative_decisions.csv").unlink(), "missing"),
])
def test_tampered_packets_are_refused(v1, corpus, tmp_path, tamper, message):
    packet = export(v1, tmp_path)
    validate_row(packet, "P01-AR", "TST-02")
    tamper(packet)
    with pytest.raises(ReviewWorkflowError, match=message):
        do_import(v1, corpus, packet)


def test_a_packet_cannot_be_applied_to_another_dataset_version(v1, corpus, tmp_path):
    packet = export(v1, tmp_path)
    validate_row(packet, "P01-AR", "TST-02")
    child = as_loaded(do_import(v1, corpus, packet), corpus, tmp_path, "c1")
    with pytest.raises(ReviewWorkflowError, match="different dataset version"):
        do_import(child, corpus, packet, "IMP-02")                      # replaying the packet on the new version


def test_incomplete_rows_and_out_of_window_timestamps_are_refused(v1, corpus, tmp_path):
    packet = export(v1, tmp_path)
    fill(packet, "query_validation.csv", "VAL-P01-AR", validator_alias="TST-02")          # no decision
    with pytest.raises(ReviewWorkflowError, match="incomplete"):
        do_import(v1, corpus, packet)
    packet = export(v1, tmp_path, name="p2")
    validate_row(packet, "P01-AR", "TST-02", validated_at="2027-01-01T00:00:00Z")          # after the import
    with pytest.raises(ReviewWorkflowError, match="outside the packet window"):
        do_import(v1, corpus, packet)


# --- negatives -------------------------------------------------------------------------------------------------------
def test_negative_decisions_stay_separate_and_never_make_a_topic_answerable(v1, corpus, tmp_path):
    packet = export(v1, tmp_path)
    neg = dict(reviewer_alias="TST-07", rationale="Checked the listed pages; no device-specific answer as asked.",
               decided_at="2026-12-02T11:00:00Z")
    fill(packet, "negative_decisions.csv", "NEG-N03", decision="confirm", **neg)      # clean-negative verb on ambiguous
    with pytest.raises(ReviewWorkflowError, match="decided separately"):
        do_import(v1, corpus, packet)
    fill(packet, "negative_decisions.csv", "NEG-N03", decision="exclude", **neg)
    fill(packet, "negative_decisions.csv", "NEG-N01", decision="clean_negative", **neg)
    with pytest.raises(ReviewWorkflowError, match="decided separately"):
        do_import(v1, corpus, packet)
    fill(packet, "negative_decisions.csv", "NEG-N01", decision="reclassify", **neg)
    fill(packet, "negative_decisions.csv", "NEG-N04", decision="clean_negative", **neg)
    result = do_import(v1, corpus, packet)
    child = as_loaded(result, corpus, tmp_path, "neg")
    topics = {t.topic_id: t for t in child.dataset.topics}
    assert negative_role(topics["N03"].negative) is NegativeRole.EXCLUDED_AMBIGUOUS
    assert topics["N03"].negative.adjudication.adjudicator_id == "TST-07"
    assert negative_role(topics["N04"].negative) is NegativeRole.CLEAN_NEGATIVE
    assert topics["N01"].negative.negative_class.value == "out_of_scope_device"            # reclassify NOT applied
    assert any("NOT applied" in d for d in result.record["deferred"])
    for tid in ("N01", "N02", "N03", "N04"):
        t = topics[tid]
        assert not t.gold_candidates.answerable
        assert [getattr(t.queries, v).query_id for v in ("EN", "AR", "MIX")] == [f"{tid}-EN", f"{tid}-AR", f"{tid}-MIX"]
    again = export(child, tmp_path, name="p2")
    assert "NEG-N03" not in json.loads((again / "export_manifest.json").read_text(encoding="utf-8"))[
        "files"]["negative_decisions.csv"]["rows"]                     # adjudicated: not offered again


# --- G0 integrity after imports ----------------------------------------------------------------------------------
def test_g0_inputs_bind_the_imported_version(v1, corpus, tmp_path):
    child = _validated_p01(v1, corpus, tmp_path)
    run = manifest(v1, "R-OLD", config_id="A1", variant="EN", scored=["P01"])
    assert any("different dataset version" in p for p in run_link_problems(run, [], child, corpus))
    assert not run_link_problems(manifest(child, "R-NEW", scored=["P01"]), [], child, corpus)
    pages, problems = gold_page_provenance(child.dataset.topics[0], corpus, IMPORTED)
    states = {(p.document_id, p.page): p.state for p in pages}
    assert states[("manuals-anesthesia-machine-anesthesia", 104)] is GoldPageState.APPROVED
    assert states[("manuals-anesthesia-machine-anesthesia", 62)] is GoldPageState.MISSING and not problems
    _, late = gold_page_provenance(child.dataset.topics[0], corpus, EXPORTED)    # pool older than the decision
    assert late and "dated after the pool" in late[0]


# --- final eligibility -------------------------------------------------------------------------------------------------
def test_final_eligibility_stays_false_until_every_decision_exists(v1, corpus, tmp_path):
    obj = v1.dataset.model_dump(mode="json")
    obj["topics"][0]["split"] = "final"                                  # test-only copy: P01 in a final split
    base_dir = tmp_path / "base"
    base_dir.mkdir()
    (base_dir / "dataset.json").write_bytes(json.dumps(obj, ensure_ascii=False).encode("utf-8"))
    base = load_dataset(base_dir / "dataset.json", corpus)

    def eligible(loaded):
        return not final_gate_ineligibility(loaded.dataset.topics[0], dataset_synthetic=False)

    assert not eligible(base)
    validated = _validated_p01(base, corpus, tmp_path)
    assert not eligible(validated)
    packet = export(validated, tmp_path, "approval", "PKT-A", "apr")
    approve_row(packet, "P01-EN", 1, "TST-05", native="no")
    approve_row(packet, "P01-AR", 1, "TST-06")
    approve_row(packet, "P01-MIX", 1, "TST-06")
    approve_row(packet, "P01-MIX", 2, "TST-07")
    partial = as_loaded(do_import(validated, corpus, packet, "IMP-A"), corpus, tmp_path, "partial")
    assert not eligible(partial)
    with pytest.raises(ReviewWorkflowError, match="AR: 1 qualified native-Arabic"):
        apply_status_change(partial, "P01", "approved", "TST-09", datetime(2026, 12, 6, tzinfo=timezone.utc))
    packet = export(partial, tmp_path, "approval", "PKT-B", "apr2")
    approve_row(packet, "P01-AR", 2, "TST-07", at="2026-12-04T09:00:00Z")
    complete = as_loaded(do_import(partial, corpus, packet, "IMP-B", datetime(2026, 12, 6, tzinfo=timezone.utc)),
                         corpus, tmp_path, "complete")
    assert not eligible(complete)                                        # status is still draft
    data = apply_status_change(complete, "P01", "approved", "TST-09", datetime(2026, 12, 7, tzinfo=timezone.utc))
    final_dir = tmp_path / "final"
    final_dir.mkdir()
    (final_dir / "dataset.json").write_bytes(data)
    approved = load_dataset(final_dir / "dataset.json", corpus)
    assert eligible(approved)
    assert [e.change for e in approved.dataset.lineage] == [
        "structured_review_flags", "review_import", "review_import", "review_import", "status_change"]


def test_import_outputs_are_write_once_and_never_inside_ai(v1, corpus, tmp_path):
    packet = export(v1, tmp_path)
    validate_row(packet, "P01-AR", "TST-02")
    result = do_import(v1, corpus, packet)
    write_import(result, tmp_path / "out")
    with pytest.raises(ArtifactWriteError):
        write_import(result, tmp_path / "out")
    with pytest.raises(ArtifactWriteError, match="inside the ai/ package"):
        write_import(result, V1 / "should-never-exist")
    assert hashlib.sha256((tmp_path / "out" / "dataset.json").read_bytes()).hexdigest() == result.child_sha256
    assert text_sha256("x") == hashlib.sha256(b"x").hexdigest()


def test_committed_example_packet_matches_the_exporter(v1):
    example = XLING / "review" / "templates" / "pilot-draft-v1-validation-example"
    files = export_packet(v1, PROVENANCE, "validation", "PKT-PILOT-V1-EXAMPLE",
                          datetime(2026, 11, 19, 19, 30, tzinfo=timezone.utc))
    assert sorted(p.name for p in example.iterdir()) == sorted(files)
    for name, content in files.items():
        assert (example / name).read_bytes() == content.encode("utf-8"), name


def test_an_empty_packet_is_not_imported(v1, corpus, tmp_path):
    with pytest.raises(ReviewWorkflowError, match="no decisions"):
        do_import(v1, corpus, export(v1, tmp_path))
