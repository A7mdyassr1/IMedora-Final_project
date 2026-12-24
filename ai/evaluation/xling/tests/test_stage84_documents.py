"""Stage 8.4 governance documents: every cited test exists unambiguously, no readiness or human-review claim is made,
the dry run is never presented as a human evaluation, and no alias-shaped identifier other than documented examples,
test fixtures and technical names appears (no reviewer identity is invented)."""
import re
from pathlib import Path

import pytest

XLING = Path(__file__).resolve().parents[1]
DOCS = ["STAGE-8.4-reviewer-onboarding-v1.md", "STAGE-8.4-technical-readiness-v1.md"]
SOURCES = {p.name: p.read_text(encoding="utf-8") for p in (XLING / "tests").glob("test_*.py")}
ALIAS_SHAPED = re.compile(r"\b[A-Z][A-Z0-9]{0,7}-[0-9]{2,4}\b")              # review_workflow.PSEUDONYM_RE, unanchored
ALLOWED = re.compile(r"^(REV-07|TST-\d+|V-\d{3}|SHA-256|AI-10)$")    # example, fixtures, dry-run versions, tech names


def _text(name):
    return (XLING / "governance" / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", DOCS)
def test_every_cited_test_exists_and_is_unambiguous(name):
    cited = re.findall(r"`(test_[a-z0-9_]+\.py)?::(test_[a-z0-9_]+)`", _text(name))
    assert cited
    for file_name, test in cited:
        where = [f for f, src in SOURCES.items() if re.search(rf"^def {test}\(", src, re.M)]
        assert len(where) == 1, (test, where)
        if file_name:
            assert where == [file_name], (file_name, test)


@pytest.mark.parametrize("name", DOCS)
def test_no_review_or_readiness_claim(name):
    text = _text(name)
    assert "NOT human-reviewed and NOT evaluation-ready" in text
    assert not re.search(r"(?i)\b(is|are) (now )?(evaluation[- ]ready|human[- ]reviewed)\b", text)


def test_the_readiness_report_states_every_status_and_never_calls_the_dry_run_a_review():
    text = _text("STAGE-8.4-technical-readiness-v1.md")
    for status in ("VERIFIED", "PARTIAL", "NOT VERIFIED", "DEFECTIVE", "BLOCKED", "HUMAN DECISION"):
        assert status in text
    assert "not a human evaluation" in text


@pytest.mark.parametrize("name", DOCS)
def test_no_invented_reviewer_identity(name):
    found = sorted({m for m in ALIAS_SHAPED.findall(_text(name)) if not ALLOWED.match(m)})
    assert found == []
