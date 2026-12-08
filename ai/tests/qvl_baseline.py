"""
QVL v1 baseline: the outcome distribution over the existing grounding regression fixtures.

An opt-in pytest plugin (not a test module; nothing changes when it is not loaded). It records every GroundingResult
the grounding tests produce, applies the QVL grounding rules (ai/quality/gate.py `grounding_rules`) and the outcome
policy, and prints the distribution at the end of the run. Scope and issue rules are not part of this baseline: the
fixtures are grounder-level (synthetic evidence, no AI-9 session).

    python -m pytest ai/tests/test_grounding.py ai/tests/test_grounding_ai102.py ai/tests/test_grounding_ai103.py \
        ai/tests/test_grounding_ai104.py ai/tests/test_grounding_chatbot.py ai/tests/test_grounding_regressions.py \
        ai/tests/test_grounding_tools.py -q -p ai.tests.qvl_baseline

Set QVL_BASELINE_OUT=<file.json> to also write the counts (outcomes and rule ids only - no reply text).
"""
import json
import os
from collections import Counter
from typing import Any, Dict

import pytest

_outcomes: Counter = Counter()
_rules: Counter = Counter()
_per_file: Dict[str, Counter] = {}


@pytest.fixture(autouse=True)
def _qvl_record_grounding(request: Any, monkeypatch: Any) -> None:
    from ai.grounding.grounder import Grounder
    from ai.quality.gate import grounding_rules
    from ai.quality.rules import outcome_of

    original = Grounder.ground
    module = request.node.fspath.basename if hasattr(request.node, "fspath") else "?"

    def recording(self: Any, *args: Any, **kwargs: Any) -> Any:
        result = original(self, *args, **kwargs)
        rules, _, _ = grounding_rules(result)
        outcome = outcome_of(rules).value
        _outcomes[outcome] += 1
        _rules.update(rules)
        _per_file.setdefault(module, Counter())[outcome] += 1
        return result

    monkeypatch.setattr(Grounder, "ground", recording)


def pytest_terminal_summary(terminalreporter: Any) -> None:
    total = sum(_outcomes.values())
    if not total:
        return
    tr = terminalreporter
    tr.section("QVL v1 baseline (grounding fixtures)")
    for outcome in ("PASS", "REVIEW_REQUIRED", "BLOCK"):
        tr.write_line(f"{outcome:16} {_outcomes[outcome]:5}  ({100 * _outcomes[outcome] / total:.1f}%)")
    tr.write_line(f"{'total':16} {total:5}")
    tr.write_line("rules: " + ", ".join(f"{r}={n}" for r, n in sorted(_rules.items())))
    for name, counts in sorted(_per_file.items()):
        tr.write_line(f"  {name}: " + ", ".join(f"{o}={n}" for o, n in sorted(counts.items())))
    out = os.environ.get("QVL_BASELINE_OUT")
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            json.dump({"total": total, "outcomes": dict(_outcomes), "rules": dict(sorted(_rules.items())),
                       "per_file": {k: dict(v) for k, v in sorted(_per_file.items())}}, fh, indent=2)
