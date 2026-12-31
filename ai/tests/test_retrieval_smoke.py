"""The retrieval smoke check counts correctly and labels itself as a smoke check (no model needed)."""
from types import SimpleNamespace

from ai.evaluation import retrieval_smoke
from ai.evaluation.retrieval_smoke import SMOKE_TOPICS, run_smoke


class _Retriever:
    """English queries find the expected document; Arabic queries find the first topic's document."""
    def __init__(self):
        self.expected = {en: doc for _, doc, en, _ in SMOKE_TOPICS}

    def retrieve(self, query, top_k=5):
        doc = self.expected.get(query, SMOKE_TOPICS[0][1])
        return [SimpleNamespace(document_id=doc, score=0.9), SimpleNamespace(document_id="other", score=0.5)]


def test_counts_and_labels():
    result = run_smoke(_Retriever(), top_k=5, embedder_id="fake")
    assert result["kind"] == "smoke_check" and "not evidence" in result["notice"]
    assert result["top1_as_expected"] == {"en": 8, "ar": 1, "out_of": 8}
    assert result["en_ar_same_top_document"] == {"topics": 1, "out_of": 8} and result["queries"] == 16


def test_queries_are_not_taken_from_the_frozen_datasets():
    import json
    from pathlib import Path
    frozen = Path(retrieval_smoke.__file__).parent / "xling" / "datasets"
    text = "".join(p.read_text(encoding="utf-8") for p in frozen.rglob("*.json"))
    for _, _, english, arabic in SMOKE_TOPICS:
        assert json.dumps(english)[1:-1] not in text and arabic not in text
