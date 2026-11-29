"""
Context-window budget (AI-12 Phase 2): every prompt sent to the model must fit its context window together with the
reserved answer length.

No tokenizer is installed for the local models, so token counts are ESTIMATED, conservatively, from measurements of
Qwen3-4B-Instruct-2507 on Ollama 0.40.19 (2026-11-28, prompt_tokens reported by the server; final safety review):

    rule (applied in this order)                                    measured -> estimate/actual
    a "word" (no whitespace) >= 16 chars that keeps switching       base64 1.35, UUIDs 1.13-1.14, random mixed
      between lower/upper/digit (hashes, base64, UUIDs): 1 token      case 1.35-1.50
      per character
    Arabic-script runs: Arabic-Indic / Persian digits 2.5 tokens    Arabic-Indic digits 1.10-1.24, Persian 1.15,
      each; a word with diacritics or tatweel 1 per character;       diacritics 1.12-1.17, prose 1.17-1.23,
      other Arabic letters 2.4 characters per token                  mixed Arabic/English 1.24, RTL marks 1.12
    ASCII letters: per run, max(1, length / 3.4); a run longer than English prose 1.36-1.99, lowercase random 1.30,
      24 letters (not a word) length / 1.4                           repeated letters 5.7
    ASCII digits: 1 token each (Qwen splits digits), plus 1 for a    numbers/ids/dates 1.20, decimals/phones 1.04,
      space before a digit                                           CSV 1.05, markdown table 1.12
    ASCII punctuation: per run, max(1, length / 2)                   punctuation 1.41, URLs/code 1.35, JSON 1.35
    whitespace: one space before a word is free (" word" is one      newlines/tabs 1.25
      token); other spaces 3.2 per token; newline/tab/CR 0.75 each
    other scripts: letters and digits 1 token per character,         CJK 1.80, Cyrillic 3.18, Greek/Hebrew/
      symbols and emoji 2 per character                              Devanagari 1.13, emoji 1.69-1.75
    the real pipeline prompts (planner, round 2 with tool results,   1.36 - 1.51
      answer, English and Arabic)

33 samples were measured (21 calibration + 12 held out): the estimate was above the real count for every one (lowest
1.04). It is NOT exact: another model or tokenizer counts differently - the safety margin and LLM_CONTEXT_TOKENS (set
it to the server's real context length) are there for that, and a server that rejects an oversized request still
fails safely (HTTP 400 -> "unavailable").

    prompt limit = LLM_CONTEXT_TOKENS - LLM_MAX_TOKENS (reserved for the answer) - safety margin (3%, at least 256)
"""
import math
import re
from dataclasses import dataclass
from typing import Any, Optional

from ai.services.llm.errors import CAUSE_PROMPT_BUDGET, LLMError

MESSAGE_OVERHEAD_TOKENS = 16      # chat template around system + user messages (measured: 13)
MIN_SAFETY_TOKENS = 256
SAFETY_FRACTION = 0.03
MIN_PROMPT_TOKENS = 1024          # a context smaller than answer + this cannot hold the assistant's instructions

LETTER_CHARS_PER_TOKEN = 3.4
LONG_LETTER_RUN = 24
LONG_RUN_CHARS_PER_TOKEN = 1.4
PUNCT_CHARS_PER_TOKEN = 2.0
SPACE_CHARS_PER_TOKEN = 3.2
CONTROL_WHITESPACE_TOKENS = 0.75
ARABIC_CHARS_PER_TOKEN = 2.4
ARABIC_DIGIT_TOKENS = 2.5
OTHER_SYMBOL_TOKENS = 2.0
IRREGULAR_MIN_LENGTH, IRREGULAR_MIN_ALNUM, IRREGULAR_RATIO = 16, 12, 0.3

_ARABIC_RUN = re.compile("[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]+")
_ARABIC_MARK = re.compile("[\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")     # diacritics and tatweel
_ARABIC_DIGIT = re.compile("[\u0660-\u0669\u06f0-\u06f9]")
_SEGMENT = re.compile(r"\s+|[A-Za-z]+|[0-9]|[!-/:-@\[-`{-~]+|.", re.S)
_WORD = re.compile(r"\S+")


class PromptBudgetExceeded(LLMError):
    """A prompt would not fit the model's context window with the reserved answer length. Never sent."""
    cause = CAUSE_PROMPT_BUDGET


def _irregular(word: str) -> bool:
    """A long run that keeps switching between lower case, upper case and digits (base64, hashes, UUIDs)."""
    if len(word) < IRREGULAR_MIN_LENGTH:
        return False
    alnum = [c for c in word if c.isascii() and c.isalnum()]
    if len(alnum) < IRREGULAR_MIN_ALNUM:
        return False

    def kind(c: str) -> str:
        return "d" if c.isdigit() else ("u" if c.isupper() else "l")
    changes = sum(1 for a, b in zip(alnum, alnum[1:]) if kind(a) != kind(b))
    return changes / len(alnum) >= IRREGULAR_RATIO


def estimate_tokens(text: Optional[str]) -> int:
    """A conservative token estimate for `text` (the rules and their measurements are in the module docstring)."""
    if not text:
        return 0
    total = 0.0
    kept, position = [], 0
    for word in _WORD.finditer(text):                       # 1. irregular words: one token per character
        if _irregular(word.group()):
            kept.append(text[position:word.start()])
            total += len(word.group())
            position = word.end()
    kept.append(text[position:])
    text = "".join(kept)  # the pieces keep their own surrounding whitespace
    others, position = [], 0
    for run in _ARABIC_RUN.finditer(text):                  # 2. Arabic script
        others.append(text[position:run.start()])
        word = run.group()
        digits = len(_ARABIC_DIGIT.findall(word))
        letters = _ARABIC_DIGIT.sub("", word) if digits else word
        total += digits * ARABIC_DIGIT_TOKENS
        if letters:
            total += len(letters) if _ARABIC_MARK.search(letters) else len(letters) / ARABIC_CHARS_PER_TOKEN
        position = run.end()
    others.append(text[position:])
    for part in others:                                     # 3. everything else
        segments = _SEGMENT.findall(part)
        for i, segment in enumerate(segments):
            first = segment[0]
            following = segments[i + 1][:1] if i + 1 < len(segments) else ""
            if segment.isspace():
                controls = sum(1 for ch in segment if ch != " ")
                free = 1 if segment == " " and following.isascii() and following.isalpha() else 0
                total += (controls * CONTROL_WHITESPACE_TOKENS + (len(segment) - controls - free) / SPACE_CHARS_PER_TOKEN
                          + (1.0 if following.isdigit() else 0.0))
            elif first.isascii() and first.isalpha():
                per = LONG_RUN_CHARS_PER_TOKEN if len(segment) > LONG_LETTER_RUN else LETTER_CHARS_PER_TOKEN
                total += max(1.0, len(segment) / per)
            elif first.isascii() and first.isdigit():
                total += 1.0
            elif first.isascii():
                total += max(1.0, len(segment) / PUNCT_CHARS_PER_TOKEN)
            else:
                total += 1.0 if (first.isalpha() or first.isdigit()) else OTHER_SYMBOL_TOKENS
    return math.ceil(total)


@dataclass(frozen=True)
class ContextBudget:
    """The token budget of ONE model call: what the prompt (system + user message) may use."""
    context_tokens: int = 8192
    output_tokens: int = 1024
    safety_tokens: int = MIN_SAFETY_TOKENS

    def __post_init__(self) -> None:
        if self.output_tokens < 1 or self.safety_tokens < 0:
            raise ValueError("output and safety reservations must be positive")
        if self.context_tokens - self.output_tokens - self.safety_tokens < MIN_PROMPT_TOKENS:
            raise ValueError(f"the context window ({self.context_tokens} tokens) leaves fewer than {MIN_PROMPT_TOKENS} "
                             f"tokens for the prompt after {self.output_tokens} reserved answer tokens")

    @classmethod
    def for_context(cls, context_tokens: int, output_tokens: int) -> "ContextBudget":
        return cls(context_tokens, output_tokens, max(MIN_SAFETY_TOKENS, int(context_tokens * SAFETY_FRACTION)))

    @classmethod
    def from_settings(cls, settings: Any = None) -> "ContextBudget":
        if settings is None:
            from ai.config import get_settings
            settings = get_settings()
        return cls.for_context(settings.llm_context_tokens, settings.llm_max_tokens)

    @property
    def prompt_limit(self) -> int:
        return self.context_tokens - self.output_tokens - self.safety_tokens

    def measure(self, prompt: str, system: Optional[str] = None) -> int:
        return estimate_tokens(prompt) + estimate_tokens(system) + MESSAGE_OVERHEAD_TOKENS

    def fits(self, prompt: str, system: Optional[str] = None) -> bool:
        return self.measure(prompt, system) <= self.prompt_limit

    def ensure(self, prompt: str, system: Optional[str] = None, what: str = "the prompt") -> None:
        measured = self.measure(prompt, system)
        if measured > self.prompt_limit:
            raise PromptBudgetExceeded(
                f"{what} needs about {measured} tokens, but {self.prompt_limit} fit the model's context "
                f"({self.context_tokens} tokens, {self.output_tokens} reserved for the answer); it was not sent.")
