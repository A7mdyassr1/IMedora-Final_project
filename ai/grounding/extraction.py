"""
Claim extraction (Phase AI-10): split a reply into sentences and pull out the facts that can be checked in code.

A "claim" is a sentence; its checkable atoms are dates, times, numbers (with units and percentages), identifiers,
record attributes (status, risk level, priority, QA result), calculations written in the reply, citations (a
document, a page, "according to the records") and absence statements ("there are no open tickets").

This is deliberately deterministic and conservative: it does not try to understand free prose. A sentence with no
checkable atom is not treated as a fact claim (see the limitations in ai/README.md).
"""
import re
from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional, Sequence, Set, Tuple

from ai.grounding.units import UNIT_AFTER_NUMBER, UNIT_DENOMINATOR, canonical, compound


def _rx(pattern: str, flags: int = 0) -> "re.Pattern[str]":
    """AI-10.1: every extraction pattern is ASCII-only, so \\d is [0-9] and \\w is [A-Za-z0-9_]. Arabic-Indic digits
    (٠-٩), the Arabic decimal separator (٫) and percent sign (٪) are therefore never read as numbers or dates, even if
    the Arabic gate in grounder.py were bypassed."""
    return re.compile(pattern, flags | re.ASCII)


MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
_MONTH_RE = r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"

ISO_DATE = _rx(
    r"(?<![\d-])(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?\s?(Z|UTC|GMT|[+-]\d{2}:?\d{2})?)?(?![\d])")
SLASH_DATE = _rx(r"(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{4})(?![\d/])")
DAY_MONTH_YEAR = _rx(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+" + _MONTH_RE + r"\.?,?\s+(\d{4})\b", re.I)
MONTH_DAY_YEAR = _rx(r"\b" + _MONTH_RE + r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", re.I)
TIME = _rx(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?\s?(Z|UTC|GMT)?(?![\d:])", re.I)
UUID = _rx(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
CODE = _rx(r"(?<![\w-])[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+(?![\w-])")
PAGE = _rx(r"\b(?:pages?|pg\.?|pp?\.)\s*(\d{1,4})(?:\s*(?:-|–|to)\s*(\d{1,4}))?", re.I)
FILENAME = _rx(r"\b[\w\-]+\.(?:pdf|docx?|txt|md)\b", re.I)
QUOTED = _rx(r"[\"“]([^\"”]{3,120})[\"”]")
ARITH = _rx(
    r"(-?\d+(?:\.\d+)?)\s*([+\-−×x*/÷])\s*(-?\d+(?:\.\d+)?)\s*=\s*(-?\d+(?:\.\d+)?)")
SHARE_OF = _rx(
    # D10a: the share and its percentage must be in ONE clause - never across ";", "," or ":"
    r"\b(\d+(?:\.\d+)?)\s+(?:of|out of)\s+(?:the\s+|all\s+)?(\d+(?:\.\d+)?)\b[^.%\d;,:]{0,60}?(\d+(?:\.\d+)?)\s?%")
# D10c: a time given in a named local zone ("06:30 Cairo time", "10:00 EET") cannot be compared without a timezone
# database - it is left unchecked instead of being compared as if it were the record's own zone
NAMED_ZONE = re.compile(r"\s*(?:[A-Z][a-z]+\s+time\b|local time\b|(?:EET|EEST|CET|CEST|EST|EDT|CST|CDT|MST|MDT|PST|PDT|"
                        r"BST|IST|GST|AST|MSK)\b)")
PERCENT_OF = _rx(r"(\d+(?:\.\d+)?)\s?%\s*\(\s*(\d+(?:\.\d+)?)\s+(?:of|out of)\s+(\d+(?:\.\d+)?)\s*\)")
NUMBER = _rx(r"(?<![\w./:,])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?")

# Numbers written as words ("two years", "twenty-four hours", "one hundred and fifty minutes", "half an hour")
_ONES = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                    "sixteen seventeen eighteen nineteen".split(), 1)}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_WORD_VALUES = {**_ONES, **_TENS}
_SMALL = "(?:" + "|".join(sorted(_WORD_VALUES, key=len, reverse=True)) + ")"
WORD_NUMBER = _rx(
    rf"(?<![\w-])(?:(?P<half>half\s+an?)|(?:(?P<hundreds>{_SMALL}|a)[\s-]+hundred(?:(?:\s+and\s+|[\s-]+)(?P<rest>{_SMALL}"
    rf"(?:[\s-]+{_SMALL})?))?|(?P<small>{_SMALL}(?:[\s-]+{_SMALL})?))(?P<plus>\s+and\s+a\s+half)?)(?![A-Za-z0-9])", re.I)
ONE_AS_COUNT = _rx(r"\b(?:has|have|had|is|was|only|exactly|just|with|found|shows?|holds?|contains?)\s+$", re.I)
NUMBER_WORDS = frozenset(_WORD_VALUES) | {"hundred", "half"}


def _word_value(m: "re.Match[str]") -> Optional[float]:
    """The value of a WORD_NUMBER match; None when the words are not one number ("two three")."""
    if m.group("half"):
        return 0.5
    small = m.group("small") or m.group("rest")
    parts = re.split(r"[\s-]+", small.lower()) if small else []
    if len(parts) == 2 and not (parts[0] in _TENS and _ONES.get(parts[1], 10) < 10):
        return None
    hundreds = (m.group("hundreds") or "").lower()
    value = float(sum(_WORD_VALUES[p] for p in parts) + 100 * (1 if hundreds == "a" else _WORD_VALUES.get(hundreds, 0)))
    return value + 0.5 if m.group("plus") else value


def as_digits(text: str) -> str:
    """The text with its written numbers as digits, to look a value up in it. Never shown."""
    def digits(m: "re.Match[str]") -> str:
        value = _word_value(m)
        return m.group(0) if value is None else f"{value:g}"
    return WORD_NUMBER.sub(digits, text)


RECORD_PROVENANCE = _rx(
    r"\b(?:according to|based on|per|as (?:shown|recorded) in)\s+(?:the\s+|our\s+|your\s+|imedora(?:'s)?\s+|hospital\s+)*"
    r"(?:records?|database|system|data)\b"
    r"|\b(?:the\s+)?(?:records?|database|system)\s+(?:show|shows|indicate|indicates|state|states|says?|confirms?|lists?)\b"
    r"|\bi\s+(?:have\s+)?(?:checked|looked (?:it\s+)?up|verified|queried|searched)\b"
    r"|\bin\s+(?:the\s+)?(?:imedora\s+)?(?:system|database)\b", re.I)
DOC_WORDS = r"(?:manual|sop|document|guideline|guidance document|guide|ifu|handbook|instructions for use|datasheet|data sheet)s?"
DOC_PROVENANCE = _rx(
    r"\b(?:according to|per|based on|as (?:stated|described|specified|noted|given|shown|written) in)\s+"
    r"(?:the\s+|your\s+|this\s+|that\s+)?(?:[\w'\-]+\s+){0,4}?" + DOC_WORDS + r"\b"
    r"|\b(?:the\s+)?(?:[\w'\-]+\s+){0,3}?" + DOC_WORDS + r"\s+(?:says|states|recommends|specifies|requires|notes|"
    r"mentions|indicates|lists|describes)\b", re.I)
DOC_CONTEXT = _rx(r"\b" + DOC_WORDS + r"\b|\b(?:titled|entitled|called)\b", re.I)
USER_ATTRIBUTION = _rx(
    r"\b(?:you (?:said|mentioned|told|reported|wrote|noted|indicated|stated)|according to you|as you (?:said|mentioned|noted)"
    r"|you've (?:said|mentioned)|your (?:message|note|description))\b", re.I)
HEDGE = _rx(
    r"\b(?:typically|usually|generally|in general|commonly|common|often|normally|as a rule|recommended|recommend|"
    r"should|may|might|can be|most manufacturers|many manufacturers|tend to)\b", re.I)
DEICTIC = _rx(
    r"\b(?:this|that|your|our|the)\s+(?:device|devices|ticket|tickets|unit|machine|ventilator|monitor|pump|scanner|"
    r"analy[sz]er|defibrillator|part|parts|schedule|record|records|assessment|hospital|department|stock|inventory)\b",
    re.I)
RECORD_NOUN = r"(?:tickets?|devices?|records?|parts?|units?|assessments?|events?|calibrations?|inspections?)"
QUANTITY_BEFORE = _rx(r"(?<![\w-])\d+(?:\.\d+)?\s*%?(?![\w-])")
# AI-10.2: device types counted in hospital count claims ("12 ventilators in the ICU")
DEVICE_TYPE_NOUN = r"(?:ventilators?|monitors?|pumps?|scanners?|defibrillators?|machines?|analy[sz]ers?|ultrasounds?)"
DEVICE_TYPES = frozenset({"ventilator", "monitor", "pump", "scanner", "defibrillator", "machine", "analyzer",
                          "analyser", "ultrasound"})
COUNTED_NOUN = _rx(r"\s+(?:[a-z_-]+\s+){0,2}?(" + RECORD_NOUN + "|" + DEVICE_TYPE_NOUN + r")\b", re.I)
NUMBER_WITH_TYPE_NOUN = _rx(r"\b\d+\s+(?:[a-z_-]+\s+){0,2}?" + DEVICE_TYPE_NOUN + r"\b", re.I)
# what a count counts, singular ("3 open tickets" -> ticket); a count only matches a count of the same thing (D1)
NOUN_SINGULAR = {"tickets": "ticket", "devices": "device", "records": "record", "parts": "part", "units": "unit",
                 "assessments": "assessment", "events": "event", "calibrations": "calibration",
                 "inspections": "inspection", "items": "item", "pieces": "piece", "pcs": "piece",
                 "ventilators": "ventilator", "monitors": "monitor", "pumps": "pump", "scanners": "scanner",
                 "defibrillators": "defibrillator", "machines": "machine", "analyzers": "analyzer",
                 "analysers": "analyser", "ultrasounds": "ultrasound"}


def singular(word: Optional[str]) -> Optional[str]:
    if not word:
        return None
    word = word.lower()
    return NOUN_SINGULAR.get(word, word)
NUMBER_WITH_RECORD_NOUN = _rx(r"\b\d+\s+(?:[a-z_-]+\s+){0,2}?" + RECORD_NOUN + r"\b", re.I)

# qvl-1.1: "no X", "0 X", "do not have any X", "couldn't find any X"
_NONE_OF = (r"(?:(?<![\w.,-])(?:no|zero|0|none of the)\s+"
            r"|(?:\b(?:not|never|without|cannot)\b|n['’]t\b)[^.;,:]{0,30}?\bany\s+(?:of\s+the\s+)?)")
ABSENCE = _rx(
    _NONE_OF + r"((?:[a-z_-]+\s+){0,3}?)((?:inventory|stock|device|ticket|part) records?|tickets?|maintenance(?!\s+tickets?)(?:\s+(?:records?|history|events?))?|"
    r"service records?|records?|risk assessments?|assessments?|calibrations?|inspections?|qa records?|spare parts?|parts?|"
    r"stock|devices?|" + DEVICE_TYPE_NOUN + r"|equipment|documents?|manuals?|results?|schedules?)\b(?!\s+(?:longer|more than))", re.I)
ABSENCE_CATEGORY = [
    (_rx(r"ticket", re.I), "ticket"), (_rx(r"maintenance|service|schedule", re.I), "maintenance"),
    (_rx(r"risk|assessment", re.I), "risk"), (_rx(r"calibration|inspection|qa", re.I), "qa"),
    (_rx(r"part|stock|inventory", re.I), "inventory"),
    (_rx(r"device|equipment|" + DEVICE_TYPE_NOUN, re.I), "device"),
    (_rx(r"document|manual", re.I), "rag"),
]

# "The stock of batteries is 0", "out of stock", "no batteries in stock": about recorded quantities
ZERO_STOCK = _rx(
    r"\b(?:stock|inventory|quantity|units? on hand)\b[^.;]{0,70}?(?:\b(?:is|are|was|shows?)|=|:)\s*(?:currently\s+|now\s+)?"
    r"(?:0|zero|none|nil|empty)\b(?![.,]?\d)"
    r"|\bout of stock\b|\bnot (?:currently )?in stock\b"
    r"|(?<![\w.,-])(?:no|0|zero)\s+(?:[\w-]+\s+){0,4}?(?:in stock|on hand)\b"
    r"|(?<![\w.,-])(?:0|zero)\s+(?:units?|pieces?)\b", re.I)
# "there are none", "none are registered", "nothing is recorded", "the device list is empty": what of is not named
NOTHING = _rx(
    r"\b(?:there (?:is|are)|we have|i found|found)\s+none\b"
    r"|\bnone\s+(?:is|are|was|were|exist|registered|recorded|found|available)\b"
    r"|\bnothing\s+(?:(?:is|was|has been)\s+)?(?:registered|recorded|found|available|listed)\b"
    r"|\b(?:list|inventory|registry|database|system)\s+(?:is|are)\s+(?:currently\s+)?empty\b", re.I)

NOT_FOUND_STATEMENT = _rx(
    r"\bnot (?:be )?found\b|\bcould ?n[o']t (?:be )?f(?:ou)?nd\b|\bcould not find\b|\bdoes(?: not|n't) exist\b|"
    r"\bno (?:matching )?(?:record|device|ticket|part|result)s?\b|\bnot (?:available|in (?:the )?(?:records|system))\b|"
    r"\bunknown\b|\bnot (?:accessible|available to you)\b", re.I)
# AI-10.4: "<subject> is operational / broken / new." - a qualifier IMedora may not record. Checked as a claim of its
# own so that identifying the subject is never mistaken for verifying what is said about it.
COPULA_QUALIFIER = _rx(
    r"\b(?:is|are|was|were|remains?|seems?|appears?|looks?|stays?)\s+"
    r"(?:(?:not|currently|now|still|also|fully|completely|totally|quite|very|no longer)\s+)*([a-z][a-z-]{2,})"
    r"(?=\s*(?:[.,;:!?)]|$)|\s+(?:and|but|or|so|while|because|since|although|though)\b)", re.I)
# words after "is" that state no fact about the record itself (lookup outcomes, hedges) - not qualifier claims
NOT_QUALIFIERS = frozenset("""found available unavailable known unknown listed unlisted confirmed unconfirmed
recorded retrieved verified correct incorrect possible likely unlikely unclear ambiguous missing needed required
recommended important essential advisable common uncommon typical normal shown given returned included""".split())
ATTRIBUTE_ANCHOR =r"(?:\bis|\bare|\bwas|\bwere|\bremains?|\bcurrently|\bstatus(?:\s+is)?\s*:?|\bmarked(?:\s+as)?|\blisted(?:\s+as)?|\bnow)"
NEGATION = r"(?:not|no longer|n't)"


@dataclass(frozen=True)
class AttributeSpec:
    name: str
    fields: Tuple[str, ...]
    values: Tuple[Tuple[str, str], ...]   # (phrase as written, canonical value)
    record_types: Tuple[str, ...] = ()
    pattern: Optional[re.Pattern] = None  # custom pattern; group "value" (and optional "neg")
    context: Optional[re.Pattern] = None  # must appear in the clause


def _anchored(values: Sequence[Tuple[str, str]]) -> re.Pattern:
    alts = "|".join(sorted({re.escape(p) for p, _ in values}, key=len, reverse=True))
    return _rx(ATTRIBUTE_ANCHOR + r"\s+(?:(?:still|currently|now)\s+)*(?P<neg>" + NEGATION + r"\s+)?"
                      r"(?:(?:still|currently|now)\s+)*[\"'`]?(?P<value>" + alts + r")\b", re.I)


_LEVELS = (("low", "low"), ("medium", "medium"), ("high", "high"), ("critical", "critical"))
ATTRIBUTES: Tuple[AttributeSpec, ...] = (
    AttributeSpec("risk level", ("current_risk_level", "risk_level"), _LEVELS, pattern=_rx(
        r"\brisk(?:\s+level)?\s*(?:is|was|of|:|=|remains|rated(?:\s+as)?)?\s*(?:currently\s+)?(?P<neg>not\s+)?(?P<value>low|medium|high|critical)\b"
        r"|\b(?P<value2>low|medium|high|critical)[- ]risk\b", re.I)),
    AttributeSpec("priority", ("priority",), _LEVELS, pattern=_rx(
        r"\bpriority\s*(?:is|was|of|:|=)?\s*(?P<neg>not\s+)?(?P<value>low|medium|high|critical)\b"
        r"|\b(?P<value2>low|medium|high|critical)[- ]priority\b", re.I)),
    AttributeSpec("criticality", ("criticality",), _LEVELS, pattern=_rx(
        r"\bcriticality\s*(?:is|was|of|:|=)?\s*(?P<neg>not\s+)?(?P<value>low|medium|high|critical)\b", re.I)),
    AttributeSpec("QA result", ("status",), (("passed", "pass"), ("pass", "pass"), ("failed", "fail"), ("fail", "fail"),
                                             ("pending", "pending")), ("qa_record",), pattern=_rx(
        r"\b(?:calibration|inspection|compliance check|qa(?:\s+(?:check|record|inspection))?)\s+(?:was\s+|is\s+|has\s+)?"
        r"(?P<neg>not\s+)?(?P<value>passed|failed|pending|pass|fail)\b"
        r"|\b(?P<value2>passed|failed)\s+(?:its\s+|the\s+|a\s+)?(?:last\s+|latest\s+)?(?:calibration|inspection|qa)", re.I)),
    AttributeSpec("ticket status", ("status",), (
        ("open", "open"), ("assigned", "assigned"), ("in progress", "in_progress"), ("in_progress", "in_progress"),
        ("waiting for parts", "waiting_for_parts"), ("waiting_for_parts", "waiting_for_parts"), ("resolved", "resolved"),
        ("closed", "closed"), ("cancelled", "cancelled"), ("canceled", "cancelled")), ("ticket",),
        context=_rx(r"\btickets?\b|\btkt[-_]", re.I)),
    AttributeSpec("device status", ("status",), (
        ("active", "active"), ("under maintenance", "under_maintenance"), ("under_maintenance", "under_maintenance"),
        ("out of service", "out_of_service"), ("out_of_service", "out_of_service"), ("decommissioned", "decommissioned")),
        ("device",)),
)


@dataclass
class Atom:
    kind: str
    text: str
    start: int
    end: int
    value: object = None
    unit: Optional[str] = None
    decimals: Optional[int] = None
    extra: dict = field(default_factory=dict)


@dataclass
class Sentence:
    index: int
    text: str
    clauses: List[Tuple[int, int]]
    atoms: List[Atom] = field(default_factory=list)
    record_provenance: bool = False
    doc_provenance: bool = False
    user_attributed: bool = False
    hedged: bool = False
    deictic: bool = False
    record_noun_count: bool = False
    filenames: List[str] = field(default_factory=list)
    quoted: List[str] = field(default_factory=list)
    doc_context: bool = False
    says_not_found: bool = False
    device_type_count: bool = False  # AI-10.2: "12 ventilators" - a hospital count of a device type

    def clause_of(self, pos: int) -> str:
        for start, end in self.clauses:
            if start <= pos < end:
                return self.text[start:end]
        return self.text


_ABBREVIATIONS = _rx(r"\b(e\.g|i\.e|p|pp|pg|no|approx|vs|dr|etc|fig|sec|min|max|ref)\.", re.I)
_PLACEHOLDER = "․"


def _clean_line(line: str) -> str:
    line = re.sub(r"[*`#]+|^\s*>\s*", "", line)  # markdown emphasis/headings/quotes; underscores are kept (field names)
    return re.sub(r"^\s*(?:[-•–]|\d{1,2}[.)])\s+", "", line).strip()


def split_sentences(text: str) -> List[str]:
    out: List[str] = []
    for line in (text or "").splitlines():
        line = _clean_line(line)
        if not line:
            continue
        protected = _ABBREVIATIONS.sub(lambda m: m.group(1) + _PLACEHOLDER, line)
        for part in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“(\[])", protected):
            part = part.replace(_PLACEHOLDER, ".").strip()
            if part:
                out.append(part)
    return out


def _clauses(text: str) -> List[Tuple[int, int]]:
    bounds, start = [], 0
    for m in re.finditer(r"[,;:]\s+|\s+(?:and|but|while|whereas|although|however)\s+|\s+[-–]\s+", text):
        bounds.append((start, m.start()))
        start = m.end()
    bounds.append((start, len(text)))
    return bounds


def _overlaps(span: Tuple[int, int], taken: Sequence[Tuple[int, int]]) -> bool:
    return any(span[0] < e and s < span[1] for s, e in taken)


def _valid_date(y: int, m: int, d: int) -> Optional[str]:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


def _month(name: str) -> int:
    name = name.lower()[:3]
    return [m[:3] for m in MONTHS].index(name) + 1


def extract(text: str, index: int = 0) -> Sentence:
    s = Sentence(index=index, text=text, clauses=_clauses(text))
    taken: List[Tuple[int, int]] = []
    atoms = s.atoms

    def add(atom: Atom, mask: bool = True) -> None:
        atoms.append(atom)
        if mask:
            taken.append((atom.start, atom.end))

    # dates (an ISO date may carry a time and a timezone)
    for m in ISO_DATE.finditer(text):
        iso = _valid_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if iso:
            extra = {"time": f"{m.group(4)}:{m.group(5)}", "tz": m.group(6)} if m.group(4) else {}
            add(Atom("date", m.group(0), m.start(), m.end(), value=[iso], extra=extra))
    for m in SLASH_DATE.finditer(text):
        if _overlaps(m.span(), taken):
            continue
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        options = [v for v in {_valid_date(y, b, a), _valid_date(y, a, b)} if v]  # d/m/Y or m/d/Y: both kept
        if options:
            add(Atom("date", m.group(0), m.start(), m.end(), value=sorted(options), extra={"ambiguous": len(options) > 1}))
    for pattern, order in ((DAY_MONTH_YEAR, "dmy"), (MONTH_DAY_YEAR, "mdy")):
        for m in pattern.finditer(text):
            if _overlaps(m.span(), taken):
                continue
            d, mon, y = (m.group(1), m.group(2), m.group(3)) if order == "dmy" else (m.group(2), m.group(1), m.group(3))
            iso = _valid_date(int(y), _month(mon), int(d))
            if iso:
                add(Atom("date", m.group(0), m.start(), m.end(), value=[iso]))
    for m in TIME.finditer(text):
        if not _overlaps(m.span(), taken):
            add(Atom("time", m.group(0), m.start(), m.end(), value=f"{int(m.group(1)):02d}:{m.group(2)}",
                     extra={"tz": m.group(3), "named_zone": not m.group(3) and bool(NAMED_ZONE.match(text, m.end()))}))

    # identifiers, pages, file names (masked so their digits are not read as numbers)
    for m in UUID.finditer(text):
        add(Atom("identifier", m.group(0), m.start(), m.end(), value=m.group(0).lower()))
    for m in CODE.finditer(text):
        if not _overlaps(m.span(), taken) and re.search(r"\d", m.group(0)):
            add(Atom("identifier", m.group(0), m.start(), m.end(), value=m.group(0).lower()))
    for m in FILENAME.finditer(text):
        s.filenames.append(m.group(0))
        taken.append(m.span())
    for m in PAGE.finditer(text):
        first, last = int(m.group(1)), int(m.group(2) or m.group(1))
        add(Atom("page", m.group(0), m.start(), m.end(), value=list(range(first, min(last, first + 50) + 1))))
    s.quoted = [m.group(1) for m in QUOTED.finditer(text)]

    # calculations written in the reply
    for m in ARITH.finditer(text):
        a, op, b, r = m.groups()
        add(Atom("arithmetic", m.group(0), m.start(), m.end(), value=(float(a), op, float(b), float(r)),
                 decimals=len(r.split(".")[1]) if "." in r else 0), mask=False)
    for m in SHARE_OF.finditer(text):
        part, whole, pct = m.groups()
        add(Atom("arithmetic", m.group(0), m.start(), m.end(), value=(float(part), "share", float(whole), float(pct)),
                 decimals=len(pct.split(".")[1]) if "." in pct else 0), mask=False)
    for m in PERCENT_OF.finditer(text):
        pct, part, whole = m.groups()
        add(Atom("arithmetic", m.group(0), m.start(), m.end(), value=(float(part), "share", float(whole), float(pct)),
                 decimals=len(pct.split(".")[1]) if "." in pct else 0), mask=False)

    # numbers with their unit
    for m in NUMBER.finditer(text):
        if _overlaps(m.span(), taken):
            continue
        end = m.end()
        nxt = text[end:end + 1]
        if nxt == "/":
            continue
        unit_m = UNIT_AFTER_NUMBER.match(text, end)
        unit = canonical(unit_m.group(1)) if unit_m else None
        rate_m = UNIT_DENOMINATOR.match(text, unit_m.end()) if unit_m else None
        if unit and rate_m and canonical(rate_m.group(1)):  # D11: "5 mL/h" is a rate, never 5 mL
            unit = compound(unit, canonical(rate_m.group(1)))
            unit_m = rate_m
        if unit is None and nxt.isalpha():
            continue  # "3rd", "2x" - not a quantity
        noun = singular(unit_m.group(1)) if unit == "count" else None
        counted = COUNTED_NOUN.match(text, end) if unit is None else None
        if counted:
            unit, noun = "count", singular(counted.group(1))  # "3 resolved tickets" counts tickets, nothing else
        raw = m.group(0).replace(",", "")
        value = float(raw)
        start = m.start()
        if start > 0 and text[start - 1] in "-−":
            before = text[start - 2] if start >= 2 else " "
            if before.isalpha() or before == "_":
                continue  # the tail of a code such as "MX-450"
            if not before.isdigit():  # "-12.5%" is negative; "10-20" is a range and 20 stays positive
                value, start = -value, start - 1
        add(Atom("number", text[start:unit_m.end() if unit_m else end], start, unit_m.end() if unit_m else end,
                 value=value, unit=unit, decimals=len(m.group(2)) if m.group(2) else 0,
                 extra={"year_like": unit is None and m.group(2) is None and 1900 <= value <= 2100, "noun": noun,
                        # AI-10.3: the word right after a number with no recognised unit ("54.5 fortnights")
                        "next_word": (re.match(r"\s([A-Za-z]{2,})", text[end:]) or [None, None])[1]
                        if unit is None else None}))

    # the same numbers written as words: read only with a unit or a counted noun, except in a sentence about a document
    about_document = bool(DOC_PROVENANCE.search(text) or DOC_CONTEXT.search(text))
    for m in WORD_NUMBER.finditer(text):
        value = _word_value(m)
        if value is None or _overlaps(m.span(), taken):
            continue
        end = m.end()
        gap = re.compile(r"(?:\s*\(\d+(?:\.\d+)?\))?(?:-(?=[A-Za-z]))?").match(text, end).end()  # "two (2) years", "two-year"
        unit_m = UNIT_AFTER_NUMBER.match(text, gap)
        if unit_m and len(unit_m.group(1)) == 1 and unit_m.group(1).isalpha():
            unit_m = None  # "one a day": a letter is not a unit after a word
        if unit_m is None and gap > end and text[gap - 1] == "-":
            continue  # "one-way", "two-stage": not a quantity
        unit = canonical(unit_m.group(1)) if unit_m else None
        rate_m = UNIT_DENOMINATOR.match(text, unit_m.end()) if unit_m else None
        if unit and rate_m and canonical(rate_m.group(1)):
            unit, unit_m = compound(unit, canonical(rate_m.group(1))), rate_m
        noun = singular(unit_m.group(1)) if unit == "count" else None
        counted = COUNTED_NOUN.match(text, end) if unit is None else None
        if counted and not re.search(r"\bof\b", counted.group(0), re.I):  # "one of the devices" counts nothing
            unit, noun = "count", singular(counted.group(1))
        if value == 1 and unit == "count" and not ONE_AS_COUNT.search(text[:m.start()]):
            continue  # "in one record and ... in another": a pronoun, not a count
        if unit is None and (not about_document or value == 1):
            continue
        stop = unit_m.end() if unit_m else end
        add(Atom("number", text[m.start():stop], m.start(), stop, value=value, unit=unit,
                 decimals=0 if value == int(value) else 1,
                 extra={"year_like": False, "noun": noun, "next_word": None, "written": True}))

    # record attributes
    for spec in ATTRIBUTES:
        pattern = spec.pattern or _anchored(spec.values)
        mapping = {p.lower(): v for p, v in spec.values}
        for m in pattern.finditer(text):
            raw = m.groupdict().get("value") or m.groupdict().get("value2")
            if not raw or _overlaps(m.span("value") if m.group("value") else m.span("value2"), [
                    (a.start, a.end) for a in atoms if a.kind == "attribute"]):
                continue
            pos = m.start("value") if m.group("value") else m.start("value2")
            clause = s.clause_of(pos)
            if spec.context and not spec.context.search(clause):
                continue
            if spec.name == "device status" and re.search(r"\btickets?\b", clause, re.I):
                continue  # "the ticket is open/closed" is a ticket status
            if spec.name in ("device status", "ticket status") and QUANTITY_BEFORE.search(text[:m.start()].split(",")[-1]):
                continue  # "2 are active", "40% of devices are active": a count, checked as a number
            add(Atom("attribute", m.group(0), pos, pos + len(raw), value=mapping[raw.lower()],
                     extra={"spec": spec, "negated": bool(m.groupdict().get("neg"))}), mask=False)

    # AI-10.4: qualifiers not covered by a known attribute ("is operational", "is broken", "is new")
    attribute_spans = [(a.start, a.end) for a in atoms if a.kind == "attribute"]
    for m in COPULA_QUALIFIER.finditer(text):
        word = m.group(1)
        if word.lower() in NOT_QUALIFIERS or _overlaps(m.span(1), attribute_spans + taken):
            continue
        add(Atom("qualifier", word, m.start(1), m.end(1), value=word.lower(),
                 extra={"negated": bool(re.search(r"\b(?:not|no longer)\b", m.group(0), re.I))}), mask=False)

    # absence statements
    none_spans: List[Tuple[int, int]] = []
    for pattern, kind, noun in ((ZERO_STOCK, "inventory", "stock"), (NOTHING, None, "records")):
        for m in pattern.finditer(text):
            if not _overlaps(m.span(), none_spans):
                none_spans.append(m.span())
                add(Atom("absence", m.group(0), m.start(), m.end(), value=kind,
                         extra={"qualifier": "", "noun": noun, "form": "stock" if kind else "nothing"}), mask=False)
    for m in ABSENCE.finditer(text):
        if _overlaps(m.span(), none_spans):
            continue
        noun = m.group(2)
        category = next((c for p, c in ABSENCE_CATEGORY if p.search(noun)), None)
        add(Atom("absence", m.group(0), m.start(), m.end(), value=category,
                 extra={"qualifier": (m.group(1) or "").strip().lower(), "noun": noun.lower()}), mask=False)

    s.record_provenance = bool(RECORD_PROVENANCE.search(text))
    s.doc_provenance = bool(DOC_PROVENANCE.search(text))
    s.doc_context = bool(DOC_CONTEXT.search(text))
    s.user_attributed = bool(USER_ATTRIBUTION.search(text))
    s.says_not_found = bool(NOT_FOUND_STATEMENT.search(text))
    s.hedged = bool(HEDGE.search(text))
    s.deictic = bool(DEICTIC.search(text))
    written_counts = {a.extra["noun"] for a in atoms if a.kind == "number" and a.extra.get("written") and a.unit == "count"}
    s.record_noun_count = bool(NUMBER_WITH_RECORD_NOUN.search(text) or written_counts - DEVICE_TYPES)
    s.device_type_count = bool(NUMBER_WITH_TYPE_NOUN.search(text) or written_counts & DEVICE_TYPES)
    atoms.sort(key=lambda a: a.start)
    return s


def extract_all(text: str) -> List[Sentence]:
    return [extract(t, i) for i, t in enumerate(split_sentences(text))]


def content_words(text: str) -> Set[str]:
    """Lower-cased words that carry meaning (for topical overlap between a claim and a document passage)."""
    words = re.findall(r"[a-z][a-z0-9]+", text.lower())
    return {_stem(w) for w in words if w not in STOPWORDS and w not in NUMBER_WORDS and len(w) > 2}


def _stem(word: str) -> str:
    for suffix in ("ations", "ation", "ings", "ing", "ies", "es", "ed", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


STOPWORDS = frozenset("""
a an the and or but if then than that this these those there their they them it its is are was were be been being
to of in on at by for with from as into about over under after before between per via each every any all some no not
can could should would may might must will shall do does did done has have had having so such very more most less
least also only just than which who whom whose what when where why how your you our we us i me my he she his her
according says states said stated recommends recommended manual document guide sop page pages ifu handbook guideline
device devices hours hour days day weeks week months month years year minutes minute percent
""".split())
