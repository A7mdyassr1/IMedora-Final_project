"""
Semantic RAG benchmark (ai/benchmarks/semantic_rag) and the Arabic tokenization fix it found.

Runs in the normal test environment with the LEXICAL (mock) embedder: data integrity, metric arithmetic and one full
end-to-end run through the real ingestion pipeline and the real search_documents tool. The SEMANTIC (e5) run is
opt-in, because it needs sentence-transformers and the model in the local cache (nothing is downloaded):

    set IMEDORA_SEMANTIC_BENCHMARK=1 and IMEDORA_MODEL_CACHE=<sentence-transformers cache folder>, then run this file
    with a Python that has sentence-transformers (D:\\imedora\\venvs\\ai-embed).
"""
import importlib.util
import os

import pytest

from ai.benchmarks.semantic_rag import benchmark as bm
from ai.models.knowledge import CommonIssue, DeviceKnowledge
from ai.services.knowledge.knowledge_base import KnowledgeBase
from ai.services.rag.embeddings import MockEmbeddingService
from ai.services.text_utils import slugify, tokenize

DIACRITIZED = "الصِّيَانَةُ الوِقَائِيَّةُ لِلْأَجْهِزَةِ"
PLAIN = "الصيانة الوقائية للأجهزة"


# ------------------------------------------------------------------------- the fix: Arabic diacritics and tatweel
def test_a_diacritized_arabic_word_is_one_token_like_its_plain_spelling():
    assert tokenize(DIACRITIZED) == tokenize(PLAIN) == ["الصيانة", "الوقائية", "للأجهزة"]
    assert tokenize("تــنــبــيــه") == ["تنبيه"]                               # tatweel
    assert tokenize("شهرياً") == tokenize("شهريا")                             # tanween


def test_letters_are_not_folded_and_english_is_unchanged():
    assert tokenize("الصيانه") != tokenize("الصيانة")      # taa marbuta / haa are NOT normalised (not evidenced)
    assert tokenize("أجهزة") != tokenize("اجهزة")          # alef forms are kept
    assert tokenize("The ventilator alarms were checked") == ["ventilator", "alarm", "were", "checked"]
    assert tokenize("e5-small 2026 DEV_001") == ["e5", "small", "2026", "dev_001"]


def test_the_lexical_embedder_gives_the_same_vector_with_or_without_diacritics():
    embedder = MockEmbeddingService(512)
    assert embedder.embed_text(DIACRITIZED) == embedder.embed_text(PLAIN)


def test_the_knowledge_search_finds_arabic_entries_whatever_the_diacritics():
    entry = DeviceKnowledge(
        category="جهاز التنفس الصناعي", description="جهاز يدعم التنفس", intended_use="دعم التنفس",
        key_components=["دائرة التنفس"],
        common_issues=[CommonIssue(issue="إنذار الضغط المرتفع", typical_causes=["انسداد"], first_checks=["فحص الدائرة"])],
        routine_checks=["الصيانة الوقائية الدورية"], safety_notes=["لا تفصل الجهاز"])
    kb = KnowledgeBase({"ventilator-ar": entry})
    plain = [m.text for m in kb.search("الصيانة الوقائية")]
    assert plain and [m.text for m in kb.search("الصِّيَانَةُ الوِقَائِيَّةُ")] == plain


# ------------------------------------------------------------------------- benchmark data integrity
def test_the_benchmark_is_balanced_and_large_enough():
    queries = bm.load_queries()
    assert len(queries) >= 60 and len({q.id for q in queries}) == len(queries)
    by_language = {lang: sum(q.language == lang for q in queries) for lang in bm.LANGUAGES}
    assert min(by_language.values()) >= 15, by_language
    kinds = {k for q in queries for k in q.kinds}
    assert {"exact", "paraphrase", "synonym", "abbreviation", "low_overlap", "no_answer", "filtered",
            "arabic_variant"} <= kinds
    assert sum(not q.answerable for q in queries) >= 5 and sum(bool(q.filters) for q in queries) >= 5


def test_every_label_points_at_a_corpus_document_and_matches_its_kind():
    import json
    declared = set(json.loads(bm.QUERIES_FILE.read_text(encoding="utf-8"))["kinds"])
    docs = bm.document_ids(bm.load_corpus())
    for q in bm.load_queries():
        assert set(q.kinds) <= declared, q.id
        assert set(q.relevant) <= set(docs), q.id
        assert ("no_answer" in q.kinds) == (not q.relevant), q.id
        assert ("filtered" in q.kinds) == bool(q.filters), q.id
        assert set(q.filters) <= {"device_category", "manufacturer", "model"}, q.id


def test_filtered_labels_agree_with_the_document_metadata():
    corpus = bm.load_corpus()
    docs = bm.document_ids(corpus)
    for q in bm.load_queries():
        for d in q.relevant if q.filters else ():
            meta = {"device_category": docs[d]["path"].split("/")[1], **docs[d]}
            for name, value in q.filters.items():
                assert slugify(str(meta.get(name) or "")) == slugify(value), (q.id, d, name)


def test_every_corpus_document_is_one_chunk_with_provenance():
    corpus = bm.load_corpus()
    assert "Synthetic" in corpus["provenance"] and corpus["version"]
    for d in corpus["documents"]:
        assert len(d["text"]) <= 800 and d["language"] in ("en", "ar"), d["path"]
        assert d["path"].split("/")[0] in ("manuals", "sops")


# ------------------------------------------------------------------------- metric arithmetic
def test_metrics_are_computed_as_documented():
    q = bm.Query("T-1", "en", ("exact",), "q", ("a", "b"))
    r = {"ranked": ["x", "a", "y", "z", "b", "w"], "scores": [0.9, 0.8], "items": [], "ms": 1.0}
    s = bm.score_query(q, r)
    assert (s["recall@1"], s["recall@3"], s["recall@5"]) == (0.0, 0.5, 1.0)
    assert (s["hit@1"], s["hit@3"], s["precision@5"], s["mrr"]) == (0.0, 1.0, 0.4, 0.5)
    none = bm.score_query(bm.Query("T-2", "en", ("no_answer",), "q", ()), {**r, "ranked": []})
    assert none["abstained"] is True and "mrr" not in none


# ------------------------------------------------------------------------- the real pipeline, lexical embedder
@pytest.fixture(scope="module")
def lexical_report():
    return bm.run("mock")


def test_the_lexical_run_uses_the_real_pipeline_and_says_it_is_not_semantic(lexical_report):
    run = lexical_report["run"]
    assert run["embedder_identifier"] == "mock:512" and "NOT semantic" in run["retrieval_kind"]
    assert run["documents"] == run["chunks"] == len(bm.load_corpus()["documents"])
    assert lexical_report["overall"]["queries"] == len(bm.load_queries())
    assert all(r["success"] for r in lexical_report["results"])


def test_metadata_filters_are_respected_and_access_control_is_kept(lexical_report):
    overall = lexical_report["overall"]
    assert overall["filtered"] == overall["filters_respected"] >= 5
    assert lexical_report["run"]["access_control_without_documents_read"] == "PERMISSION_DENIED"
    for s in lexical_report["per_query"]:
        if "filters_respected" in s and not s["fallback_used"]:
            assert s["top"], s["id"]                           # a filter that matches returns its documents


def test_every_passage_keeps_its_source_ids(lexical_report):
    docs = set(bm.document_ids(bm.load_corpus()))
    for r in lexical_report["results"]:
        for item in r["items"]:
            assert item["document_id"] in docs and item["chunk_id"].startswith(item["document_id"] + "::")


def test_the_lexical_baseline_does_not_regress(lexical_report):
    # Floors from the measured lexical run of 2026-11-28 (deterministic embedder): a code change that lowers them
    # changed retrieval behaviour and must be explained.
    assert lexical_report["overall"]["mrr"] >= 0.65
    assert lexical_report["by_language"]["en"]["mrr"] >= 0.83
    assert lexical_report["by_kind"]["arabic_variant"]["mrr"] >= 0.5   # 0.278 before the diacritics fix


# ------------------------------------------------------------------------- the real pipeline, semantic embedder
SEMANTIC = os.environ.get("IMEDORA_SEMANTIC_BENCHMARK") == "1" and importlib.util.find_spec("sentence_transformers")


@pytest.mark.skipif(not SEMANTIC, reason="opt-in: IMEDORA_SEMANTIC_BENCHMARK=1, IMEDORA_MODEL_CACHE and "
                                         "sentence-transformers (no download)")
def test_the_semantic_run_on_the_local_e5_candidate():
    report = bm.run("e5", cache_folder=os.environ.get("IMEDORA_MODEL_CACHE"))
    assert report["run"]["embedder_identifier"].startswith(f"local:{bm.E5_MODEL}@{bm.E5_REVISION}")
    assert "semantic" in report["run"]["retrieval_kind"]
    assert report["overall"]["filtered"] == report["overall"]["filters_respected"]
    assert report["overall"]["mrr"] >= 0.8 and report["by_language"]["mixed"]["mrr"] >= 0.9   # measured 2026-11-28
