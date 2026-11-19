"""The mirrored production search contract, checked against PRODUCTION code (read-only imports in tests only):
argument validation, defaults, top_k / min_score bounds, filters (slugify + vector-store filtering), duplicate
calls and the tool-call budget."""
import math

import pytest

from ai.evaluation.xling.constants import POOL_DEPTH
from ai.evaluation.xling.planner import CallDisposition, ToolCall, analyse_tool_calls
from ai.evaluation.xling.search_contract import (
    MIN_SCORE_DEFAULT, PRODUCTION_MAX_TOOL_CALLS, TOP_K_DEFAULT, chunk_matches, effective_search, slugify,
    validate_search_arguments,
)

prod_validation = pytest.importorskip("ai.tools.validation")
prod_text = pytest.importorskip("ai.services.text_utils")
prod_rag_tools = pytest.importorskip("ai.tools.rag_tools.rag_tools")
SIGNATURE = prod_validation.signature_of(prod_rag_tools.search_documents.__wrapped__)

TOP_K_CASES = [1, 3, 4, 5, 7, 10, 11, 15, 20, 21, 0, -1, -5, 5.0, 5.5, "5", " 7 ", "abc", "", True, False, [5], None,
               10 ** 12, "1e3"]
MIN_SCORE_CASES = [0, 0.0, 0.25, 0.5, 1, 1.0, 1.0001, -0.0001, -1, "0.3", " 0.7 ", "x", float("nan"), float("inf"),
                   True, None, [0.1]]
TEXT_CASES = ["magnetom", "  MAGNETOM  ", "", "   ", 7, None, "x" * 200, "x" * 201, ["a"]]


def _arg_sets():
    yield {}
    yield {"query": None}
    yield {"query": ""}
    yield {"query": "   "}
    yield {"query": " padded "}
    yield {"query": 7}
    yield {"query": "x" * 201}
    yield {"query": "q", "colour": "red"}
    yield {"query": "q", "top_k": 5, "colour": "red", "min_score": "bad"}
    for v in TOP_K_CASES:
        yield {"query": "q", "top_k": v}
    for v in MIN_SCORE_CASES:
        yield {"query": "q", "min_score": v}
    for name in ("device_category", "manufacturer", "model"):
        for v in TEXT_CASES:
            yield {"query": "q", name: v}
    yield {"query": "q", "top_k": 3, "min_score": 0.2, "device_category": "lifepak", "manufacturer": "",
           "model": None}


@pytest.mark.parametrize("arguments", list(_arg_sets()), ids=lambda a: repr(a)[:60])
def test_validation_matches_production(arguments):
    ours, problems = validate_search_arguments(arguments)
    try:
        theirs = prod_validation.validate_arguments("search_documents", SIGNATURE, dict(arguments))
    except prod_validation.ToolInputError:
        theirs = None
    if theirs is None:
        assert ours is None and problems, f"production rejects {arguments!r} but the mirror accepts it"
    else:
        assert ours is not None, f"production accepts {arguments!r} but the mirror rejects it: {problems}"
        assert ours.keys() == theirs.keys()
        for k in ours:
            assert ours[k] == theirs[k] and type(ours[k]) is type(theirs[k])


def test_production_defaults_and_bounds_are_mirrored():
    import inspect
    assert SIGNATURE["top_k"].default == TOP_K_DEFAULT == 5
    assert SIGNATURE["min_score"].default == MIN_SCORE_DEFAULT == 0.0
    assert SIGNATURE["query"].default is inspect.Parameter.empty
    assert prod_validation.NUMERIC_RANGES["top_k"] == (1, 20)
    assert prod_validation.NUMERIC_RANGES["min_score"] == (0.0, 1.0)
    assert prod_validation.MAX_TEXT_LENGTH == 200
    assert list(SIGNATURE) == ["query", "top_k", "device_category", "manufacturer", "model", "min_score"]


@pytest.mark.parametrize("value", ["CT Scanner", "ct_scanner", " ct-scanner ", "Monitoring", "anesthesia-machine",
                                   "LIFEPAK 20e", "---", "", "  ", "Ünïcode_Äpp", "a__b--c", "مضخة_تسريب", "x.y/z"])
def test_slugify_matches_production(value):
    assert slugify(value) == prod_text.slugify(value)


@pytest.mark.parametrize("filters", [
    {"device_category": "magnetom"}, {"device_category": "MAGNETOM"}, {"device_category": "Monitoring"},
    {"device_category": "monitoring"}, {"device_category": "anesthesia_machine"}, {"device_category": "lifepak 20e"},
    {"manufacturer": "Siemens"}, {"model": "---"}, {"device_category": "lifepak", "manufacturer": "x"},
    {"device_category": "lifepak", "model": "-"},
])
def test_filter_semantics_match_the_production_vector_store(corpus, filters):
    from ai.models.rag import RAGChunk
    from ai.services.rag.vector_store import LocalVectorStore
    ids = sorted(corpus.chunks)
    store = LocalVectorStore(None)                                       # in memory, never persisted
    store.add_documents([RAGChunk(chunk_id=c, document_id=corpus.chunks[c].document_id, text="x",
                                  metadata=dict(corpus.chunks[c].metadata)) for c in ids], [[1.0, 0.0]] * len(ids))
    production = {c.chunk_id for c, _ in store.search_with_scores([1.0, 0.0], len(ids), filters)}
    mirror = {c for c in ids if chunk_matches(corpus.chunks[c].metadata, filters)}
    assert mirror == production


# ---- effective configuration ----------------------------------------------------------------------------------
@pytest.mark.parametrize("requested,validated,effective,capped,valid", [
    (1, 1, 1, False, True), (3, 3, 3, False, True), (5, 5, 5, False, True), (7, 7, 7, False, True),
    (10, 10, 10, False, True), (15, 15, POOL_DEPTH, True, True), (20, 20, POOL_DEPTH, True, True),
    ("missing", 5, 5, False, True), (None, 5, 5, False, True), ("8", 8, 8, False, True), (6.0, 6, 6, False, True),
    (0, None, None, False, False), (-3, None, None, False, False), (21, None, None, False, False),
    ("five", None, None, False, False), (2.5, None, None, False, False), (True, None, None, False, False),
])
def test_top_k_validation_and_effective_depth(requested, validated, effective, capped, valid):
    args = {"query": "q"} if requested == "missing" else {"query": "q", "top_k": requested}
    (call,) = analyse_tool_calls([ToolCall(tool="search_documents", arguments=args)])
    assert (call.disposition is CallDisposition.VALID) is valid
    assert (call.validated_top_k, call.effective_top_k, call.top_k_capped) == (validated, effective, capped)
    assert call.requested_top_k == (None if requested == "missing" else requested)


@pytest.mark.parametrize("min_score,effective,valid", [
    ("missing", 0.0, True), (None, 0.0, True), (0, 0.0, True), (0.0, 0.0, True), (0.42, 0.42, True), (1.0, 1.0, True),
    ("0.5", 0.5, True), (1.0001, None, False), (-0.0001, None, False), (True, None, False),
])
def test_min_score_validation(min_score, effective, valid):
    args = {"query": "q"} if min_score == "missing" else {"query": "q", "min_score": min_score}
    (call,) = analyse_tool_calls([ToolCall(tool="search_documents", arguments=args)])
    assert (call.disposition is CallDisposition.VALID) is valid
    assert call.effective_min_score == effective


def test_non_finite_values_cannot_even_be_recorded():
    from pydantic import ValidationError
    with pytest.raises(ValidationError, match="not JSON compliant"):
        ToolCall(tool="search_documents", arguments={"query": "q", "min_score": float("nan")})
    assert validate_search_arguments({"query": "q", "min_score": float("nan")})[0] is None


def test_filters_and_combined_arguments():
    (call,) = analyse_tool_calls([ToolCall(tool="search_documents", arguments={
        "query": "  alarm  ", "top_k": "3", "min_score": "0.1", "device_category": " lifepak ", "manufacturer": "",
        "model": None})])
    assert call.disposition is CallDisposition.VALID
    assert (call.query, call.validated_top_k, call.effective_min_score) == ("alarm", 3, 0.1)
    assert call.filters == {"device_category": "lifepak"}               # empty / null filters are not applied
    assert effective_search({"query": "q"}) == {"query": "q", "top_k": 5, "min_score": 0.0, "filters": {}}
    (bad,) = analyse_tool_calls([ToolCall(tool="search_documents", arguments={"query": "q", "language": "ar"})])
    assert bad.disposition is CallDisposition.INVALID                    # unsupported filter name: never ignored


# ---- several calls: order, duplicates, budget ------------------------------------------------------------------
def test_duplicates_run_once_and_order_is_kept():
    calls = [ToolCall(tool="search_documents", arguments={"query": "a", "top_k": 3}),
             ToolCall(tool="list_documents", arguments={}),
             ToolCall(tool="search_documents", arguments={"top_k": 3, "query": "a"}),     # same JSON once sorted
             ToolCall(tool="search_documents", arguments={"query": "b"})]
    out = analyse_tool_calls(calls)
    assert [(c.call_index, c.disposition.value, c.duplicate_of) for c in out] == \
        [(0, "valid", None), (2, "duplicate", 0), (3, "valid", None)]


def test_tool_call_budget_drops_later_calls():
    calls = [ToolCall(tool="list_documents", arguments={"device_category": str(i)}) for i in range(5)] + \
            [ToolCall(tool="search_documents", arguments={"query": "kept"}),
             ToolCall(tool="search_documents", arguments={"query": "dropped"})]
    out = analyse_tool_calls(calls)
    assert PRODUCTION_MAX_TOOL_CALLS == 6
    assert [(c.call_index, c.disposition.value) for c in out] == [(5, "valid"), (6, "over_budget")]


def test_mirror_has_no_float_surprises():
    clean, _ = validate_search_arguments({"query": "q", "min_score": "1"})
    assert clean["min_score"] == 1.0 and isinstance(clean["min_score"], float) and not math.isnan(clean["min_score"])
