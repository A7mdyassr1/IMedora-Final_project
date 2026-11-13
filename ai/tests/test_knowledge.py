"""
Phase AI-5 tests: general device knowledge base + tools.

Run with:
    python -m pytest ai/tests/test_knowledge.py -v
"""
import json

import pytest

from ai.config import get_settings
from ai.models.knowledge import KNOWLEDGE_LABEL
from ai.services.data import mock_dataset
from ai.services.data.mock_provider import MockDataProvider
from ai.services.knowledge.knowledge_base import KnowledgeBase
from ai.tools.registry import build_registry


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.from_directory(get_settings().knowledge_path)


@pytest.fixture
def registry():
    return build_registry(MockDataProvider(), allow_unscoped_calls=True)


def test_every_json_file_loads(kb):
    files = list(get_settings().knowledge_path.glob("*.json"))
    assert len(files) >= 10
    assert len(kb.categories()) == len(files)  # none silently skipped as invalid


def test_every_device_category_in_the_mock_dataset_has_knowledge(kb):
    for dev in mock_dataset.DEVICES.values():
        assert kb.get(dev["category"]) is not None, f"no knowledge for {dev['category']}"


@pytest.mark.parametrize("name,expected", [
    ("CT", "CT Scanner"), ("ct scanner", "CT Scanner"), ("CT_Scanner", "CT Scanner"),
    ("anaesthesia machine", "Anesthesia Machine"), ("x ray machine", "X-Ray Machine"),
    ("IV pump", "Infusion Pump"), ("  Ventilator ", "Ventilator"),
])
def test_names_and_aliases_resolve(kb, name, expected):
    assert kb.get(name).category == expected


def test_unknown_or_empty_name_is_none_not_a_guess(kb):
    assert kb.get("flux capacitor") is None
    assert kb.get("") is None
    assert kb.get("   ") is None


def test_entries_are_complete(kb):
    for cat in kb.categories():
        e = kb.get(cat)
        assert e.description and e.intended_use
        assert len(e.key_components) >= 3 and len(e.routine_checks) >= 3 and len(e.safety_notes) >= 2
        assert len(e.common_issues) >= 3
        assert all(i.typical_causes and i.first_checks for i in e.common_issues)


def test_search_finds_the_right_device(kb):
    top = kb.search("occlusion alarm")[0]
    assert top.category == "Infusion Pump"
    assert kb.search("helium cold head")[0].category == "MRI Scanner"


def test_search_with_no_usable_words_or_no_match_is_empty(kb):
    assert kb.search("") == []
    assert kb.search("the of and") == []
    assert kb.search("xylophone") == []


def test_invalid_file_is_skipped_but_valid_ones_still_load(tmp_path):
    good = json.loads((get_settings().knowledge_path / "ventilator.json").read_text(encoding="utf-8"))
    (tmp_path / "ventilator.json").write_text(json.dumps(good), encoding="utf-8")
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "incomplete.json").write_text(json.dumps({"category": "Toaster"}), encoding="utf-8")
    assert KnowledgeBase.from_directory(tmp_path).categories() == ["Ventilator"]


def test_missing_directory_gives_an_empty_knowledge_base(tmp_path):
    assert KnowledgeBase.from_directory(tmp_path / "nope").categories() == []


# ---- tools ----
def test_get_device_knowledge_tool_is_labeled_general_knowledge(registry):
    res = registry.call("get_device_knowledge", category="Ventilator")
    assert res.success is True and res.data["found"] is True
    assert res.data["source_type"] == "general_knowledge"
    assert res.data["label"] == KNOWLEDGE_LABEL
    assert res.data["item"]["category"] == "Ventilator"


def test_unknown_category_is_found_false_and_lists_what_exists(registry):
    res = registry.call("get_device_knowledge", category="Time Machine")
    assert res.success is True and res.data["found"] is False and res.data["item"] is None
    assert "Ventilator" in res.data["available_categories"]


def test_search_and_list_tools(registry):
    res = registry.call("search_device_knowledge", query="battery")
    assert res.success is True and res.data["count"] >= 1
    assert res.data["source_type"] == "general_knowledge"
    empty = registry.call("search_device_knowledge", query="xylophone")
    assert empty.data["count"] == 0 and "No general knowledge" in empty.data["message"]
    cats = registry.call("list_knowledge_categories")
    assert cats.data["count"] == len(cats.data["items"]) >= 10
