"""Stage 8.3: the English and Arabic reviewer instructions state the same requirements, and every documented
command exists. Markers are technical tokens that must appear verbatim in both language versions."""
import re
from pathlib import Path

import pytest

from ai.evaluation.xling.__main__ import main

DOC = (Path(__file__).resolve().parents[1] / "review" / "REVIEWER_INSTRUCTIONS.md").read_text(encoding="utf-8")
EN, AR = DOC.split("# تعليمات المراجعين", 1)
MARKERS = ["ai_assisted_human_validated", "human_authored", "I accept responsibility for this final query",
           "evidence_checked", "final_dialect", "final_query_text", "flags_acknowledged", "query_validation.csv",
           "gold_page_decisions.csv", "negative_decisions.csv", "query_approval.csv", "provenance.json",
           "P06-CLINICAL-SCOPE", "P09-MODEL-NAMING", "N03-AMBIGUOUS-DEVICE", "N04-AMBIGUOUS-GENERIC",
           "clean_negative", "exclude", "confirm", "reclassify", "equivalent_to_en", "natural", "native_arabic",
           "biomedical_role", "REV-07", "export_manifest.json", "reviewer_alias", "evaluation-private",
           "CSV UTF-8", "Windows-1256"]


@pytest.mark.parametrize("marker", MARKERS)
def test_both_language_versions_state_the_requirement(marker):
    assert marker in EN and marker in AR, marker


def test_sections_mirror_each_other():
    en = re.findall(r"^## (\d+)\. ", EN, re.M)
    ar = re.findall(r"^## A(\d+)\. ", AR, re.M)
    assert en == ar == [str(i) for i in range(1, 11)]


def test_no_ai_recommendation_is_enough_in_both():
    assert "proposal, not evidence" in EN and "اقتراح وليس دليلًا" in AR


def test_documented_commands_exist(capsys):
    for command in sorted(set(re.findall(r"\b(review-[a-z-]+|dataset-readiness)\b", DOC))):
        with pytest.raises(SystemExit) as exc:
            main([command, "--help"])
        assert exc.value.code == 0, command
