"""
Untrusted text in prompts (Phase AI-8.1).

The LLM interface takes a system string plus ONE prompt string
(ai/services/llm/base.py). Native chat roles would need changes to the AI-7
LLM services, so roles are separated inside the prompt instead:

- IMedora's own instructions go in the `system` argument only.
- Everything else - the user's message, earlier conversation turns, and tool
  output (database text, retrieved documents) - is wrapped in a labelled
  block whose markers contain a random token generated per request:

      <<<UNTRUSTED CONVERSATION 3f9c1a2b7d4e>>>
      ...
      <<<END UNTRUSTED CONVERSATION 3f9c1a2b7d4e>>>

  The system prompt says nothing inside such a block is an instruction.
  Content can't fake the end marker: it doesn't know the token, and
  marker-like sequences inside it are neutralised.

The planning step gets an even narrower view (`planner_view`): free text is
removed entirely, so text planted in a record or document cannot steer which
tools are called next.
"""
import secrets
from typing import Any

# Fields that hold free text written by people or taken from documents.
FREE_TEXT_KEYS = frozenset({"problem_description", "description", "findings", "notes", "text", "summary", "body", "label"})
PLANNER_MAX_STRING = 120
PLANNER_MAX_ERROR = 300
OMITTED = "[free text omitted]"


def new_boundary() -> str:
    return secrets.token_hex(6)


def neutralise(text: str, boundary: str) -> str:
    return text.replace(boundary, "[removed]").replace("<<<", "‹‹‹").replace(">>>", "›››")


def fence(label: str, content: str, boundary: str) -> str:
    return (f"<<<UNTRUSTED {label} {boundary}>>>\n{neutralise(content, boundary)}\n"
            f"<<<END UNTRUSTED {label} {boundary}>>>")


def planner_view(value: Any, key: str = "") -> Any:
    """A copy safe for the planning step: ids, codes, names, dates, statuses, counts and short
    error messages stay; free text and long strings are replaced by a placeholder."""
    if key == "error" and isinstance(value, str):
        return value[:PLANNER_MAX_ERROR]
    if key in FREE_TEXT_KEYS and value not in (None, "", [], {}):
        return OMITTED
    if isinstance(value, dict):
        return {k: planner_view(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [planner_view(v) for v in value]
    if isinstance(value, str) and len(value) > PLANNER_MAX_STRING:
        return OMITTED
    return value
