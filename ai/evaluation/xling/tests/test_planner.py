"""Planner core: prompt identity (P0/P1), fixture planner, exact records, automated validation, frozen snapshots."""
import hashlib
import json
import os
import subprocess
import sys
from datetime import timedelta

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.constants import AI_PACKAGE_DIR
from ai.evaluation.xling.planner import (
    FixturePlanner, PlannerFixture, PlannerInput, PlannerRecord, PlannerSnapshot, PlannerStatus, PromptIdentity,
    ToolCall, detect_language, execute_planner, load_planner_fixture, p0_prompt_identity, p1_prompt_identity,
    sha256_text, verify_snapshot_hash,
)
from ai.evaluation.xling.prompt_variants import PromptVariantId
from ai.evaluation.xling.results import InputVariant
from ai.evaluation.xling.tests.builders import P1_PLACEHOLDER, PLANNER_FIXTURE, SYN_HARNESS, T0

REPO = AI_PACKAGE_DIR.parent


@pytest.fixture(scope="module")
def planner():
    return FixturePlanner(load_planner_fixture(PLANNER_FIXTURE))


def _snap(loaded, corpus, planner, *, variant=InputVariant.AR, repeats=3, topics=("SYN-T01", "SYN-T02", "SYN-T04"),
          prompt=None, layer="C", run_id="R-PLAN"):
    return execute_planner(layer=layer, run_id=run_id, snapshot_id=f"SNAP-{run_id}", loaded=loaded, corpus=corpus,
                           planner=planner, prompt=prompt or p0_prompt_identity(), input_variant=variant,
                           repeats=repeats, harness=SYN_HARNESS, created_at=T0, topic_ids=list(topics))


# ---- prompt identity: P0 production (read-only hashes) vs P1 experimental ------------------------------------
def test_p0_identity_hashes_the_unchanged_production_prompts():
    p0 = p0_prompt_identity()
    assert p0.variant is PromptVariantId.P0 and p0.production
    for rel, digest in p0.files.items():
        assert digest == hashlib.sha256((REPO / rel).read_bytes()).hexdigest()
    assert set(p0.files) == {"ai/prompts/chatbot/system.md", "ai/prompts/chatbot/plan.md"}


def test_p1_identity_is_experimental_and_separate():
    p1 = p1_prompt_identity(*P1_PLACEHOLDER)
    assert not p1.production and p1.files == {} and p1.manifest_hashes() == \
        {f"experimental:{P1_PLACEHOLDER[0]}": sha256_text(P1_PLACEHOLDER[1])}
    p0 = p0_prompt_identity()
    for bad in (dict(variant="P1", production=True, experimental_prompt_id="X", experimental_prompt_sha256="0" * 64),
                dict(variant="P1", production=False, files=p0.files, experimental_prompt_id="X",
                     experimental_prompt_sha256="0" * 64),
                dict(variant="P1", production=False),
                dict(variant="P0", production=True, files={"ai/prompts/chatbot/plan.md": "0" * 64}),
                dict(variant="P0", production=True, files=p0.files, experimental_prompt_id="X")):
        with pytest.raises(ValidationError):
            PromptIdentity(**bad)


# ---- fixture planner ------------------------------------------------------------------------------------------
def test_fixture_must_be_synthetic_and_unique():
    raw = json.loads(PLANNER_FIXTURE.read_text(encoding="utf-8"))
    PlannerFixture.model_validate(raw)
    with pytest.raises(ValidationError):
        PlannerFixture.model_validate({**raw, "planner": {**raw["planner"], "provider": "anthropic"}})
    with pytest.raises(ValidationError):
        PlannerFixture.model_validate({**raw, "entries": raw["entries"] + raw["entries"][:1]})
    with pytest.raises(ValidationError):
        PlannerFixture.model_validate({**raw, "synthetic": False})


def test_statuses_are_recorded_exactly(loaded, corpus, planner):
    s = _snap(loaded, corpus, planner)
    st = {r.key: r.status for r in s.records}
    assert st[("SYN-T01", 1)] is PlannerStatus.COMPLETED
    assert st[("SYN-T01", 3)] is PlannerStatus.NO_TOOL_CALL
    assert st[("SYN-T02", 2)] is PlannerStatus.INVALID_TOOL_CALL
    assert st[("SYN-T02", 3)] is PlannerStatus.MISSING_OUTPUT
    assert s.counts() == {"completed": 6, "no_tool_call": 1, "invalid_tool_call": 1, "missing_output": 1}


def test_exact_input_output_and_tool_calls_are_preserved(loaded, corpus, planner):
    s = _snap(loaded, corpus, planner)
    t1 = next(t for t in loaded.dataset.topics if t.topic_id == "SYN-T01")
    r = s.record("SYN-T01", 1)
    assert r.input.user_message == t1.queries.AR.text and r.input.user_message_sha256 == sha256_text(t1.queries.AR.text)
    assert r.tool_calls == (ToolCall(tool="search_documents",
                                     arguments={"query": "LIFEPAK 20e daily auto test procedure", "top_k": 5}),)
    assert r.emitted_query == "LIFEPAK 20e daily auto test procedure" and r.latency_ms == 101.0
    assert (r.input_tokens, r.output_tokens) == (880, 38)
    no_tool = s.record("SYN-T01", 3)
    assert no_tool.response_text == "SYNTHETIC: answering without a document search." and no_tool.tool_calls == ()
    invalid = s.record("SYN-T02", 2)
    assert invalid.problems == ("missing required argument(s) query",) and invalid.emitted_query is None
    assert invalid.search_calls[0].disposition.value == "invalid"
    missing = s.record("SYN-T02", 3)
    assert (missing.response_text, missing.tool_calls, missing.latency_ms, missing.emitted_query) == (None, (), None, None)


def test_first_search_call_is_used_and_counted(loaded, corpus, planner):
    s = _snap(loaded, corpus, planner, variant=InputVariant.MIX, repeats=1, topics=("SYN-T02",))
    r = s.record("SYN-T02", 1)
    assert r.search_call_index == 1 and r.n_search_calls == 1 and r.tool_calls[0].tool == "list_documents"
    assert r.emitted_query == "decommissioning criteria"


def test_automated_validation_fields(loaded, corpus, planner):
    s = _snap(loaded, corpus, planner)
    good = s.record("SYN-T01", 1).validation
    assert (good.output_language, good.query_is_english) == ("en", True)
    assert good.entities_preserved == ("E1",) and good.concepts_preserved == ("C1",)
    passthrough = s.record("SYN-T01", 2).validation        # planner left the query in Arabic
    assert (passthrough.output_language, passthrough.query_is_english) == ("mixed", False)
    # the Arabic alias of C1 is still present, so the concept is preserved - but the query is not English
    assert passthrough.entities_preserved == ("E1",) and passthrough.concepts_preserved == ("C1",)
    en = _snap(loaded, corpus, planner, variant=InputVariant.EN, repeats=1, topics=("SYN-T02",))
    assert en.record("SYN-T02", 1).validation.invented_numbers == ("2019",)
    assert detect_language("") == "unknown" and detect_language("كيف") == "ar"


def test_filters_are_applied_with_production_semantics_not_blocked(loaded, corpus, planner):
    s = _snap(loaded, corpus, planner)
    call = s.record("SYN-T04", 3).search_calls[0]
    assert call.filters == {"device_category": "magnetom"} and call.disposition.value == "valid"
    first = s.record("SYN-T01", 1).search_calls[0]
    assert (first.requested_top_k, first.validated_top_k, first.effective_top_k, first.top_k_capped) == (5, 5, 5, False)
    assert first.effective_min_score == 0.0                          # production default
    second = s.record("SYN-T01", 2).search_calls[0]
    assert (second.requested_top_k, second.validated_top_k, second.effective_top_k) == (None, 5, 5)   # default
    assert not any("does not apply" in b for b in s.final_gate_blockers)


def test_argument_validation_follows_production(loaded, corpus):
    """Production (ai/tools/validation.py) converts numeric text and integral floats, strips text, and lets a
    blank query through (the retriever then returns nothing); unknown names and wrong types are INVALID_INPUT."""
    from ai.evaluation.xling.tests.builders import ScriptedPlanner, search_response
    cases = {1: search_response("ok", top_k="5"), 2: search_response("ok", colour="red"),
             3: search_response("   "), 4: search_response("ok", device_category=7),
             5: search_response("  padded query  ", top_k=7.0, min_score="0.25")}
    s = execute_planner(layer="C", run_id="R-INV", snapshot_id="SNAP-INV", loaded=loaded, corpus=corpus,
                        planner=ScriptedPlanner(lambda i: cases[i.planner_repeat_id]), prompt=p0_prompt_identity(),
                        input_variant=InputVariant.EN, repeats=5, harness=SYN_HARNESS, created_at=T0,
                        topic_ids=["SYN-T01"])
    calls = {r.input.planner_repeat_id: r.search_calls[0] for r in s.records}
    assert (calls[1].disposition.value, calls[1].validated_top_k) == ("valid", 5)
    assert calls[2].disposition.value == "invalid" and "unknown argument(s) colour" in calls[2].problems[0]
    assert (calls[3].disposition.value, calls[3].query) == ("valid", "")
    assert calls[4].disposition.value == "invalid" and "device_category must be text" in calls[4].problems
    assert (calls[5].query, calls[5].validated_top_k, calls[5].effective_min_score) == ("padded query", 7, 0.25)
    assert "2 invalid search call(s)" in s.final_gate_blockers


# ---- record and snapshot integrity ----------------------------------------------------------------------------
def test_inconsistent_records_are_rejected(loaded, corpus, planner):
    s = _snap(loaded, corpus, planner)
    good = s.record("SYN-T01", 1).model_dump()
    call = good["search_calls"][0]
    tampered = [
        (dict(search_calls=[{**call, "query": "something else"}]), "production analysis"),
        (dict(search_calls=[{**call, "effective_top_k": 10}]), "production analysis"),
        (dict(search_calls=[{**call, "filters": {"model": "x"}}]), "production analysis"),
        (dict(search_calls=[{**call, "validation": None}]), "automated validation"),
        (dict(search_calls=[]), "production analysis"),
        (dict(status="missing_output"), "no planner output"),
        (dict(status="invalid_tool_call"), "status does not follow"),
        (dict(tool_calls=good["tool_calls"] + good["tool_calls"]), "production analysis"),
    ]
    for change, match in tampered:
        with pytest.raises(ValidationError, match=match):
            PlannerRecord.model_validate({**good, **change})
    with pytest.raises(ValidationError, match="user_message_sha256"):
        PlannerInput.model_validate({**good["input"], "user_message": good["input"]["user_message"] + "!"})


def _raw(snapshot):
    return json.loads(snapshot.model_dump_json())


def test_snapshot_requires_exact_coverage(loaded, corpus, planner):
    raw = _raw(_snap(loaded, corpus, planner))
    for records, match in ((raw["records"][1:], "missing"), (raw["records"] + raw["records"][:1], "unexpected|duplicates"),
                           (list(reversed(raw["records"])), "in order")):
        with pytest.raises(ValidationError, match=match):
            PlannerSnapshot.model_validate({**raw, "records": records})


def test_snapshot_rejects_wrong_language_prompt_or_repeat(loaded, corpus, planner):
    raw = _raw(_snap(loaded, corpus, planner))
    wrong_lang = json.loads(json.dumps(raw))
    rec = wrong_lang["records"][0]["input"]
    rec.update(source_variant="MIX", query_id=rec["topic_id"] + "-MIX")
    with pytest.raises(ValidationError, match="language variant or prompt variant"):
        PlannerSnapshot.model_validate(wrong_lang)
    wrong_prompt = json.loads(json.dumps(raw))
    wrong_prompt["records"][0]["input"]["prompt_variant"] = "P1"
    with pytest.raises(ValidationError, match="language variant or prompt variant"):
        PlannerSnapshot.model_validate(wrong_prompt)
    wrong_repeat = json.loads(json.dumps(raw))
    wrong_repeat["records"][0]["input"]["planner_repeat_id"] = 4
    with pytest.raises(ValidationError):
        PlannerSnapshot.model_validate(wrong_repeat)


def test_snapshot_tampering_is_detected(loaded, corpus, planner):
    s = _snap(loaded, corpus, planner)
    raw = _raw(s)
    raw["records"][0]["latency_ms"] = 1.0
    with pytest.raises(ValidationError, match="snapshot_sha256 mismatch"):
        PlannerSnapshot.model_validate(raw)
    raw = _raw(s)
    raw["final_gate_blockers"] = []
    with pytest.raises(ValidationError, match="final_gate_blockers"):
        PlannerSnapshot.model_validate(raw)
    edited = s.model_copy(update={"run_id": "R-OTHER"})            # skips validation...
    assert verify_snapshot_hash(s) and not verify_snapshot_hash(edited)   # ...but the hash catches it


def test_blockers_cover_synthetic_p1_dirty_missing(loaded, corpus, planner):
    s = _snap(loaded, corpus, planner)
    assert s.final_gate_blockers == ("synthetic dataset", "synthetic (fixture) planner", "1 missing planner output(s)",
                                     "1 invalid search call(s)")
    p1 = _snap(loaded, corpus, planner, prompt=p1_prompt_identity(*P1_PLACEHOLDER), repeats=1, topics=("SYN-T04",))
    assert "experimental prompt variant (P1)" in p1.final_gate_blockers
    assert p1.record("SYN-T04", 1).emitted_query == "MRI room entry safety checklist MAGNETOM"
    p0_only = _snap(loaded, corpus, planner, repeats=1, topics=("SYN-T04",))
    assert p0_only.record("SYN-T04", 1).emitted_query == "MAGNETOM MRI room safety checks before entry"


def test_missing_outputs_are_never_invented_or_substituted(loaded, corpus, planner):
    mix = _snap(loaded, corpus, planner, variant=InputVariant.MIX, repeats=1, topics=("SYN-T04",))
    assert mix.record("SYN-T04", 1).status is PlannerStatus.MISSING_OUTPUT     # AR output exists; never borrowed
    assert mix.planner_outputs() == ()


def test_planner_outputs_view_uses_stage1_schema(loaded, corpus, planner):
    s = _snap(loaded, corpus, planner)
    outs = {(o.topic_id, o.planner_repeat_id): o for o in s.planner_outputs()}
    assert set(outs) == {r.key for r in s.records if r.status in (PlannerStatus.COMPLETED, PlannerStatus.NO_TOOL_CALL)}
    assert outs[("SYN-T01", 1)].emitted_query_sha256 == sha256_text("LIFEPAK 20e daily auto test procedure")
    assert outs[("SYN-T01", 3)].tool_called is False


def test_snapshot_identical_across_processes(loaded, corpus, planner):
    code = (
        "from ai.evaluation.xling.corpus import load_frozen_corpus\n"
        "from ai.evaluation.xling.dataset import load_dataset\n"
        "from ai.evaluation.xling.planner import FixturePlanner, load_planner_fixture, execute_planner, p0_prompt_identity\n"
        "from ai.evaluation.xling.results import InputVariant\n"
        "from ai.evaluation.xling.tests.builders import PLANNER_FIXTURE, SYN_HARNESS, T0\n"
        "from ai.evaluation.xling.tests.conftest import FIXTURE_PATH\n"
        "c = load_frozen_corpus(); d = load_dataset(FIXTURE_PATH, c, allow_synthetic=True)\n"
        "s = execute_planner(layer='C', run_id='R-PLAN', snapshot_id='SNAP-R-PLAN', loaded=d, corpus=c,\n"
        "    planner=FixturePlanner(load_planner_fixture(PLANNER_FIXTURE)), prompt=p0_prompt_identity(),\n"
        "    input_variant=InputVariant.AR, repeats=3, harness=SYN_HARNESS, created_at=T0,\n"
        "    topic_ids=['SYN-T01', 'SYN-T02', 'SYN-T04'])\n"
        "print(s.snapshot_sha256)\n"
    )
    out = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, check=True,
                         cwd=REPO, env={**os.environ, "PYTHONHASHSEED": "4242"}).stdout.strip()
    assert out == _snap(loaded, corpus, planner).snapshot_sha256


def test_created_at_changes_hash_only(loaded, corpus, planner):
    a = _snap(loaded, corpus, planner)
    b = execute_planner(layer="C", run_id="R-PLAN", snapshot_id="SNAP-R-PLAN", loaded=loaded, corpus=corpus,
                        planner=planner, prompt=p0_prompt_identity(), input_variant=InputVariant.AR, repeats=3,
                        harness=SYN_HARNESS, created_at=T0 + timedelta(days=1),
                        topic_ids=["SYN-T01", "SYN-T02", "SYN-T04"])
    assert a.snapshot_sha256 != b.snapshot_sha256 and a.records == b.records
