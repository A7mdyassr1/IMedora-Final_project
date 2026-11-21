"""Stages 8.4.2 / 8.4.3: imports AND status changes fail CLOSED on a parent whose stored review history already
breaks reviewer independence or cannot be verified; read-only inspection stays available.

A conflict can only enter a dataset through an edit outside the workflow, so each test builds a clean parent through
the real workflow, edits its JSON the way an outside edit would, makes it the base of a review workspace and then
offers a perfectly valid packet or status change. It must be refused before anything is read or written, with a
message that names the topic and the conflict category but no reviewer alias, and every parent, packet, ledger, claim
and history file must stay byte-identical. Aliases are TST-xx test fixtures in temporary directories; nothing here
is a real review."""
import copy
import json

import pytest

from ai.evaluation.xling import review_ops
from ai.evaluation.xling.dataset import load_dataset
from ai.evaluation.xling.readiness import dataset_readiness
from ai.evaluation.xling.eligibility import final_gate_ineligibility
from ai.evaluation.xling.review_ops import (
    head, import_into_workspace, init_workspace, status_change_into_workspace, workspace_status,
)
from ai.evaluation.xling.review_workflow import ReviewWorkflowError, apply_status_change, import_packet
from ai.evaluation.xling.tests.test_review_ops import T0, snapshot
from ai.evaluation.xling.tests.test_review_workflow import (  # noqa: F401  (v1 is a fixture)
    IMPORTED, approve_row, as_loaded, do_import, export, gold_row, v1, validate_row,
)

DOC = "manuals-anesthesia-machine-anesthesia"
ALIASES = [f"TST-0{i}" for i in range(1, 10)]                 # every alias used to build the parent


@pytest.fixture(scope="module")
def clean_parent(v1, corpus, tmp_path_factory):
    """P01 validated (EN TST-01, AR TST-02, MIX TST-03), gold page decided (TST-04), approved by TST-05 (EN),
    TST-06 / TST-07 (AR) and put in review by the coordinator TST-09 - all through the workflow."""
    root = tmp_path_factory.mktemp("parent")
    val = export(v1, root, name="val")
    validate_row(val, "P01-EN", "TST-01", native="no")
    validate_row(val, "P01-AR", "TST-02")
    validate_row(val, "P01-MIX", "TST-03")
    gold_row(val, "P01", DOC, 104, "TST-04")
    loaded = as_loaded(do_import(v1, corpus, val, "IMP-V"), corpus, root, "v-1")
    apr = export(loaded, root, "approval", "PKT-A", "apr")
    approve_row(apr, "P01-EN", 1, "TST-05", native="no")
    approve_row(apr, "P01-AR", 1, "TST-06")
    approve_row(apr, "P01-AR", 2, "TST-07")
    loaded = as_loaded(do_import(loaded, corpus, apr, "IMP-A"), corpus, root, "v-2")
    data = apply_status_change(loaded, "P01", "in_review", "TST-09", IMPORTED)
    return json.loads(data)


def _p01(obj):
    return next(t for t in obj["topics"] if t["topic_id"] == "P01")


def _cross_language(obj):                                    # EN validator recorded as an AR approver
    ar = _p01(obj)["review"]["AR"]
    ar.append({**ar[0], "reviewer_id": "TST-01", "native_arabic": False, "at": "2026-12-04T09:00:00Z"})


def _validator_gold(obj):
    _p01(obj)["review"]["gold_reviewer_ids"].append("TST-02")


def _approver_gold(obj):
    _p01(obj)["review"]["gold_reviewer_ids"].append("TST-06")


def _coordinator_reviewer(obj):                              # an approver also changed the topic's status
    _p01(obj)["review"]["status_history"].append({"status": "in_review", "by": "TST-07",
                                                  "at": "2026-12-06T08:00:00Z"})


def _unverifiable(obj):                                     # legacy-style record on an AI-assisted query: no role
    del _p01(obj)["review"]["EN"][0]["role"]


EDITS = {"validator + approver": _cross_language, "validator + gold reviewer": _validator_gold,
         "approver + gold reviewer": _approver_gold, "coordinator + reviewer": _coordinator_reviewer,
         "unverifiable or inconsistent review history": _unverifiable}


def _workspace(obj, corpus, tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    (base / "dataset.json").write_bytes(json.dumps(obj, ensure_ascii=False, indent=1).encode("utf-8"))
    return init_workspace(tmp_path / "ws", load_dataset(base / "dataset.json", corpus), T0), base


def _valid_packet(ws, corpus, tmp_path):
    packet = export(head(ws, corpus), tmp_path, packet_id="PKT-NEW", name="new")
    gold_row(packet, "P02", DOC, 13, "TST-30")                 # an unrelated, valid decision by a new alias
    return packet


@pytest.mark.parametrize("category", sorted(EDITS))
def test_an_existing_conflict_in_the_parent_refuses_every_import(category, clean_parent, corpus, tmp_path):
    obj = copy.deepcopy(clean_parent)
    EDITS[category](obj)
    ws, base = _workspace(obj, corpus, tmp_path)
    packet = _valid_packet(ws, corpus, tmp_path)
    before = {"ws": snapshot(ws), "base": snapshot(base), "packet": snapshot(packet)}
    with pytest.raises(ReviewWorkflowError) as err:
        import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    message = str(err.value)
    assert f"the parent dataset version already breaks reviewer independence (P01: {category})" in message
    assert "nothing was written" in message
    assert not any(alias in message for alias in ALIASES + ["TST-30"])          # categories only, no identities
    assert {"ws": snapshot(ws), "base": snapshot(base), "packet": snapshot(packet)} == before
    status = workspace_status(ws)
    assert [e["version_id"] for e in status["chain"]] == ["BASE"] and status["orphan_versions"] == []
    assert list((ws / "ledger" / "children").iterdir()) == list((ws / "ledger" / "claims").iterdir()) == []
    assert review_ops._consumed_by(ws, json.loads((packet / "export_manifest.json").read_bytes())[
        "manifest_sha256"]) is None                                              # the packet was not consumed
    with pytest.raises(ReviewWorkflowError, match="already breaks reviewer independence"):
        import_packet(head(ws, corpus), corpus, packet, "IMP-X", IMPORTED)      # the library entry point too


def test_the_refusal_comes_before_the_packet_is_read(clean_parent, corpus, tmp_path):
    obj = copy.deepcopy(clean_parent)
    _cross_language(obj)
    ws, _ = _workspace(obj, corpus, tmp_path)
    missing = tmp_path / "no-such-packet"                     # a manifest read would fail differently
    with pytest.raises(ReviewWorkflowError, match="already breaks reviewer independence"):
        import_into_workspace(ws, corpus, missing, "V-1", IMPORTED)
    assert not missing.exists()


def test_several_existing_conflicts_are_all_named_deterministically(clean_parent, corpus, tmp_path):
    obj = copy.deepcopy(clean_parent)
    for edit in EDITS.values():
        edit(obj)
    ws, _ = _workspace(obj, corpus, tmp_path)
    packet = _valid_packet(ws, corpus, tmp_path)
    messages = []
    for attempt in ("V-1", "V-2"):
        with pytest.raises(ReviewWorkflowError) as err:
            import_into_workspace(ws, corpus, packet, attempt, IMPORTED)
        messages.append(str(err.value))
    assert messages[0] == messages[1]
    assert "(P01: approver + gold reviewer; P01: coordinator + reviewer; P01: unverifiable or inconsistent review " \
           "history; P01: validator + approver; P01: validator + gold reviewer)" in messages[0]


def test_a_clean_parent_still_accepts_a_valid_import(clean_parent, corpus, tmp_path):
    ws, _ = _workspace(copy.deepcopy(clean_parent), corpus, tmp_path)
    import_into_workspace(ws, corpus, _valid_packet(ws, corpus, tmp_path), "V-1", IMPORTED)
    status = workspace_status(ws)
    assert [e["version_id"] for e in status["chain"]] == ["BASE", "V-1"] and status["integrity_problems"] == []
    p02 = next(t for t in head(ws, corpus).dataset.topics if t.topic_id == "P02")
    assert p02.review.gold_reviewer_ids == ("TST-30",)


# --- Stage 8.4.3: status changes fail closed too; inspection stays available ---------------------------------------
@pytest.mark.parametrize("category", sorted(EDITS))
def test_a_conflicted_or_unverifiable_parent_cannot_receive_a_status_change(category, clean_parent, corpus, tmp_path):
    obj = copy.deepcopy(clean_parent)
    EDITS[category](obj)
    ws, base = _workspace(obj, corpus, tmp_path)
    before = {"ws": snapshot(ws), "base": snapshot(base)}                   # dataset, ledger, claims, history
    with pytest.raises(ReviewWorkflowError) as err:
        status_change_into_workspace(ws, corpus, "P02", "in_review", "TST-30", "V-1", IMPORTED)
    message = str(err.value)
    assert f"the parent dataset version already breaks reviewer independence (P01: {category})" in message
    assert "the status change is refused and nothing was written" in message
    assert not any(alias in message for alias in ALIASES + ["TST-30"])
    assert {"ws": snapshot(ws), "base": snapshot(base)} == before
    assert not (ws / "versions" / "V-1").exists()
    assert list((ws / "ledger" / "children").iterdir()) == list((ws / "ledger" / "claims").iterdir()) == []
    with pytest.raises(ReviewWorkflowError, match="the status change is refused"):
        apply_status_change(head(ws, corpus), "P01", "draft", "TST-30", IMPORTED)   # the library entry point too


def test_a_clean_parent_still_accepts_a_valid_status_change(clean_parent, corpus, tmp_path):
    ws, _ = _workspace(copy.deepcopy(clean_parent), corpus, tmp_path)
    status_change_into_workspace(ws, corpus, "P02", "in_review", "TST-30", "V-1", IMPORTED)
    status = workspace_status(ws)
    assert [e["version_id"] for e in status["chain"]] == ["BASE", "V-1"] and status["integrity_problems"] == []
    p02 = next(t for t in head(ws, corpus).dataset.topics if t.topic_id == "P02")
    assert p02.status.value == "in_review" and p02.review.status_history[-1].by == "TST-30"


def test_read_only_inspection_stays_available_on_a_conflicted_parent(clean_parent, corpus, tmp_path):
    obj = copy.deepcopy(clean_parent)
    for edit in EDITS.values():
        edit(obj)
    ws, _ = _workspace(obj, corpus, tmp_path)
    before = snapshot(ws)
    status = workspace_status(ws)                                         # history, orphans, seal integrity
    assert [e["version_id"] for e in status["chain"]] == ["BASE"] and status["integrity_problems"] == []
    loaded = head(ws, corpus)
    p01 = loaded.dataset.topics[0]
    needs = dataset_readiness(loaded)["missing_human_decisions"]["P01"]   # the diagnosis names what is wrong
    assert any("holds more than one reviewer role" in n for n in needs)
    assert any("unverifiable history" in n for n in needs)
    assert any("is a coordinator and also acts as" in n for n in final_gate_ineligibility(p01, dataset_synthetic=False))
    assert snapshot(ws) == before                                         # inspection wrote nothing
