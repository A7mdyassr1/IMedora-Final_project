"""Dataset schema validation: queries, derived queries, gold candidates, negatives, review rule, synthetic markers,
patient-information screen."""
import copy
import hashlib

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.schemas import Dataset, Split, Topic, TopicStatus
from ai.evaluation.xling.tests.conftest import approved_topic_raw, arabic_review, topic_by_id


def _rejects(raw, match=None):
    with pytest.raises(ValidationError, match=match):
        Dataset.model_validate(raw)


# ---- envelope -------------------------------------------------------------------------------------------------
def test_synthetic_fixture_is_valid_and_marked(raw_dataset):
    ds = Dataset.model_validate(raw_dataset)
    assert ds.synthetic and ds.dataset_id.startswith("synthetic-")
    assert "SYNTHETIC" in ds.synthetic_notice
    assert all(t.topic_id.startswith("SYN-") for t in ds.topics)
    assert all(t.status is not TopicStatus.APPROVED for t in ds.topics)
    assert {t.split for t in ds.topics} == {Split.PILOT, Split.FINAL, Split.DIAGNOSTIC}


@pytest.mark.parametrize("field,value", [
    ("schema_version", "imedora.xling.dataset/2"),
    ("corpus_sha256", "0" * 64),
    ("contains_patient_information", True),
])
def test_envelope_constants_enforced(raw_dataset, field, value):
    raw_dataset[field] = value
    _rejects(raw_dataset)


def test_unknown_fields_rejected_everywhere(raw_dataset):
    raw_dataset["topics"][0]["queries"]["EN"]["translation"] = "x"
    _rejects(raw_dataset, "Extra inputs are not permitted")


def test_models_are_immutable(raw_dataset):
    ds = Dataset.model_validate(raw_dataset)
    with pytest.raises(ValidationError):
        ds.topics[0].status = TopicStatus.APPROVED  # type: ignore[misc]


def test_duplicate_topic_rejected(raw_dataset):
    raw_dataset["topics"].append(copy.deepcopy(raw_dataset["topics"][0]))
    _rejects(raw_dataset, "duplicate")


def test_final_topics_need_primary_dialects(raw_dataset):
    topic_by_id(raw_dataset, "SYN-T03")["queries"]["MIX"]["dialect"] = "levantine"
    _rejects(raw_dataset, "primary dialect")


def test_non_primary_dialects_allowed_outside_final(raw_dataset):
    topic_by_id(raw_dataset, "SYN-T01")["queries"]["MIX"]["dialect"] = "levantine"  # pilot
    topic_by_id(raw_dataset, "SYN-T04")["queries"]["AR"]["dialect"] = "maghrebi"    # diagnostic
    Dataset.model_validate(raw_dataset)


def test_negative_adjudication_only_for_ambiguous(raw_dataset):
    adjudication = {"decision": "clean_negative", "adjudicator_id": "SYN-ADJ-01", "at": "2026-11-19T00:00:00Z",
                    "rationale": "SYNTHETIC"}
    topic_by_id(raw_dataset, "SYN-T05")["negative"]["adjudication"] = adjudication
    Dataset.model_validate(raw_dataset)
    topic_by_id(raw_dataset, "SYN-T03")["negative"]["adjudication"] = adjudication
    _rejects(raw_dataset, "only valid for negative_class 'ambiguous'")


def test_unknown_split_rejected(raw_dataset):
    raw_dataset["topics"][0]["split"] = "holdout"
    _rejects(raw_dataset)


# ---- synthetic markers ----------------------------------------------------------------------------------------
def test_synthetic_dataset_needs_syn_ids(raw_dataset):
    t = raw_dataset["topics"][2]
    t["topic_id"] = "T03"
    for v in ("EN", "AR", "MIX"):
        t["queries"][v]["query_id"] = f"T03-{v}"
    _rejects(raw_dataset, "SYN-")


def test_synthetic_dataset_needs_notice(raw_dataset):
    raw_dataset["synthetic_notice"] = "test data"
    _rejects(raw_dataset, "SYNTHETIC")


def test_real_dataset_cannot_carry_synthetic_markers(raw_dataset):
    raw_dataset["synthetic"] = False
    raw_dataset["synthetic_notice"] = None
    raw_dataset["dataset_id"] = "pilot-v1"
    _rejects(raw_dataset, "synthetic markers")


def test_synthetic_dataset_cannot_hold_an_approved_topic(raw_dataset):
    raw_dataset["topics"][0] = approved_topic_raw(raw_dataset)
    _rejects(raw_dataset, "must not contain approved topics")


# ---- authored queries -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("variant,text,match", [
    ("EN", "How do I run the اختبار on LIFEPAK 20e?", "EN query must not contain Arabic"),
    ("AR", "How do I run the daily auto test?", "AR query must contain Arabic"),
    ("MIX", "كيف أسوي الاختبار اليومي؟", "both Arabic and Latin"),
])
def test_query_script_rules(raw_dataset, variant, text, match):
    raw_dataset["topics"][0]["queries"][variant]["text"] = text
    if variant == "MIX":
        raw_dataset["topics"][0]["queries"]["MIX"]["code_switched_terms"] = ["x"]
    _rejects(raw_dataset, match)


def test_mix_terms_must_occur_in_text(raw_dataset):
    raw_dataset["topics"][0]["queries"]["MIX"]["code_switched_terms"] = ["firmware"]
    _rejects(raw_dataset, "does not occur")


def test_arabic_queries_must_be_native_authored_with_dialect(raw_dataset):
    raw = copy.deepcopy(raw_dataset)
    raw["topics"][0]["queries"]["AR"]["origin"] = "human_authored"
    _rejects(raw, "native")
    raw = copy.deepcopy(raw_dataset)
    del raw["topics"][0]["queries"]["MIX"]["dialect"]
    _rejects(raw, "dialect")


def test_query_ids_follow_topic(raw_dataset):
    raw_dataset["topics"][0]["queries"]["AR"]["query_id"] = "SYN-T01-ARABIC"
    _rejects(raw_dataset, "query_id must be")


def test_blank_or_padded_text_rejected(raw_dataset):
    raw_dataset["topics"][0]["queries"]["EN"]["text"] = " How? "
    _rejects(raw_dataset, "whitespace")


# ---- derived queries (planner repeats) -------------------------------------------------------------------------
def test_planner_repeat_ids_and_prompt_variants_preserved(raw_dataset):
    ds = Dataset.model_validate(raw_dataset)
    t4 = next(t for t in ds.topics if t.topic_id == "SYN-T04")
    keys = {(d.producer.layer_b_run_id, d.producer.planner_repeat_id, d.producer.prompt_variant.value)
            for d in t4.derived_queries}
    assert keys == {("SYN-LAYERB-RUN-0001", 1, "P0"), ("SYN-LAYERB-RUN-0001", 2, "P0"), ("SYN-LAYERB-RUN-0002", 1, "P1")}


def test_derived_sha_must_match_text(raw_dataset):
    topic_by_id(raw_dataset, "SYN-T04")["derived_queries"][0]["text"] += " edited"
    _rejects(raw_dataset, "sha256 does not match")


def test_same_run_repeat_prompt_cannot_appear_twice(raw_dataset):
    d = topic_by_id(raw_dataset, "SYN-T04")["derived_queries"]
    dup = copy.deepcopy(d[0])
    dup["derivation_id"] = "SYN-T04-AR-MT-DUP"
    d.append(dup)
    _rejects(raw_dataset, "same run/repeat/prompt")


def test_mt_needs_planner_producer(raw_dataset):
    del topic_by_id(raw_dataset, "SYN-T04")["derived_queries"][0]["producer"]
    _rejects(raw_dataset, "needs a planner producer")


def test_derived_query_must_come_from_matching_source(raw_dataset):
    topic_by_id(raw_dataset, "SYN-T04")["derived_queries"][0]["source_query_id"] = "SYN-T04-MIX"
    _rejects(raw_dataset, "must derive from")


def test_reference_translation_rules(raw_dataset):
    text = "MRI room safety checks"
    ref = {"derivation_id": "SYN-T04-AR-REF-1", "variant": "AR_ref_en", "source_query_id": "SYN-T04-AR",
           "text": text, "sha256": hashlib.sha256(text.encode()).hexdigest(), "frozen_at": "2026-11-19T00:00:00Z",
           "translator_id": "SYN-TRANSLATOR-01"}
    topic_by_id(raw_dataset, "SYN-T04")["derived_queries"].append(ref)
    Dataset.model_validate(raw_dataset)
    arabic = "غرفة الرنين"
    ref.update(text=arabic, sha256=hashlib.sha256(arabic.encode()).hexdigest())
    _rejects(raw_dataset, "must be English")


# ---- gold candidates and negatives ----------------------------------------------------------------------------
def test_negative_topic_cannot_list_gold(raw_dataset):
    t = topic_by_id(raw_dataset, "SYN-T03")
    t["gold_candidates"] = {"answerable": True, "documents": [
        {"document_id": "manuals-magnetom-magnetom", "role": "primary", "pages": [{"page": 13}]}]}
    _rejects(raw_dataset, "negative topic")


def test_positive_topic_needs_primary_gold(raw_dataset):
    topic_by_id(raw_dataset, "SYN-T01")["gold_candidates"]["documents"][0]["role"] = "secondary"
    _rejects(raw_dataset, "primary gold")


def test_positive_topic_needs_relevant_expectation(raw_dataset):
    topic_by_id(raw_dataset, "SYN-T01")["negative"]["expected"] = "no_relevant_chunk"
    _rejects(raw_dataset, "relevant_exists")


def test_positive_topic_needs_required_concepts(raw_dataset):
    topic_by_id(raw_dataset, "SYN-T01")["required_concepts"] = []
    _rejects(raw_dataset, "required concept")


def test_duplicate_gold_page_rejected(raw_dataset):
    topic_by_id(raw_dataset, "SYN-T01")["gold_candidates"]["documents"][0]["pages"].append({"page": 128})
    _rejects(raw_dataset, "duplicate gold page")


def test_concept_alias_scripts(raw_dataset):
    topic_by_id(raw_dataset, "SYN-T01")["required_concepts"][0]["ar"] = ["self-test"]
    _rejects(raw_dataset, "Arabic alias")


# ---- patient-information screen (policy: strong evidence blocks, digit runs / e-mails only warn) ----------------
def _set(topic, path, text):
    target = topic
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = text


@pytest.mark.parametrize("path,text", [
    (("information_need", "en"), "Check device for MRN 12345."),
    (("information_need", "ar"), "اسم المريض في السجل"),
    (("information_need", "en"), "Record the patient name before the test."),
    (("information_need", "en"), "Enter the patient ID on the monitor."),
    (("diagnostic_labels", "notes"), "date of birth field"),
])
def test_strong_patient_evidence_blocks_dataset(raw_dataset, path, text):
    _set(topic_by_id(raw_dataset, "SYN-T01"), path, text)
    _rejects(raw_dataset, "BLOCKED pending review")


@pytest.mark.parametrize("path,text", [
    (("information_need", "en"), "Device serial 123 456 789 012 check."),
    (("information_need", "en"), "Order part 3200497-000 for the LIFEPAK 20e."),
    (("diagnostic_labels", "notes"), "vendor contact service@example.org"),
    (("information_need", "en"), "What to do if the patient not breathing alarm sounds."),
])
def test_weak_signals_never_reject_on_their_own(raw_dataset, path, text):
    _set(topic_by_id(raw_dataset, "SYN-T01"), path, text)
    Dataset.model_validate(raw_dataset)


# ---- reviewer approval rule (in-memory topics only) ------------------------------------------------------------
def test_in_memory_approved_topic_satisfies_rule(raw_dataset):
    topic = Topic.model_validate(approved_topic_raw(raw_dataset))
    assert topic.status is TopicStatus.APPROVED


@pytest.mark.parametrize("mutate,match", [
    (lambda r: r["review"]["AR"].pop(), "AR: 1 qualified"),
    (lambda r: r["review"]["MIX"][0].update(reviewer_id="SYN-AUTHOR-AR-01"), "MIX: 1 qualified"),
    (lambda r: r["review"]["AR"][0].update(native_arabic=False), "AR: 1 qualified"),
    (lambda r: r["review"]["AR"][0].update(biomedical_role=""), "AR: 1 qualified"),
    (lambda r: r["review"]["AR"][0].update(equivalent_to_en=None), "AR: 1 qualified"),
    (lambda r: r["review"]["MIX"][1].update(natural=False), "MIX: 1 qualified"),
    (lambda r: r["review"]["AR"].append(arabic_review("SYN-REVIEWER-AR-03", decision="reject")), "outstanding"),
    (lambda r: r["review"]["AR"].append(arabic_review("SYN-REVIEWER-AR-01", decision="revise",
                                                      at="2026-11-19T03:00:00Z")), "outstanding"),
    (lambda r: r["review"]["EN"][0].update(reviewer_id="SYN-AUTHOR-EN-01"), "EN: 0 approver"),
    (lambda r: r["review"].update(gold_reviewer_ids=[]), "gold reviewer"),
    (lambda r: r["review"]["status_history"].pop(), "status history"),
])
def test_approval_rule_cannot_be_weakened(raw_dataset, mutate, match):
    raw = approved_topic_raw(raw_dataset)
    mutate(raw)
    with pytest.raises(ValidationError, match=match):
        Topic.model_validate(raw)


def test_later_approval_supersedes_earlier_revise(raw_dataset):
    raw = approved_topic_raw(raw_dataset)
    raw["review"]["AR"].insert(0, arabic_review("SYN-REVIEWER-AR-01", decision="revise", at="2026-11-18T05:00:00Z"))
    assert Topic.model_validate(raw).status is TopicStatus.APPROVED


def test_status_history_must_be_chronological(raw_dataset):
    raw = approved_topic_raw(raw_dataset)
    raw["review"]["status_history"].reverse()
    with pytest.raises(ValidationError, match="chronological"):
        Topic.model_validate(raw)
