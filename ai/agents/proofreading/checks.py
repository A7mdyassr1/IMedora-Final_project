"""
Deterministic proofreading checks (no language model): the same input always gives the same findings.

They cover what code can decide reliably, following the native-Arabic proofreading checklist
(ai/evaluation/xling/governance/STAGE-8.4-reviewer-onboarding-v1.md, section 10):

  TOK   technical tokens (`code`) present in one language version and missing in the other   (checklist 4)
  NUM   numbers in the English prose missing from the Arabic prose (requirement lost or changed)  (checklist 1, 5)
  LST   different number of list items                                                            (checklist 1)
  EMP   different number of bold (emphasised) passages                                            (checklist 1)
  BIDI  invisible direction / control characters                                                  (checklist 4)
  PUNC  Latin , ; ? directly after Arabic text instead of ، ؛ ؟                                   (checklist 5)
  DIG   Western and Arabic-Indic digits mixed in one Arabic section                               (checklist 5)
  TERM  a role term used in the English section with no approved Arabic rendering in A-section    (checklist 2)

A check finding is a PROPOSAL like any other: a section may differ on purpose (A10 summarises section 10),
and only the human proofreader decides.
"""
import re
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from ai.agents.proofreading.source import SectionPair
from ai.models.proofreading import (
    MAX_WORDING_CHARS, Confidence, FindingCategory, FindingOrigin, ProofreadingFinding,
)

# Bidirectional formatting and other invisible characters that change how RTL text displays.
BIDI_CONTROLS = frozenset("؜‎‏‪‫‬‭‮⁦⁧⁨⁩​﻿")
ARABIC_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
TASHKEEL = re.compile(r"[ً-ْٰـ]")  # harakat, superscript alef, tatweel

CODE_SPAN = re.compile(r"`([^`\n]+)`")
LIST_ITEM = re.compile(r"^\s*(?:\d+\.|[-*])\s+\S", re.M)
LIST_MARKER = re.compile(r"^\s*(?:\d+\.|[-*])\s+", re.M)
NUMBER = re.compile(r"\d+(?:[.:/]\d+)*")
LATIN_PUNCT_AFTER_ARABIC = re.compile(r"([؀-ۿ])([,;?])")
ARABIC_PUNCT = {",": "،", ";": "؛", "?": "؟"}

# Checklist item 2: approved Arabic renderings of the role terms. Patterns match after tashkeel removal and
# allow Arabic prefixes / suffixes (ال، لل، و، ب ...).
TERMS: Tuple[Tuple[str, re.Pattern, re.Pattern, str], ...] = (
    ("gold reviewer", re.compile(r"\bgold reviewers?\b", re.I), re.compile(r"مراجع\S*\s+\S*ذهبي"), "المراجع الذهبي"),
    ("gold page", re.compile(r"\bgold pages?\b", re.I), re.compile(r"صفح\S*\s+\S*ذهبي"), "الصفحة الذهبية"),
    ("validator", re.compile(r"\bvalidators?\b", re.I), re.compile(r"متحقق"), "المتحقق"),
    ("approver", re.compile(r"\bapprovers?\b", re.I), re.compile(r"موافق|مراجع"), "الموافق / المراجع"),
    ("coordinator", re.compile(r"\bcoordinators?\b", re.I), re.compile(r"منسق"), "المنسق"),
)

Finding = ProofreadingFinding


def strip_code(text: str) -> str:
    return CODE_SPAN.sub(" ", text)


def normalise_arabic(text: str) -> str:
    return TASHKEEL.sub("", text)


def _prose_numbers(text: str) -> List[str]:
    prose = LIST_MARKER.sub("", strip_code(text)).translate(ARABIC_INDIC)
    return NUMBER.findall(prose)


def _short(items: Iterable[str], limit: int = 8) -> str:
    items = list(items)
    shown = ", ".join(items[:limit])
    return shown + (f" (+{len(items) - limit} more)" if len(items) > limit else "")


def _finding(pair: SectionPair, prefix: str, index: int, category: FindingCategory, explanation: str,
             confidence: Confidence, line: Optional[int] = None, current: Optional[str] = None,
             suggested: Optional[str] = None) -> Finding:
    line = line or pair.arabic.line
    return Finding(issue_id=f"{prefix}-{pair.section_id}-{index:02d}", section=pair.section_id,
                   location=f"{pair.section_id} (line {line})", line=line, category=category,
                   origin=FindingOrigin.AUTOMATED_CHECK, current_wording=current, suggested_wording=suggested,
                   explanation=explanation[:800], confidence=confidence)


def check_tokens(pair: SectionPair) -> List[Finding]:
    en_tokens = list(dict.fromkeys(CODE_SPAN.findall(pair.english.text)))
    ar_tokens = list(dict.fromkeys(CODE_SPAN.findall(pair.arabic.text)))
    missing = [t for t in en_tokens if t not in pair.arabic.text]
    extra = [t for t in ar_tokens if t not in pair.english.text]
    out: List[Finding] = []
    if missing:
        out.append(_finding(
            pair, "TOK", len(out) + 1, FindingCategory.TRANSLATION_FIDELITY,
            f"Section {pair.number} names {len(missing)} technical token(s) that section {pair.section_id} does not "
            f"contain: {_short(missing)}. Either the Arabic text omits a requirement or a command, or it refers "
            f"to the English section on purpose; technical tokens must stay in Latin script, verbatim.",
            Confidence.MEDIUM))
    if extra:
        out.append(_finding(
            pair, "TOK", len(out) + 1, FindingCategory.TRANSLATION_FIDELITY,
            f"Section {pair.section_id} contains technical token(s) that section {pair.number} does not: "
            f"{_short(extra)}. The Arabic text may add something the English does not say.",
            Confidence.MEDIUM))
    return out


def check_numbers(pair: SectionPair) -> List[Finding]:
    en, ar = _prose_numbers(pair.english.text), set(_prose_numbers(pair.arabic.text))
    missing = list(dict.fromkeys(n for n in en if n not in ar))
    if not missing:
        return []
    return [_finding(
        pair, "NUM", 1, FindingCategory.TRANSLATION_FIDELITY,
        f"Number(s) in the English prose of section {pair.number} not found in {pair.section_id}: "
        f"{_short(missing)}. Check that no count, stage or limit was lost or changed (a number written as a "
        f"word in Arabic is fine).", Confidence.MEDIUM)]


def check_lists(pair: SectionPair) -> List[Finding]:
    en, ar = len(LIST_ITEM.findall(pair.english.body)), len(LIST_ITEM.findall(pair.arabic.body))
    if en == ar:
        return []
    return [_finding(
        pair, "LST", 1, FindingCategory.TRANSLATION_FIDELITY,
        f"Section {pair.number} has {en} list item(s), {pair.section_id} has {ar}. Steps or rules may have been "
        f"merged or dropped - or a wrapped line that starts with '-' or a number renders as a list item in one "
        f"version.", Confidence.LOW)]


def check_emphasis(pair: SectionPair) -> List[Finding]:
    en, ar = pair.english.text.count("**") // 2, pair.arabic.text.count("**") // 2
    if en == ar:
        return []
    return [_finding(
        pair, "EMP", 1, FindingCategory.RTL_FORMATTING,
        f"Section {pair.number} emphasises {en} passage(s) in bold, {pair.section_id} emphasises {ar}. The Arabic "
        f"reader may weigh the requirements differently.", Confidence.LOW)]


def check_bidi(pair: SectionPair) -> List[Finding]:
    out: List[Finding] = []
    for section, which in ((pair.arabic, pair.section_id), (pair.english, f"section {pair.number}")):
        text = section.text
        for offset, char in enumerate(text):
            if char in BIDI_CONTROLS:
                line = section.line_of(offset)
                out.append(_finding(
                    pair, "BIDI", len(out) + 1, FindingCategory.RTL_FORMATTING,
                    f"Invisible control character U+{ord(char):04X} in {which} (line {line}). It changes how "
                    f"mixed Arabic / Latin text is displayed or copied and should be removed.",
                    Confidence.HIGH, line=line))
                if len(out) >= 5:
                    return out
    return out


def check_punctuation(pair: SectionPair) -> List[Finding]:
    text = pair.arabic.text
    prose = CODE_SPAN.sub(lambda m: " " * len(m.group(0)), text)  # same offsets, code spans blanked
    out: List[Finding] = []
    for match in LATIN_PUNCT_AFTER_ARABIC.finditer(prose):
        start = match.start()
        while start > 0 and not prose[start - 1].isspace():  # the word before the mark, never across a line
            start -= 1
        current: Optional[str] = text[start:match.end()]
        suggested: Optional[str] = current[:-1] + ARABIC_PUNCT[match.group(2)]
        if len(current) > MAX_WORDING_CHARS:  # a run with no space: report the place, quote nothing
            current = suggested = None
        out.append(_finding(
            pair, "PUNC", len(out) + 1, FindingCategory.LANGUAGE_QUALITY,
            f"Latin '{match.group(2)}' after Arabic text; Arabic prose uses '{ARABIC_PUNCT[match.group(2)]}'.",
            Confidence.MEDIUM, line=pair.arabic.line_of(match.start()), current=current, suggested=suggested))
        if len(out) >= 5:
            break
    return out


def check_digits(pair: SectionPair) -> List[Finding]:
    prose = strip_code(pair.arabic.text)
    western = bool(re.search(r"[0-9]", prose))
    eastern = bool(re.search(r"[٠-٩۰-۹]", prose))
    if not (western and eastern):
        return []
    return [_finding(
        pair, "DIG", 1, FindingCategory.LANGUAGE_QUALITY,
        f"{pair.section_id} mixes Western (0-9) and Arabic-Indic (٠-٩) digits. Use one system consistently; "
        f"identifiers, dates and timestamps stay in ISO form.", Confidence.MEDIUM)]


def check_terminology(pair: SectionPair) -> List[Finding]:
    arabic = normalise_arabic(pair.arabic.text)
    out: List[Finding] = []
    for name, english, rendering, expected in TERMS:
        if not english.search(pair.english.text) or rendering.search(arabic):
            continue
        out.append(_finding(
            pair, "TERM", len(out) + 1, FindingCategory.TERMINOLOGY,
            f"Section {pair.number} uses the role term '{name}', but {pair.section_id} contains none of its approved "
            f"Arabic renderings ({expected}). Check the term is translated, and consistently.", Confidence.MEDIUM))
    return out


CHECKS: Tuple[Callable[[SectionPair], List[Finding]], ...] = (
    check_tokens, check_numbers, check_lists, check_emphasis, check_bidi, check_punctuation, check_digits,
    check_terminology,
)


def run_checks(pairs: Iterable[SectionPair]) -> List[Finding]:
    findings: List[Finding] = []
    for pair in pairs:
        for check in CHECKS:
            findings.extend(check(pair))
    return findings


def counts_by_prefix(findings: Iterable[Finding]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for f in findings:
        prefix = f.issue_id.split("-", 1)[0]
        counts[prefix] = counts.get(prefix, 0) + 1
    return counts
