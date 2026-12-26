"""Layer B: frozen planner runs, manifest binding, provenance, derived queries, human ratings kept separate."""
from datetime import timedelta

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.artifacts import ArtifactWriteError
from ai.evaluation.xling.layer_b import (
    LayerBError, PlannerHumanRating, check_layer_b, derive_queries, rating_problems, read_layer_b_run,
    reproducible_view, run_layer_b, write_layer_b_run,
)
from ai.evaluation.xling.planner import FixturePlanner, PlannerStatus, load_planner_fixture, p0_prompt_identity, \
    p1_prompt_identity
from ai.evaluation.xling.prompt_variants import PromptVariantId
from ai.evaluation.xling.results import EnvironmentBlock, HarnessInfo, InputVariant
from ai.evaluation.xling.tests.builders import P1_PLACEHOLDER, PLANNER_FIXTURE, SYN_HARNESS, T0
from ai.evaluation.xling.tests.conftest import load_variant

PLANNER = FixturePlanner(load_planner_fixture(PLANNER_FIXTURE))


def _run(loaded, corpus, *, variant=InputVariant.AR, repeats=2, topics=("SYN-T04",), prompt=None,
         run_id="SYN-LAYERB-RUN-0001", created_at=T0 - timedelta(hours=1), **kw):
    return run_layer_b(run_id=run_id, config_id=f"B-{variant.value}", snapshot_id=f"SNAP-{run_id}", loaded=loaded,
                       corpus=corpus, planner=PLANNER, prompt=prompt or p0_prompt_identity(), input_variant=variant,
                       repeats=repeats, harness=SYN_HARNESS, created_at=created_at, seed=1, topic_ids=list(topics),
                       **kw)


def test_layer_b_run_is_bound_and_verifiable(loaded, corpus):
    run = _run(loaded, corpus)
    m, s = run.manifest, run.snapshot
    assert m.layer.value == "B" and m.model is None and m.index is None
    assert m.planner.prompt_sha256 == s.prompt.manifest_hashes() and m.planner.repeats == 2
    assert m.query_config.input_variant is InputVariant.AR and list(m.dataset.scored_topic_ids) == ["SYN-T04"]
    assert m.eligible_for_final_gates is False and s.final_gate_blockers
    assert check_layer_b(m, s, loaded, corpus) == []


@pytest.mark.parametrize("change,match", [
    (lambda m, s: (m.model_copy(update={"run_id": "OTHER"}), s), "belongs to run"),
    (lambda m, s: (m, s.model_copy(update={"repeats": 3})), "modified after it was frozen"),
    (lambda m, s: (m.model_copy(update={"planner": m.planner.model_copy(update={"repeats": 5})}), s), "repeat count"),
    (lambda m, s: (m.model_copy(update={"planner": m.planner.model_copy(update={"prompt_variant": PromptVariantId.P1})}), s),
     "prompt variant"),
    (lambda m, s: (m.model_copy(update={"harness": HarnessInfo(git_commit="2" * 40, dirty=False, stage=4)}), s),
     "harness revision"),
    (lambda m, s: (m.model_copy(update={"query_config": m.query_config.model_copy(update={"input_variant": InputVariant.MIX})}), s),
     "input language variant"),
])
def test_layer_b_inconsistencies_are_detected(loaded, corpus, change, match):
    run = _run(loaded, corpus)
    m, s = change(run.manifest, run.snapshot)
    assert any(match in p for p in check_layer_b(m, s, loaded, corpus))


def test_layer_b_detects_other_dataset_version(tmp_path, loaded, corpus, raw_dataset):
    raw_dataset["description"] = "Synthetic Stage 1 test fixture, edited."
    other = load_variant(tmp_path, corpus, raw_dataset)
    run = _run(loaded, corpus)
    assert any("different dataset version" in p for p in check_layer_b(run.manifest, run.snapshot, other, corpus))


def test_p0_and_p1_runs_are_separate(loaded, corpus):
    p0 = _run(loaded, corpus)
    p1 = _run(loaded, corpus, prompt=p1_prompt_identity(*P1_PLACEHOLDER), repeats=1, run_id="SYN-LAYERB-RUN-0002")
    assert p0.manifest.planner.prompt_variant.value == "P0" and p1.manifest.planner.prompt_variant.value == "P1"
    assert all(r.input.prompt_variant.value == "P1" for r in p1.snapshot.records)
    assert "experimental prompt variant (P1)" in p1.snapshot.final_gate_blockers
    assert "experimental prompt variant (P1)" not in p0.snapshot.final_gate_blockers
    assert p0.snapshot.record("SYN-T04", 1).emitted_query != p1.snapshot.record("SYN-T04", 1).emitted_query


def test_derive_queries_reproduces_the_frozen_fixture_translations(loaded, corpus):
    """The dataset's SYN-T04 AR_mt_en texts are exactly what the Layer B runs produced."""
    frozen_at = T0
    derived = derive_queries(_run(loaded, corpus).snapshot, frozen_at) + \
        derive_queries(_run(loaded, corpus, prompt=p1_prompt_identity(*P1_PLACEHOLDER), repeats=1,
                            run_id="SYN-LAYERB-RUN-0002").snapshot, frozen_at)
    t4 = next(t for t in loaded.dataset.topics if t.topic_id == "SYN-T04")
    assert [d.model_dump() for d in derived] == [d.model_dump() for d in t4.derived_queries]


def test_derive_queries_refuses_en_and_premature_freezing(loaded, corpus):
    with pytest.raises(LayerBError, match="AR or MIX"):
        derive_queries(_run(loaded, corpus, variant=InputVariant.EN, repeats=1, topics=("SYN-T01",)).snapshot, T0)
    with pytest.raises(LayerBError, match="before its planner snapshot"):
        derive_queries(_run(loaded, corpus).snapshot, T0 - timedelta(days=1))


def test_en_ar_mix_and_repeats_are_covered_independently(loaded, corpus):
    topics = ("SYN-T01", "SYN-T02", "SYN-T04")
    by_variant = {v: _run(loaded, corpus, variant=v, repeats=3, topics=topics, run_id=f"R-B-{v.value}")
                  for v in (InputVariant.EN, InputVariant.AR, InputVariant.MIX)}
    for v, run in by_variant.items():
        assert [r.key for r in run.snapshot.records] == [(t, r) for t in topics for r in (1, 2, 3)]
        assert {r.input.source_variant for r in run.snapshot.records} == {v.value}
        topic_texts = {t.topic_id: getattr(t.queries, v.value).text for t in loaded.dataset.topics}
        assert all(r.input.user_message == topic_texts[r.input.topic_id] for r in run.snapshot.records)
    assert by_variant[InputVariant.MIX].snapshot.counts()["missing_output"] == 7   # only 2 MIX fixtures exist
    assert by_variant[InputVariant.EN].snapshot.record("SYN-T04", 1).status is PlannerStatus.MISSING_OUTPUT


def test_human_ratings_are_separate_and_checked(loaded, corpus):
    run = _run(loaded, corpus)
    base = dict(schema_version="imedora.xling.planner_rating/1", rating_id="SYN-RATING-1",
                snapshot_sha256=run.snapshot.snapshot_sha256, topic_id="SYN-T04", planner_repeat_id=1,
                rater_id="SYN-RATER-AR-01", native_arabic=True, biomedical_role="SYNTHETIC role", adequacy=2,
                fluency=3, at="2026-11-19T02:00:00Z")
    assert rating_problems(PlannerHumanRating(**base), run.snapshot) == []
    assert "adequacy" not in run.snapshot.model_dump_json()           # never stored inside the snapshot
    for change, match in ((dict(native_arabic=False), "native-Arabic"), (dict(biomedical_role=""), "native-Arabic"),
                          (dict(snapshot_sha256="0" * 64), "different planner snapshot"),
                          (dict(planner_repeat_id=3), "no completed planner output"),
                          (dict(at="2026-11-18T00:00:00Z"), "predates")):
        assert any(match in p for p in rating_problems(PlannerHumanRating(**{**base, **change}), run.snapshot))
    with pytest.raises(ValidationError):
        PlannerHumanRating(**{**base, "adequacy": 4})


def test_artifacts_round_trip_and_never_overwrite(tmp_path, loaded, corpus):
    run = _run(loaded, corpus)
    directory = write_layer_b_run(run, tmp_path / "lb")
    back = read_layer_b_run(directory)
    assert back.manifest == run.manifest and back.snapshot == run.snapshot
    with pytest.raises(ArtifactWriteError):
        write_layer_b_run(run, tmp_path / "lb")


def test_reproducible_view_ignores_only_volatile_fields(loaded, corpus):
    a = _run(loaded, corpus)
    b = _run(loaded, corpus, created_at=T0 - timedelta(minutes=5),
             environment=EnvironmentBlock(python="x", os="y", cpu="z", ram_gb=1, packages={}))
    assert a.snapshot.snapshot_sha256 != b.snapshot.snapshot_sha256
    assert reproducible_view(a) == reproducible_view(b)
