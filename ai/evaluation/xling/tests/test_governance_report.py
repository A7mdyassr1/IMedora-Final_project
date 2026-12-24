"""Stage 8.3: the governance report cites only tests that exist and never claims the dataset is reviewed or ready."""
import re
from pathlib import Path

XLING = Path(__file__).resolve().parents[1]
REPORT = (XLING / "governance" / "STAGE-8.3-governance-readiness-v1.md").read_text(encoding="utf-8")
SOURCES = {p.name: p.read_text(encoding="utf-8") for p in (XLING / "tests").glob("test_*.py")}


def _defined_in(name):
    return [f for f, src in SOURCES.items() if re.search(rf"^def {name}\(", src, re.M)]


def test_every_cited_test_exists_and_is_unambiguous():
    cited = re.findall(r"`(test_[a-z0-9_]+\.py)?::(test_[a-z0-9_]+)`", REPORT)
    assert len(cited) >= 30
    for file_name, name in cited:
        where = _defined_in(name)
        assert len(where) == 1, (name, where)                            # bare citations must be unique
        if file_name:
            assert where == [file_name], (file_name, name)


def test_report_never_claims_review_or_readiness():
    assert "NOT human-reviewed and NOT evaluation-ready" in REPORT
    for status in ("VERIFIED", "PARTIAL", "NOT VERIFIED", "HUMAN DECISION", "BLOCKED"):
        assert status in REPORT
