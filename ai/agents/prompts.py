"""Prompt text lives in ai/prompts/<agent>/<name>.md, so the wording can be reviewed and changed without touching code."""
from functools import lru_cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


@lru_cache
def load_prompt(agent: str, name: str) -> str:
    return (PROMPTS_DIR / agent / f"{name}.md").read_text(encoding="utf-8").strip()
