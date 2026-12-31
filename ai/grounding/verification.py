"""
Claim verification (Phase AI-10): each checkable fact in a sentence is compared with the evidence, in code.

Which evidence may support what:
- Hospital facts (record ids, statuses, risk levels, dates, quantities about devices/tickets/parts...) are supported
  ONLY by RECORD evidence - database results returned by authorized tools for this request. A document passage, the
  knowledge base or the conversation never makes a hospital fact "verified".
- What a document says is supported only by a retrieved passage that contains the value AND is about the same thing
  (it shares content words with the sentence): a passage that merely contains the same number is not support.
- What the user said is USER_PROVIDED - never verified.
- General statements (no hospital entity, no record wording) that match nothing are GENERAL_KNOWLEDGE: allowed,
  but never counted as verified.

Rules: numbers are compared with their unit (exact conversion only - minutes/hours/days, mg/g...; months, years and
temperatures are never converted), rounding to the reply's precision is accepted and marked "rounded", simple
calculations are recomputed (sums, counts, shares, a+b=c), dates are matched to the KIND of date the sentence talks
about (due / last performed / warranty / installation / created / resolved / assessed), times are compared in the
timezone stated, and known conflicts between sources are never resolved by picking one value.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from ai.grounding.evidence import ENTITY_FIELDS, EvidenceSet, leaf, ref_for
from ai.grounding.extraction import (
    COUNTED_NOUN as COUNT_PHRASE, ATTRIBUTES, DEVICE_TYPES, NOUN_SINGULAR, QUOTED, STOPWORDS, Atom, Sentence, as_digits,
    content_words, extract, split_sentences,
)
from ai.grounding.models import (
    SEVERITY, AtomKind, ClaimCheck, ClaimClass, ClaimStatus, EvidenceConflict, EvidenceItem, EvidenceKind,
    EvidenceReference, GroundedClaim,
)
from ai.grounding.units import RATE_FIELD, compatible, convert, dimension

# Id prefixes used by IMedora records (mock data and the seed data). Prefixes seen in the evidence are added per request.
KNOWN_ID_PREFIXES = frozenset({"dev", "tkt", "mr", "sch", "ra", "qa", "part", "org", "dept", "hosp", "doc"})
FAILED = {"SERVICE_UNAVAILABLE", "TOOL_EXECUTION_ERROR", "PERMISSION_DENIED", "INVALID_INPUT"}
NOT_FOUND = "DATA_NOT_FOUND"

DATE_FIELD_KINDS: Sequence[Tuple[str, re.Pattern]] = [
    ("warranty", re.compile(r"warrant")),
    ("installation", re.compile(r"install")),
    ("due", re.compile(r"next_due|due_date|next_maintenance")),
    ("performed", re.compile(r"performed|last_")),
    ("created", re.compile(r"created|reported")),
    ("resolved", re.compile(r"resolved|closed")),
    ("assessed", re.compile(r"assessed")),
]
SENTENCE_DATE_KINDS: Sequence[Tuple[str, re.Pattern]] = [
    ("warranty", re.compile(r"warrant", re.I)),
    ("installation", re.compile(r"install", re.I)),
    ("due", re.compile(r"\bdue\b|\bnext\b|scheduled for|overdue|upcoming", re.I)),
    ("performed", re.compile(r"\blast\b|performed|serviced|maintained|carried out|completed|was done|calibrated|"
                             r"inspected|repaired|was maintenance", re.I)),
    ("created", re.compile(r"created|opened|reported|raised|submitted|logged", re.I)),
    ("resolved", re.compile(r"resolved|closed|fixed", re.I)),
    ("assessed", re.compile(r"assess", re.I)),
]
DATE_KIND_LABEL = {"warranty": "warranty expiry date", "installation": "installation date",
                   "due": "next maintenance due date", "qa_due": "next calibration/inspection due date",
                   "performed": "date maintenance was performed",
                   "created": "creation date", "resolved": "resolution date", "assessed": "assessment date"}
GENERIC_TERMS = {"value", "result", "items", "item", "id", "date", "statistics", "count", "total", "found", "get",
                 "list", "search", "the"}
TERM_SYNONYMS = {"stock": "quantity", "hand": "quantity", "repair": "mttr", "threshold": "reorder",
                 "interval": "frequency"}
# A quotation is accepted as a source only word for word, and only when it is long enough to be one
MIN_QUOTE_WORDS = 3
_SOURCE_NOUN = r"(?:manual|sop|document|guideline|guide|ifu|handbook|datasheet|data sheet|instructions for use)s?"
# the quote is used as the name of a source: 'the manual "X"', 'according to "X"', 'Source: "X"', '"X" states ...'
NAMES_SOURCE_BEFORE = re.compile(
    rf"\b(?:according to|per|based on|(?:stated|described|specified|given|shown|written|found) in|see|refer to|sources?|titled|"
    rf"entitled|called|named|{_SOURCE_NOUN})\s*(?:(?:the|its|a)\s+)?[,:(]?\s*(?:the\s+)?$", re.I)
NAMES_SOURCE_AFTER = re.compile(
    rf"\s*(?:{_SOURCE_NOUN}\b|(?:says|states|recommends|specifies|requires|notes|mentions|indicates|lists|describes)\b"
    rf"|[,(]\s*(?:pages?|pp?\.))", re.I)
SOURCE_LIKE = re.compile(rf"^\s*(?:instructions for use|user (?:guide|manual))\b|\b{_SOURCE_NOUN}\s*$", re.I)
_QUOTE_WORD = re.compile(r"[<>≤≥±]?\s?-?\d+(?:[.,]\d+)*\w*|[^\W\d_]\w*|[%°]")


def quote_words(text: str) -> List[str]:
    """The words of a text for a word-for-word comparison: case, layout and punctuation do not count; numbers keep their
    sign, decimals and comparison sign."""
    return [w.replace(" ", "") for w in _QUOTE_WORD.findall(re.sub(r"[‐-―−]", "-", text).lower())]


def _runs_in(quote: List[str], words: List[str]) -> bool:
    n = len(quote)
    return any(words[i:i + n] == quote for i in range(len(words) - n + 1))


def _holds(quote: List[str], passage: str) -> bool:
    """A word split at the end of a line ("bat-" / "tery") is read both as one word and as two."""
    return any(_runs_in(quote, quote_words(re.sub(r"(?<=\w)-[ \t]*\r?\n\s*(?=\w)", joint, passage))) for joint in ("", " "))


def _in_page_header(quote: List[str], passage: EvidenceItem) -> bool:
    """The printed title of a page: a line of the passage that also carries that page's own number, and nothing else."""
    if passage.page is None:
        return False
    number = str(passage.page)
    for line in (passage.text or "").splitlines():
        words = quote_words(line)
        if number in (words[:1] + words[-1:]) and (words[1:] if words[0] == number else words[:-1]) == quote:
            return True
    return False


# D4: wording that keeps a reported user claim at a distance (not an endorsement)
DISTANCING = re.compile(
    r"\b(?:but|however|although|though|whereas|instead|cannot confirm|can't confirm|could not confirm|"
    r"couldn't confirm|not confirmed|unconfirmed|cannot verify|could not verify|no record|not in the records|"
    r"(?:the )?records? (?:show|shows|say|says|indicate|indicates|list|lists)|does not match|doesn't match|differs?)\b",
    re.I)
OPEN_TICKET_STATUSES = frozenset({"open", "assigned", "in_progress", "waiting_for_parts"})
ANAPHOR = re.compile(r"\b(?:them|these|those|which|that|it|its)\b", re.I)
# a sentence about "it" / "the device" without naming one (D6): its subject is the device named before, else the
# device the chat was opened from
# AI-10.2 hospital counts
COUNT_RECORD_TYPES = {"ticket": "ticket", "part": "inventory_part"}  # devices and device types -> "device"
CATEGORY_OF_KIND = {"device": "device", "ticket": "ticket", "inventory_part": "inventory"}
WHOLE_HOSPITAL = re.compile(r"\b(?:our|your|this|the)\s+hospital\b", re.I)
HOSPITAL_NAME = re.compile(r"\b((?:[A-Z][A-Za-z'-]+\s+){1,4}(?:Hospital|Medical Center|Medical Centre|Clinic|Infirmary))\b")
# status words a count may use, and the record statuses each one means
DEVICE_STATUS_WORDS = (("active", frozenset({"active"})), ("under maintenance", frozenset({"under_maintenance"})),
                       ("out of service", frozenset({"out_of_service"})),
                       ("decommissioned", frozenset({"decommissioned"})))
TICKET_STATUS_WORDS = (("open", frozenset({"open", "assigned", "in_progress", "waiting_for_parts"})),
                       ("assigned", frozenset({"assigned"})), ("in progress", frozenset({"in_progress"})),
                       ("waiting for parts", frozenset({"waiting_for_parts"})), ("resolved", frozenset({"resolved"})),
                       ("closed", frozenset({"closed"})), ("cancelled", frozenset({"cancelled"})),
                       ("canceled", frozenset({"cancelled"})))
# lists filtered by the tool itself (AI-10.3: as structured filters): the sentence must count the same subset
IMPLICIT_LIST_FILTERS = {
    "get_critical_risk_devices": ("risk", frozenset({"critical"})),
    "get_high_risk_devices": ("risk", frozenset({"high"})),
    "get_open_tickets": ("status", frozenset({"open", "assigned", "in_progress", "waiting_for_parts"})),
    "get_resolved_tickets": ("status", frozenset({"resolved", "closed"})),  # the mock provider's definition
    "get_low_stock_parts": ("low_stock", frozenset()),
}
# AI-10.3: a place a count names ("in the ICU", "at Cairo Medical Center", "in Alexandria General")
PLACE_PHRASE = re.compile(r"\b(?:at|in|within|across)\s+(?:the\s+)?((?:[A-Z][A-Za-z'&-]*)(?:\s+[A-Z][A-Za-z'&-]*){0,4})")
# qvl-1.1 - when an empty (or non-matching) lookup may prove "there are none".
# Filters whose value is free text: an empty result may only mean that nothing has exactly that name.
NAME_FILTERS = frozenset({"department", "location", "category", "part_name", "query", "technician", "device_category"})
# What each tool filters by itself: the sentence must say it too.
TOOL_FILTER_WORDS: Mapping[str, re.Pattern] = {
    "get_open_tickets": re.compile(r"\b(?:open|unresolved|outstanding|pending|active)\b", re.I),
    "get_resolved_tickets": re.compile(r"\b(?:resolved|closed)\b", re.I),
    "get_high_risk_devices": re.compile(r"\bhigh\b", re.I),
    "get_critical_risk_devices": re.compile(r"\bcritical\b", re.I),
    "get_low_stock_parts": re.compile(r"\blow\b|\breorder", re.I),
    "get_corrective_maintenance_history": re.compile(r"\b(?:corrective|repairs?)\b", re.I),
    "get_preventive_maintenance_status": re.compile(r"\b(?:preventive|scheduled?)\b", re.I),
    "get_next_maintenance": re.compile(r"\b(?:next|upcoming|scheduled?|due|planned)\b", re.I),
    "get_calibration_history": re.compile(r"\bcalibrat", re.I),
    "get_failed_qa_records": re.compile(r"\bfail", re.I),
    "get_upcoming_calibrations": re.compile(r"\b(?:upcoming|due)\b", re.I),
}
# "no devices that are NOT under maintenance", "active OR under maintenance": wider than the lookup's own filter
WIDENING = re.compile(r"\b(?:not|or|nor|except|excluding|other than|besides|apart from|aside from|without|regardless|"
                      r"including)\b|n['’]t\b|/", re.I)
# the backend leaves archived devices out of every list, so no device list can show that there are none
ARCHIVED = re.compile(r"\b(?:decommissioned|archived|retired|scrapped)\b", re.I)
DISCLAIMED = re.compile(r"(?:\b(?:not|cannot)|n['’]t)\s+(?:\w+\s+)?(?:mean|confirm|indicate|show|prove|imply|establish|guarantee)"
                        r"\b[^.;]*$", re.I)
THIS_CRITERION = re.compile(r"^\s*(?:were\s+|was\s+)?(?:found\s+)?(?:that\s+)?match(?:ed|es|ing)?\s+(?:this|that|the)\s+"
                            r"(?:criterion|criteria|filter|query|search)\b", re.I)
NO_FILTER = re.compile(r"\b(?:without|before applying|regardless of)\s+(?:this|that|the|any)\b[^.;]{0,30}?\bfilter"
                       r"|\bin other (?:categories|departments|statuses)\b", re.I)
FILTER_TEXT = re.compile(r"[\"'“”‘’][^\"'“”‘’]*[\"'“”‘’]|\b(?:status|risk|level)\s*=\s*\w+", re.I)  # a filter being quoted
STOCK_QUANTITY = re.compile(r"\b(?:stock|quantity|on hand|units?|inventory)\b", re.I)
DEVICE_LIST_TOOLS = frozenset({"get_high_risk_devices", "get_critical_risk_devices"})  # risk tools listing devices
NOT_NARROWING = frozenset({"limit", "hospital_id"})
REGISTERED = re.compile(r"\b(?:registered|recorded|in the (?:system|database|hospital|records|inventory)|in imedora|"
                        r"we have|in stock|on hand|found|listed)\b", re.I)
QUERY_WORDS = re.compile(r"\b(?:query|quer(?:y|ied)|lookup|search(?:ed)?|filter|result|matching|match(?:es|ed)?|returned)\b", re.I)
# words before the noun that narrow nothing
PLAIN_QUALIFIERS = frozenset("""registered recorded current currently such matching specific individual medical hospital
known existing available listed actual relevant other additional further more new maintenance single of the any with""".split())
LEVELS = frozenset({"low", "medium", "high", "critical"})
QUALIFIER_FIELDS = {"status", "priority", "risk_level", "current_risk_level", "maintenance_type", "record_type"}
KNOWN_QUALIFIERS = LEVELS | frozenset("""open assigned resolved closed cancelled canceled active decommissioned
preventive corrective calibration inspection pass passed fail failed unresolved outstanding pending""".split())

NOT_PLACES = frozenset({"january", "february", "march", "april", "may", "june", "july", "august", "september",
                        "october", "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday",
                        "saturday", "sunday", "imedora", "total", "all"})
RESULT_WORDS = re.compile(r"\b(?:found|returned|matched|matching|matches|results?|search(?:ed|es)?|listed)\b", re.I)
# AI-10.4 joint numeric claims: how a number about several devices is meant, and which counts can be added up
AGGREGATE_WORDS = re.compile(r"\b(?:together|combined|in total|altogether|in all|between them|collectively|"
                             r"a total of)\b", re.I)
EACH_WORDS = re.compile(r"\b(?:each|both|apiece|individually|respectively|per device|every one)\b", re.I)
JOINT_COUNT_TYPES = {"ticket": "ticket", "assessment": "risk_assessment", "calibration": "qa_record",
                     "inspection": "qa_record", "event": "maintenance_record"}
RECORD_TYPE_CATEGORY = {"ticket": "ticket", "risk_assessment": "risk", "qa_record": "qa",
                        "maintenance_record": "maintenance"}
NARROWING_ARGS = ("department", "location", "category", "risk_level", "priority", "date_from", "date_to",
                  "maintenance_type", "technician", "query")
BOUND_KINDS = frozenset({"date", "time", "number", "attribute"})  # AI-10.3: claims bound to a device
NAME_FIELDS = {"name", "part_name"}  # AI-10.2: fields naming a record ("the HEPA Filter" is the part named so)
PRONOUN_SUBJECT = re.compile(r"\b(?:it|its|it's|this device|that device|the device|this unit|the unit|this one)\b", re.I)
HOSPITAL_DEICTIC = re.compile(
    r"\b(?:our|your)\s+(?:hospital|hospitals|department|departments|devices?|tickets?|stock|inventory|parts?|records?|"
    r"units?|ventilators?|pumps?|monitors?|scanners?|machines?)\b|\b(?:this|that)\s+(?:hospital|department)\b", re.I)
THIS_DEVICE = re.compile(r"\b(?:this|that)\s+(?:device|unit|machine|ventilator|monitor|pump|scanner|"
                         r"analy[sz]er|defibrillator)\b", re.I)
HISTORICAL = re.compile(r"\b(?:was|were|previous(?:ly)?|history|historical|earlier|formerly|used to|in (?:19|20)\d\d)\b",
                        re.I)
# what records of each type / tool category count as (D1: a count only matches a count of the same thing)
RECORD_TYPE_NOUNS = {"device": {"device"}, "ticket": {"ticket"}, "maintenance_record": {"record", "event", "maintenance"},
                     "maintenance_schedule": {"schedule"}, "risk_assessment": {"assessment", "record"},
                     "qa_record": {"record", "calibration", "inspection"},
                     "inventory_part": {"part"}}  # a count of part RECORDS; stock units are quantities (CATEGORY_NOUNS)
CATEGORY_NOUNS = {"device": {"device"}, "ticket": {"ticket"}, "maintenance": {"record", "event", "maintenance"},
                  "qa": {"record", "calibration", "inspection", "qa"}, "risk": {"device", "assessment"},
                  "inventory": {"part", "unit", "item", "piece"}}
NOT_NOUNS = {"value", "counts", "count", "statistics", "total", "sum", "size", "sample", "number"}


@dataclass
class NumberCandidate:
    value: float
    unit: Optional[str]
    item: EvidenceItem
    path: Optional[str]
    terms: Set[str]                       # words of the field path (or, for derived values, what was counted)
    note: Optional[str] = None
    derived: bool = False
    label: frozenset = frozenset()        # words naming the metric/tool, used when the field path says nothing
    noun: Optional[str] = None            # derived counts: what was counted - the sentence must name it
    text_label: Optional[str] = None      # a number inside text: the word it labels ("room" in "Room 201")
    incomplete: bool = False              # AI-10.3: derived from a list that is a search or capped - not "all"


@dataclass
class DateCandidate:
    iso: str
    utc_iso: Optional[str]
    time: Optional[str]
    utc_time: Optional[str]
    item: EvidenceItem
    path: str

    @property
    def kind(self) -> Optional[str]:
        return field_date_kind(self.path, self.item.record_type)


def field_date_kind(path: str, record_type: Optional[str] = None) -> Optional[str]:
    name = leaf(path).lower()
    kind = next((k for k, p in DATE_FIELD_KINDS if p.search(name)), None)
    if kind == "due" and record_type == "qa_record":
        return "qa_due"  # D9c: a calibration/inspection due date is not a maintenance due date
    return kind


QA_WORDS = re.compile(r"calibrat|inspect|\bqa\b|quality|compliance check", re.I)
MAINTENANCE_WORDS = re.compile(r"maint|servic|\bpm\b|preventive|corrective|repair", re.I)


def _parse_date(value: Any) -> Optional[Tuple[str, Optional[str], Optional[str], Optional[str]]]:
    """(date as written, date in UTC, time as written, time in UTC) for an ISO date/datetime value."""
    if isinstance(value, datetime):
        value = value.isoformat()
    elif isinstance(value, date):
        return value.isoformat(), None, None, None
    if not isinstance(value, str) or not re.match(r"\d{4}-\d{2}-\d{2}", value):
        return None
    written = value[:10]
    m = re.match(r"\d{4}-\d{2}-\d{2}[T ](\d{2}):(\d{2})", value)
    if not m:
        return written, None, None, None
    time = f"{m.group(1)}:{m.group(2)}"
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return written, None, time, None
    if dt.tzinfo is None:
        return written, None, time, None
    utc = dt.astimezone(timezone.utc)
    return written, utc.date().isoformat(), time, utc.strftime("%H:%M")


# words that may follow a bare number without being a (wrong) unit
NOT_A_UNIT = frozenset("""in on at and or of for per to the a an is was are were this that these last next with by from
as so but if than then since until across over under about around after before during each every""".split())


def _unit_word(unit: Optional[str]) -> str:
    if unit == "%":
        return "per cent"
    return f"{unit}s" if unit else "no unit"


def _measured(unit: Optional[str]) -> bool:
    """A unit that must be stated for a value to be checked (hours, days, %, kg...). Counts and unknown units
    need none: their definition says what they are."""
    return bool(unit) and dimension(unit) not in (None, "count")


def _claim_in_utc(atom: Atom) -> Optional[Tuple[str, str]]:
    """(date, HH:MM) in UTC for a date-time written with a numeric offset ("2026-03-05T06:30+02:00"), else None."""
    tz, time = atom.extra.get("tz") or "", atom.extra.get("time")
    m = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", tz)
    if not (m and time and atom.value):
        return None
    try:
        dt = datetime.fromisoformat(f"{atom.value[0]}T{time}:00{m.group(1)}{m.group(2)}:{m.group(3)}")
    except ValueError:
        return None
    utc = dt.astimezone(timezone.utc)
    return utc.date().isoformat(), utc.strftime("%H:%M")


def _close(claim: float, source: float, decimals: Optional[int]) -> Optional[str]:
    if abs(claim - source) < 1e-9:
        return "exact"
    if decimals is not None and abs(claim - source) <= 0.5 * 10 ** (-decimals) + 1e-9:
        return "rounded"
    return None


RELATED_FIELDS = {  # fields that hold the same fact in different tables (AI-8.1 consistency checks)
    "next_maintenance_due_date": {"next_maintenance_due_date", "next_due_date"},
    "current_risk_level": {"current_risk_level", "risk_level"},
    "last_performed_date": {"last_performed_date", "performed_at"},
}


def _norm(value: Any) -> str:
    text = str(value).strip().lower()
    return text[:10] if re.match(r"\d{4}-\d{2}-\d{2}", text) else text.replace(" ", "_")


def _fmt(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _with_unit(value: float, unit: Optional[str]) -> str:
    shown = _fmt(round(value, 2))
    if not unit or unit == "count":
        return shown
    if unit == "%":
        return shown + "%"
    plural = unit in ("second", "minute", "hour", "day", "week", "month", "year") and shown != "1"
    return f"{shown} {unit}{'s' if plural else ''}"


def _safe(text: Any, limit: int = 80) -> str:
    """Untrusted text (titles, values) made safe for a one-line note."""
    text = re.sub(r"[\r\n\t]+", " ", str(text)).replace("<<<", "‹‹‹").replace(">>>", "›››")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def describe(ref: EvidenceReference) -> str:
    """Where a value came from, in plain words (no document text)."""
    if ref.kind == EvidenceKind.DOCUMENT:
        title = _safe(ref.document_title or ref.document_id or "a document")
        return f"the document “{title}”" + (f" (page {ref.page})" if ref.page else "")
    if ref.kind == EvidenceKind.CONVERSATION:
        return "the conversation"
    if ref.kind == EvidenceKind.LOOKUP:
        return f"the {ref.tool_name} lookup"
    where = ref.record_type.replace("_", " ") if ref.record_type else "record"
    who = f" {ref.record_id}" if ref.record_id else ""
    return f"the {where}{who} ({ref.tool_name})" if ref.tool_name else f"the {where}{who}"


class Verifier:
    def __init__(self, evidence: EvidenceSet, focus_ids: Iterable[str] = (),
                 extra_conflicts: Sequence[EvidenceConflict] = ()):
        self.ev = evidence
        self.records = evidence.of(EvidenceKind.RECORD)
        self.passages = [d for d in evidence.of(EvidenceKind.DOCUMENT) if not d.listing_only and d.text]
        self.documents = evidence.of(EvidenceKind.DOCUMENT)
        self.knowledge = evidence.of(EvidenceKind.GENERAL_KNOWLEDGE)
        self.lookups = evidence.of(EvidenceKind.LOOKUP)
        self.conversation = evidence.of(EvidenceKind.CONVERSATION)
        self.conflicts = list(evidence.conflicts) + list(extra_conflicts)
        self.focus = {f.lower() for f in focus_ids if isinstance(f, str) and f}
        self.record_lookups = [l for l in self.lookups if l.category not in ("rag", "knowledge")]
        self.known_entities: Set[str] = set()
        for r in self.records:
            self.known_entities.update(r.entity_keys)
        for l in self.record_lookups:  # an id looked up and answered (found or not) - never a denied/failed lookup's
            if l.execution_status in ("ok", NOT_FOUND):
                self.known_entities.update(l.entity_keys)
        self.id_prefixes = set(KNOWN_ID_PREFIXES) | {k.split("-")[0] for k in self.known_entities if "-" in k}
        self._document_ids = {d.document_id.lower(): d for d in self.documents if d.document_id}
        self._record_entities: Set[str] = set().union(*(set(r.entity_keys) for r in self.records)) if self.records else set()
        self._last_subject: Set[str] = set()   # D6: the record(s) the previous sentence was about
        self._explicit_subject = False         # the current sentence's subject is known (named, carried or focus)
        self._subject_key: Optional[str] = None
        # F5: record-like ids that contain no digit (part-filter) are only recognised when this request returned them
        self._digitless_ids = sorted((k for k in self.known_entities if "-" in k and not re.search(r"\d", k)
                                      and k.split("-")[0] in self.id_prefixes), key=len, reverse=True)
        # AI-10.2 (D6): records named in the text by their name ("the HEPA Filter"), and the device the conversation
        # was about before this reply (the latest turn - the question first - naming a record of this request)
        self._record_names = sorted(
            {(str(v).lower(), k) for r in self.records for p, v in r.fields.items()
             if leaf(p) in NAME_FIELDS and "." not in p and isinstance(v, str) and len(v.strip()) >= 4
             for k in r.entity_keys}, key=lambda nk: -len(nk[0]))
        self._unresolved_subject: Optional[str] = None    # AI-10.3: a device named before with no records here
        self._unverifiable_subject: Optional[str] = None  # ... that the current sentence refers to ("it")
        self._last_subject = self._conversation_subject()
        # AI-10.2/10.3 hospital counts. A hospital is identified ONLY through a record of this request whose hospital
        # is inside the trusted AI-9 scope the lookups ran under - never from a name alone. A record naming a
        # hospital outside that scope makes the name unauthorized (refused), not countable.
        scoped = [l.scope.get("hospital_ids") for l in self.record_lookups
                  if isinstance(l.scope, Mapping) and isinstance(l.scope.get("hospital_ids"), list)]
        self._authorized_hospitals: Optional[Set[str]] = set().union(*map(set, scoped)) if scoped else None
        named_hospitals = {str(r.fields["hospital_name"]).lower(): r.hospital_id for r in self.records
                           if isinstance(r.fields.get("hospital_name"), str) and r.hospital_id}
        self._hospital_ids = {name: hid for name, hid in named_hospitals.items()
                              if self._authorized_hospitals is None or hid in self._authorized_hospitals}
        self._unauthorized_names = set(named_hospitals) - set(self._hospital_ids)
        self._hospital_names = {hid: name.title() for name, hid in self._hospital_ids.items()}
        self._departments = {str(r.fields["department_name"]).lower() for r in self.records
                             if isinstance(r.fields.get("department_name"), str) and r.fields["department_name"].strip()}
        # places a count may name: authorized hospitals, departments and locations seen in this request
        self._known_places = set(self._hospital_ids) | self._departments | {
            str(v).lower() for r in self.records for p, v in r.fields.items()
            if leaf(p) == "location" and isinstance(v, str)} | {
            str(l.arguments["location"]).lower() for l in self.record_lookups if isinstance(l.arguments.get("location"), str)}
        self._lookup_by_index = {l.result_index: l for l in self.lookups}
        self.place_names = {str(v).lower() for r in self.records for p, v in r.fields.items()
                            if leaf(p) in ("hospital_name", "department_name") and isinstance(v, str) and len(v) > 3}
        self._passage_sentences = [(d, t) for d in self.passages for t in split_sentences(d.text or "")]
        self._conv_text = " \n".join(c.text or "" for c in self.conversation if c.speaker == "user").lower()
        self._conv_sentences = [extract(t) for c in self.conversation if c.speaker == "user"
                                for t in split_sentences(c.text or "")]

    # ------------------------------------------------------------------ sentence level
    def verify(self, s: Sentence) -> Optional[GroundedClaim]:
        self._add_digitless_ids(s)
        # M-1: the user's own hospital id says where, not which record the sentence is about: nothing to check
        own_hospitals = {h.lower() for h in self._authorized_hospitals or ()}
        s.atoms = [self._as_risk_level(a, s) for a in s.atoms if not (a.kind == "identifier" and a.value in own_hospitals)]
        entities = {a.value for a in s.atoms if a.kind == "identifier" and a.value in self.known_entities}
        named = {a.value for a in s.atoms if a.kind == "identifier" and self._looks_like_record_id(a.value)}
        in_names = self._name_number_spans(s)  # M-1: the 2 of "Demo Bedside Monitor 2" is a name, not a quantity
        cited = self._cited_documents(s)
        claim_class = self._classify(s, entities, cited)
        scope = self._scope(s, entities | named)  # a named id with no record behind it scopes to nothing
        bound = self._clause_subjects(s)  # AI-10.3: the device(s) each clause is about
        checks: List[ClaimCheck] = []
        verified_results: Set[Tuple[int, int]] = set()

        for atom in s.atoms:
            if atom.kind == "arithmetic":
                check = self._arithmetic(atom)
                checks.append(check)
                if check.status == ClaimStatus.SUPPORTED:
                    verified_results.add((atom.start, atom.end))
        for atom in s.atoms:
            check: Optional[ClaimCheck] = None
            if atom.kind == "number" and any(b <= atom.start and atom.end <= e for b, e in in_names):
                continue
            if atom.kind == "attribute" and self._part_of_absence(atom, s):
                continue  # "No devices are under maintenance": the status is part of what the absence check decides
            if atom.kind == "identifier":
                check = self._identifier(atom, s)
            elif atom.kind in BOUND_KINDS:
                if atom.kind == "number" and self._is_arith_result(atom, s, verified_results):
                    continue
                subjects = bound.get(self._clause_index(s, atom.start))
                if subjects and atom.kind == "number" and len(self._subject_groups(subjects)) > 1:
                    check = self._joint_number(atom, s, claim_class, cited, subjects)  # AI-10.4: sum / each / ?
                elif subjects:  # AI-10.3: checked against each named device's own records, never merged
                    check = self._per_subject(atom, s, claim_class, cited, subjects)
                elif self._unverifiable_subject and claim_class == ClaimClass.RECORD:
                    check = self._subject_not_retrieved(atom)
                else:
                    check = self._check_atom(atom, s, claim_class, scope, cited)
            elif atom.kind == "qualifier":  # AI-10.4: "DEV-010 is operational" - not a status IMedora records
                check = self._qualifier(atom, bound.get(self._clause_index(s, atom.start)))
            elif atom.kind == "page":
                check = self._page(atom, cited)
            elif atom.kind == "absence" and claim_class != ClaimClass.GENERAL:
                check = self._absence(atom, s, named)
            if check is not None:
                if s.user_attributed:
                    check = self._as_user_statement(atom, check, s)
                    if check.status == ClaimStatus.USER_PROVIDED:  # the user's words are never the reply's own claim
                        check.subject = check.field_kind = None
                self._tag_subject(atom, s, check)
                checks.append(check)
        checks += self._citations(s, cited)
        if not checks:
            return None
        self._settle(checks)
        for c in checks:
            c.flagged = self._flag(c, claim_class, s)
        self._fold_notes(checks)
        # AI-10.4: identifying the subject (DEV-010 exists) is not verifying the claim made about it. A sentence is
        # graded on its claim checks; if it has none, its claim was not checked - never "supported".
        graded = [c for c in checks if not self._subject_only(c, s)]
        if graded:
            status = next(st for st in SEVERITY if any(c.status == st for c in graded))
        else:
            status = ClaimStatus.UNVERIFIABLE
        return GroundedClaim(index=s.index, text=s.text, claim_class=claim_class, status=status, checks=checks)

    @staticmethod
    def _subject_only(c: ClaimCheck, s: Sentence) -> bool:
        """A verified id that only says WHO the sentence is about. An id IS the claim when the sentence says it was not
        found, when it cites a retrieved document, or when it was settled by a "there are none" check."""
        return (c.atom == AtomKind.IDENTIFIER and c.status == ClaimStatus.SUPPORTED and not s.says_not_found
                and c.match != "derived" and not any(ref.kind == EvidenceKind.DOCUMENT for ref in c.refs))

    def _as_user_statement(self, atom: Atom, check: ClaimCheck, s: Sentence) -> ClaimCheck:
        """"You said X" reports the user's words. A value with no evidence either way becomes USER_PROVIDED. A value
        the records CONTRADICT stays a contradiction (D4: "As you mentioned, X" endorses X) unless the sentence
        distances itself from it ("you mentioned X, but the records show Y", "... I cannot confirm that")."""
        if check.status not in (ClaimStatus.CONTRADICTED, ClaimStatus.UNSUPPORTED, ClaimStatus.MISATTRIBUTED):
            return check
        if check.status != ClaimStatus.UNSUPPORTED and not DISTANCING.search(s.text):
            return check
        conv = self._from_conversation(atom)
        if conv:
            check.status, check.reason = ClaimStatus.USER_PROVIDED, "FROM_CONVERSATION"
            check.refs = [conv] + list(check.refs)
        return check

    # ------------------------------------------------------------------ AI-10.3 per-device binding
    def _check_atom(self, atom: Atom, s: Sentence, cls: ClaimClass, scope: List[EvidenceItem],
                    cited: List[EvidenceItem]) -> Optional[ClaimCheck]:
        if atom.kind == "date":
            return self._date(atom, s, cls, scope, cited)
        if atom.kind == "time":
            return self._time(atom, s, cls, scope)
        if atom.kind == "number":
            return self._number(atom, s, cls, scope, cited)
        return self._attribute(atom, s, scope)

    @staticmethod
    def _clause_index(s: Sentence, pos: int) -> int:
        return next((i for i, (start, end) in enumerate(s.clauses) if start <= pos < end), -1)

    def _clause_subjects(self, s: Sentence) -> Dict[int, Set[str]]:
        """The device(s) each clause makes a claim about: the ids/names in that clause, plus coordinated subjects
        from preceding clauses that state nothing themselves ("DEV-010 and DEV-011 are active" -> both).
        Clauses naming nothing are left to the sentence-level subject (pronouns, the opened device...)."""
        out: Dict[int, Set[str]] = {}
        pending: Set[str] = set()
        for i, (start, end) in enumerate(s.clauses):
            ids = {a.value for a in s.atoms if a.kind == "identifier" and start <= a.start < end
                   and a.value not in self._document_ids
                   and (a.value in self.known_entities or self._looks_like_record_id(a.value))}
            ids = ids or self._names_in(s.text[start:end])
            if any(a.kind in BOUND_KINDS or a.kind in ("absence", "qualifier") for a in s.atoms if start <= a.start < end):
                if ids or pending:
                    out[i] = ids | pending
                pending = set()
            else:
                pending |= ids
        return out

    def _subject_groups(self, keys: Set[str]) -> List[Set[str]]:
        """Named keys grouped by the device (or record) they identify: "DEV-001" and "dev-001" are one subject;
        a key with no record of this request is its own subject - and will not be verified."""
        groups: Dict[frozenset, Set[str]] = {}
        for key in sorted(keys):
            owners = frozenset(self._owner(r) for r in self.records if r.record_type and key in r.entity_keys)
            groups.setdefault(owners or frozenset({f"missing:{key}"}), set()).add(key)
        return list(groups.values())

    def _per_subject(self, atom: Atom, s: Sentence, cls: ClaimClass, cited: List[EvidenceItem],
                     subjects: Set[str]) -> Optional[ClaimCheck]:
        """Each subject is checked against ITS records only; the claim holds only if it holds for every one."""
        saved = (self._explicit_subject, self._subject_key)
        results: List[Tuple[Set[str], ClaimCheck]] = []
        for keys in self._subject_groups(subjects):
            scope = [r for r in self.records if keys & set(r.entity_keys)]
            self._explicit_subject, self._subject_key = True, ",".join(sorted(keys))
            check = self._check_atom(atom, s, cls, scope, cited)
            if check is not None:
                self._tag_subject(atom, s, check)
                results.append((keys, check))
        self._explicit_subject, self._subject_key = saved
        if not results:
            return None
        if len(results) == 1:
            return results[0][1]
        refs: List[EvidenceReference] = []
        for _, c in results:
            refs += [r for r in c.refs if r not in refs]
        label = {id(c): ", ".join(sorted(k)) for k, c in results}
        failed = [c for _, c in results if c.status != ClaimStatus.SUPPORTED]
        first = results[0][1]
        if not failed:
            return ClaimCheck(atom=first.atom, text=first.text, value=first.value, unit=first.unit,
                              status=ClaimStatus.SUPPORTED, match=first.match, refs=refs[:12],
                              explanation="checked separately for " + "; ".join(label.values()))
        worst = min(failed, key=lambda c: SEVERITY.index(c.status))
        explanation = "; ".join(f"for {label[id(c)]}: {c.explanation or c.status.value.replace('_', ' ')}"
                                for c in failed)
        return ClaimCheck(atom=worst.atom, text=first.text, value=first.value, unit=first.unit, status=worst.status,
                          reason=worst.reason or "PER_DEVICE", refs=refs[:12], explanation=explanation,
                          conflict_values=worst.conflict_values)

    # ------------------------------------------------------------------ AI-10.4 joint numeric claims
    def _joint_number(self, atom: Atom, s: Sentence, cls: ClaimClass, cited: List[EvidenceItem],
                      subjects: Set[str]) -> Optional[ClaimCheck]:
        """A number stated about several devices at once. "Together / combined / in total" is the SUM across them,
        "each / both" holds for every one, and plain "A and B have 2 open tickets" can mean either - it is AMBIGUOUS,
        never silently read one way. Counts come only from complete lists of the trusted scope (never a search or an
        analytics total), per device, so a device with no matching record counts as 0 - if it is confirmed in scope."""
        groups = self._subject_groups(subjects)
        labels = [", ".join(sorted(k)).upper() for k in groups]
        aggregate, each = bool(AGGREGATE_WORDS.search(s.text)), bool(EACH_WORDS.search(s.text))
        if aggregate == each:
            return self._check(atom, AtomKind.NUMBER, ClaimStatus.AMBIGUOUS, "AMBIGUOUS_AGGREGATE",
                               explanation=f"it can mean each of {' and '.join(labels)} or all of them together - "
                                           "say “each” or “together”")
        record_type = JOINT_COUNT_TYPES.get(atom.extra.get("noun") or "")
        if atom.unit != "count" or record_type is None:
            if each:  # not a count of records (e.g. a measured value): checked per device as before
                return self._per_subject(atom, s, cls, cited, subjects)
            return self._check(atom, AtomKind.NUMBER, ClaimStatus.UNVERIFIABLE, "AGGREGATE_NOT_CHECKABLE",
                               explanation=f"only counts of records (tickets, assessments, calibrations...) can be "
                                           f"added up across devices, so {atom.text} cannot be checked")
        statuses = self._count_statuses(s, "ticket") if record_type == "ticket" else None
        priority = self._priority_qualifier(s, atom) if record_type == "ticket" else None
        counts, refs, problems = [], [], []
        for keys, label in zip(groups, labels):
            n, found, problem = self._count_for_device(keys, record_type, statuses, priority)
            refs += [r for r in found if r not in refs]
            if problem:
                problems.append((label, *problem))
            counts.append((label, n))
        what = f"{atom.extra.get('noun')}s"
        if problems:
            worst = min(problems, key=lambda p: SEVERITY.index(p[1]))
            return self._check(atom, AtomKind.NUMBER, worst[1], worst[2], refs[:12],
                               "; ".join(f"for {label}: {why}" for label, _, _, why in problems))
        shown = ", ".join(f"{label}: {n}" for label, n in counts)
        claimed = float(atom.value)
        if aggregate:
            total = sum(n for _, n in counts)
            if abs(total - claimed) < 1e-9:
                return self._check(atom, AtomKind.NUMBER, ClaimStatus.SUPPORTED, refs=refs[:12], match="derived",
                                   explanation=f"added up: {shown} = {total} {what}")
            return self._check(atom, AtomKind.NUMBER, ClaimStatus.CONTRADICTED, "AGGREGATE_MISMATCH", refs[:12],
                               f"together they have {total} {what} ({shown}), not {_fmt(claimed)}")
        wrong = [(label, n) for label, n in counts if abs(n - claimed) >= 1e-9]
        if not wrong:
            return self._check(atom, AtomKind.NUMBER, ClaimStatus.SUPPORTED, refs=refs[:12], match="derived",
                               explanation=f"each has {_fmt(claimed)} {what} ({shown})")
        return self._check(atom, AtomKind.NUMBER, ClaimStatus.CONTRADICTED, "PER_DEVICE_MISMATCH", refs[:12],
                           "; ".join(f"{label} has {n}" for label, n in wrong) + f", not {_fmt(claimed)} each")

    def _count_for_device(self, keys: Set[str], record_type: str, statuses: Optional[Set[str]],
                          priority: Optional[str]) -> Tuple[int, List[EvidenceReference], Optional[Tuple]]:
        """How many records of `record_type` (with the given statuses / priority) belong to ONE device, from complete
        lists only. Returns (count, refs, problem) - problem = (status, reason, explanation) when it cannot be told."""
        if not keys & self._record_entities:  # strict D5: the device must be confirmed in scope by a record
            return 0, [], (ClaimStatus.UNVERIFIABLE, "DEVICE_NOT_CONFIRMED",
                           "no IMedora record returned for this question confirms it is in your hospitals")
        category = RECORD_TYPE_CATEGORY.get(record_type)
        covering = []
        for l in self.lookups:
            if l.complete is not True or l.execution_status not in ("ok", NOT_FOUND):
                continue
            returned = [r for r in self.records if r.result_index == l.result_index]
            if (returned and not any(r.record_type == record_type for r in returned)) or \
                    (not returned and l.category != category):
                continue
            device_arg = l.arguments.get("device_id")
            if device_arg is not None and str(device_arg).lower() not in keys:
                continue  # a list for another device says nothing about this one
            implicit = IMPLICIT_LIST_FILTERS.get(l.tool_name or "")
            if implicit and not (implicit[0] == "status" and statuses and statuses <= implicit[1]):
                continue  # e.g. the open-tickets list covers "open" / "in progress" counts only
            if any(a in l.arguments for a in NARROWING_ARGS):
                continue  # filtered by something the sentence does not state
            covering.append(l)
        if not covering:
            return 0, [], (ClaimStatus.UNVERIFIABLE, "INCOMPLETE_COUNT",
                           "no complete list covering it was returned (a search, a capped list or an analytics "
                           "total cannot be counted)")
        indexes = {l.result_index for l in covering}
        pool = [r for r in self.records if r.result_index in indexes and r.record_type == record_type
                and keys & set(r.entity_keys)]
        by_id: Dict[str, Set[str]] = {}
        for r in pool:
            by_id.setdefault((r.record_id or r.evidence_id).lower(), set()).add(str(r.fields.get("status") or "").lower())
        if any(len(states) > 1 for states in by_id.values()):
            return 0, [ref_for(r, "status") for r in pool][:6], (
                ClaimStatus.CONFLICTING, "EVIDENCE_CONFLICT", "the records retrieved disagree about a status, so the "
                                                              "count cannot be established")
        for wanted, field in ((statuses, "status"), (priority, "priority")):
            if wanted and any(not r.fields.get(field) for r in pool):
                return 0, [], (ClaimStatus.UNVERIFIABLE, "FILTER_NOT_VERIFIABLE",
                               f"some records retrieved have no {field}, so the count cannot be checked")
        counted = {(r.record_id or r.evidence_id).lower(): r for r in pool
                   if (not statuses or str(r.fields.get("status") or "").lower() in statuses)
                   and (not priority or str(r.fields.get("priority") or "").lower() == priority)}
        return len(counted), [ref_for(r) for r in counted.values()] or [ref_for(l) for l in covering[:2]], None

    @staticmethod
    def _priority_qualifier(s: Sentence, atom: Atom) -> Optional[str]:
        counted = COUNT_PHRASE.match(s.text, atom.end)
        region = s.text[atom.end:counted.end()] if counted else ""
        m = re.search(r"\b(critical|high|medium|low)\b", region, re.I)
        return m.group(1).lower() if m else None

    @staticmethod
    def _as_risk_level(atom: Atom, s: Sentence) -> Atom:
        """M-1: "The current risk level for the device is medium" states a recorded risk level, not an unknown
        quality of the device."""
        if atom.kind != "qualifier" or atom.text.lower() not in LEVELS:
            return atom
        clause = s.clause_of(atom.start)
        if not re.search(r"\brisk level\b", clause, re.I) or re.search(r"\b(?:priority|criticality)\b", clause, re.I):
            return atom
        return Atom("attribute", atom.text, atom.start, atom.end, value=atom.text.lower(),
                    extra={"spec": next(a for a in ATTRIBUTES if a.name == "risk level"), "negated": False})

    def _qualifier(self, atom: Atom, subjects: Optional[Set[str]]) -> Optional[ClaimCheck]:
        """AI-10.4: a qualifier IMedora does not record about a known device ("operational", "broken", "new") is
        UNVERIFIABLE - never verified because the device itself was identified, and never inferred from another field
        (it is not mapped to a status). The recorded status is shown so the reader can compare."""
        if self._unverifiable_subject and not subjects:
            return self._subject_not_retrieved(atom)
        keys = set(subjects or ()) or (set(self._subject_key.split(",")) if self._explicit_subject and self._subject_key
                                       else set())
        if not keys:
            return None  # no hospital record is being described ("pumps are common") - not a record claim
        recorded = sorted({f"{', '.join(sorted(set(r.entity_keys) & keys)).upper() or r.record_id} is "
                           f"{r.fields['status']}" for r in self.records
                           if r.record_type == "device" and keys & set(r.entity_keys) and r.fields.get("status")})
        shown = f" (recorded: {'; '.join(recorded)})" if recorded else ""
        return self._check(atom, AtomKind.ATTRIBUTE, ClaimStatus.UNVERIFIABLE, "UNKNOWN_QUALIFIER",
                           explanation=f"“{_safe(atom.text, 30)}” is not something IMedora records about "
                                       f"{', '.join(sorted(keys)).upper()}, so it cannot be checked{shown}")

    def _subject_not_retrieved(self, atom: Atom) -> ClaimCheck:
        kind = {"date": AtomKind.DATE, "time": AtomKind.TIME, "number": AtomKind.NUMBER}.get(atom.kind, AtomKind.ATTRIBUTE)
        return self._check(atom, kind, ClaimStatus.UNVERIFIABLE, "SUBJECT_NOT_RETRIEVED",
                           explanation=f"the reply refers to {_safe(self._unverifiable_subject, 60)}, named earlier, but "
                                       "no IMedora record for it was returned for this question - it is not taken to "
                                       "be another device, so this cannot be checked")

    def _tag_subject(self, atom: Atom, s: Sentence, check: ClaimCheck) -> None:
        """Record what the sentence states about which record, for the whole-reply self-contradiction check (D7).
        Only for positive statements with a known subject - never for what the user said."""
        if check.subject or not self._subject_key or check.status == ClaimStatus.USER_PROVIDED:
            return
        if atom.kind == "attribute" and not atom.extra.get("negated"):
            check.subject, check.field_kind = self._subject_key, atom.extra["spec"].name
        elif atom.kind == "date":
            kinds = self._sentence_date_kinds(s.clause_of(atom.start))
            if len(kinds) == 1:
                check.subject, check.field_kind = self._subject_key, DATE_KIND_LABEL[next(iter(kinds))]

    @staticmethod
    def _settle(checks: List[ClaimCheck]) -> None:
        """An id named in a supported "there are none" statement was looked for and not found: that is the claim."""
        if any(c.atom == AtomKind.ABSENCE and c.status == ClaimStatus.SUPPORTED for c in checks):
            for c in checks:
                if c.atom == AtomKind.IDENTIFIER and c.status == ClaimStatus.UNSUPPORTED and c.reason in ("NO_EVIDENCE",
                                                                                                          "NOT_FOUND"):
                    c.status, c.reason, c.match = ClaimStatus.SUPPORTED, None, "derived"
                    c.explanation = "not present in the list retrieved, as the sentence states"

    @staticmethod
    def _fold_notes(checks: List[ClaimCheck]) -> None:
        """One line per missing source: when nothing was retrieved, the values that depend on it are not listed again."""
        missing = [c for c in checks if c.flagged and c.reason in ("NO_DOCUMENT_RETRIEVED", "NO_LOOKUP_MADE", "LOOKUP_FAILED")]
        if not missing:
            return
        keep = next((c for c in missing if c.atom == AtomKind.CITATION and c.text in ("document citation", "record citation")),
                    missing[0])
        for c in checks:
            if c is keep or not c.flagged:
                continue
            if c in missing or c.status == ClaimStatus.UNSUPPORTED:
                c.flagged = False

    def _classify(self, s: Sentence, entities: Set[str], cited: List[EvidenceItem]) -> ClaimClass:
        doc_ids = any(a.kind == "identifier" and (a.value in self._document_ids or self._looks_like_document_id(a.value, s))
                      for a in s.atoms)
        if (s.doc_provenance or cited or doc_ids or any(a.kind == "page" for a in s.atoms) or s.filenames
                or (s.quoted and s.doc_context)):
            return ClaimClass.DOCUMENT
        if self.passages and not self.record_lookups and not self.knowledge and any(a.kind == "number" for a in s.atoms):
            return ClaimClass.DOCUMENT  # the only source of the reply is documents: a value in any sentence comes from them
        low = s.text.lower()
        signals = (
            entities or s.record_provenance or s.record_noun_count
            or (s.device_type_count and not s.hedged)  # AI-10.2: "12 ventilators in the ICU" is a hospital count
            or any(a.kind in ("date", "attribute", "time") for a in s.atoms)
            or any(a.kind == "absence" and a.value in ("ticket", "maintenance", "risk", "qa") for a in s.atoms)
            # qvl-1.1: "there are no devices", "the stock is 0", "none are registered" after a record lookup, or
            # worded as what is registered - a claim about the hospital even when no other fact is stated
            or (any(a.kind == "absence" and a.value != "rag" for a in s.atoms)
                and (bool(self.record_lookups) or (any(a.kind == "absence" and a.value for a in s.atoms)
                                                   and bool(REGISTERED.search(s.text)))))
            or any(a.kind == "identifier" and self._looks_like_record_id(a.value) for a in s.atoms)
            or any(name in low for name in self.place_names)
            # D10b: "the ventilator" alone no longer makes a sentence a records claim - "The ventilator alarm sounds
            # after 15 seconds" is general guidance. Possessive wording ("our hospital", "your stock") is still
            # hospital-specific, and so is "this device" when the chat was opened from a device.
            or bool(HOSPITAL_DEICTIC.search(s.text))
            or (bool(self.focus) and bool(THIS_DEVICE.search(s.text)) and not s.hedged)
            or (not s.hedged and any(a.kind == "number" for a in s.atoms) and self._names_record_value(s))
        )
        return ClaimClass.RECORD if signals else ClaimClass.GENERAL

    def _names_record_value(self, s: Sentence) -> bool:
        """The sentence names a value the records hold ("The MTTR is ...", "quantity on hand ...")."""
        words = self._sentence_terms(s)
        return any(self._targets(c, words, words) for c in self._number_candidates(self.records))

    def _scope(self, s: Sentence, entities: Set[str]) -> List[EvidenceItem]:
        """The records a sentence is about (D6): the ids it names, or the records it names by name; else, for
        "it"/"the device", the record named before (earlier in this reply, else in the question or the latest earlier
        turn naming one); else the device the chat was opened from; else every record - and where several records
        then disagree, the claim is ambiguous (statuses, dates and numbers alike)."""
        keys = set(entities) or self._named_by_text(s)
        carried = False
        self._unverifiable_subject = None
        if keys:
            named_records = keys & self._record_entities
            if named_records:
                self._last_subject, self._unresolved_subject = named_records, None
            else:  # AI-10.3: a device named with no record - "it" will refer to IT, never to an older subject
                self._last_subject, self._unresolved_subject = set(), ", ".join(sorted(keys)).upper()
        elif PRONOUN_SUBJECT.search(s.text) and self._last_subject:
            keys, carried = set(self._last_subject), True
        elif PRONOUN_SUBJECT.search(s.text) and self._unresolved_subject:
            self._unverifiable_subject = self._unresolved_subject  # never silently the opened device instead
        elif (PRONOUN_SUBJECT.search(s.text) or s.deictic) and self.focus:
            keys = set(self.focus)
        scope = [r for r in self.records if keys & set(r.entity_keys)] if keys else self.records
        # AI-10.2: "it" stands for ONE device - carried over from a sentence naming several, it does not say which
        devices = {self._owner(r) for r in scope if r.record_type}
        self._explicit_subject = bool(keys) and not (carried and len(devices) > 1)
        self._subject_key = ",".join(sorted(keys)) if self._explicit_subject else None
        return scope

    def _named_by_text(self, s: Sentence) -> Set[str]:
        """Records the sentence names by their name ("the HEPA Filter", "the Patient Monitor")."""
        return self._names_in(s.text)

    def _names_in(self, text: str) -> Set[str]:
        low, keys = text.lower(), set()
        for name, key in self._record_names:
            if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", low):
                keys.add(key)
        return keys

    def _conversation_subject(self) -> Set[str]:
        """The records the conversation was about before this reply: the user's question first, then earlier turns
        from the latest back - the first turn naming a device decides. AI-10.3: if that device's records were not
        returned for this request (not fetched, or hidden by AI-9), the subject is UNRESOLVED - it is never skipped
        in favour of an older turn or the opened device. Only ids are carried, never records: nothing persists
        across requests or tenants."""
        turns = [c for c in self.conversation if c.text]
        question = [t for t in turns if t.speaker == "user"][-1:] if turns and turns[-1].speaker == "user" else []
        ordered = question + [t for t in reversed(turns) if t not in question]
        for turn in ordered:
            text = turn.text or ""
            low = text.lower()
            ids = {a.value for t in split_sentences(text) for a in extract(t).atoms if a.kind == "identifier"
                   and (a.value in self.known_entities or self._looks_like_record_id(a.value))}
            ids -= set(self._document_ids)
            ids |= {k for k in self._digitless_ids if re.search(rf"(?<![\w-]){re.escape(k)}(?![\w-])", low)}
            ids |= self._names_in(text)
            if not ids:
                continue
            unresolved = ids - self._record_entities
            if unresolved:
                self._unresolved_subject = ", ".join(sorted(unresolved)).upper()
                return set()
            return ids
        return set()

    def _owner(self, item: EvidenceItem) -> str:
        """Which device (else which record) a value belongs to - several owners that disagree make a claim without
        a named subject ambiguous."""
        device = item.fields.get("device_id")
        if isinstance(device, str) and device:
            return device.lower()
        if item.record_id:
            return item.record_id.lower()
        return f"aggregate:{item.result_index}:{item.evidence_id}"

    def _ambiguous(self, atom: Atom, kind: AtomKind, values: Sequence[Tuple[EvidenceItem, Optional[str], Any]],
                   what: str) -> Optional[ClaimCheck]:
        """D6: no subject could be resolved and the records of several devices hold different values."""
        if self._explicit_subject:
            return None
        owners = {self._owner(item) for item, _, _ in values}
        if len(owners) < 2 or len({str(v).lower()[:10] for _, _, v in values}) < 2:
            return None
        shown = "; ".join(f"{describe(ref_for(item))} says {_safe(v, 30)}" for item, _, v in values[:3])
        return self._check(atom, kind, ClaimStatus.AMBIGUOUS, "AMBIGUOUS_SUBJECT",
                           [ref_for(item, path) for item, path, _ in values][:6],
                           f"the sentence does not say which {what} it is about, and they differ: {shown}")

    def _add_digitless_ids(self, s: Sentence) -> None:
        """F5: ids such as "part-filter" have no digit, so the extractor cannot tell them from ordinary hyphenated
        words. Those returned by this request's lookups are recognised here."""
        taken = [(a.start, a.end) for a in s.atoms if a.kind == "identifier"]
        for key in self._digitless_ids:
            for m in re.finditer(rf"(?<![\w-]){re.escape(key)}(?![\w-])", s.text, re.I):
                if not any(m.start() < e and st < m.end() for st, e in taken):
                    s.atoms.append(Atom("identifier", m.group(0), m.start(), m.end(), value=key))
                    taken.append(m.span())
        s.atoms.sort(key=lambda a: a.start)

    def _looks_like_document_id(self, value: str, s: Sentence) -> bool:
        """An id that names a document: the "doc-" prefix, or a UUID cited the way documents are ("according to X",
        in a sentence about manuals/documents) that is not any record or lookup of this request."""
        if value in self.known_entities:
            return False
        if value.split("-")[0] == "doc":
            return True
        is_uuid = bool(re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", value))
        return is_uuid and (s.doc_provenance or s.doc_context)

    def _looks_like_record_id(self, value: str) -> bool:
        return bool(re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", value)) or (
            "-" in value and value.split("-")[0] in self.id_prefixes)

    def _flag(self, c: ClaimCheck, cls: ClaimClass, s: Sentence) -> bool:
        if c.status in (ClaimStatus.CONTRADICTED, ClaimStatus.MISATTRIBUTED, ClaimStatus.FABRICATED_SOURCE,
                        ClaimStatus.AMBIGUOUS, ClaimStatus.UNVERIFIABLE):
            return True
        if c.status == ClaimStatus.CONFLICTING:
            return c.reason != "CONFLICT_REPORTED"
        if c.status == ClaimStatus.UNSUPPORTED:
            return cls in (ClaimClass.RECORD, ClaimClass.DOCUMENT) or c.atom == AtomKind.IDENTIFIER
        if c.status == ClaimStatus.USER_PROVIDED and not s.user_attributed:
            if c.atom in (AtomKind.DATE, AtomKind.TIME, AtomKind.ATTRIBUTE):
                return cls == ClaimClass.RECORD
            return s.record_provenance
        return False

    # ------------------------------------------------------------------ helpers
    def _check(self, atom: Atom, kind: AtomKind, status: ClaimStatus, reason: Optional[str] = None,
               refs: Sequence[EvidenceReference] = (), explanation: Optional[str] = None, match: Optional[str] = None,
               value: Any = None) -> ClaimCheck:
        return ClaimCheck(atom=kind, text=atom.text, value=atom.value if value is None else value, unit=atom.unit,
                          status=status, reason=reason, refs=list(refs)[:6], explanation=explanation, match=match)

    def _from_conversation(self, atom: Atom) -> Optional[EvidenceReference]:
        if not self.conversation:
            return None
        found = False
        if atom.kind in ("identifier", "attribute"):
            needle = str(atom.value).replace("_", " ").lower()
            found = needle in self._conv_text.replace("_", " ")
        elif atom.kind in ("date", "number", "time"):
            for s in self._conv_sentences:
                for a in s.atoms:
                    if a.kind != atom.kind:
                        continue
                    if atom.kind == "date" and set(a.value) & set(atom.value):
                        found = True
                    elif atom.kind in ("number", "time") and a.value == atom.value:
                        found = True
        if not found:
            return None
        c = next(c for c in self.conversation if c.speaker == "user")
        return EvidenceReference(evidence_id=c.evidence_id, kind=EvidenceKind.CONVERSATION, note="said by the user")

    def _conflict_for(self, refs: Sequence[EvidenceReference], claimed: Set[str]) -> Optional[EvidenceConflict]:
        """A known conflict about the record field the claim relies on, involving the value the claim states."""
        for conflict in self.conflicts:
            fields = RELATED_FIELDS.get(conflict.field or "", {conflict.field})
            if not claimed & {_norm(v.value) for v in conflict.values}:
                continue
            for ref in refs:
                if ref.kind != EvidenceKind.RECORD or ref.field is None or leaf(ref.field) not in fields:
                    continue
                if conflict.covered_by_data_checks:
                    return conflict
                if (ref.record_id or "").lower() in {(v.record_id or "").lower() for v in conflict.values}:
                    return conflict
        return None

    def _with_conflict(self, check: ClaimCheck, sentence: Sentence) -> ClaimCheck:
        value = check.value
        claimed = {_norm(v) for v in value} if isinstance(value, list) else {_norm(value)}
        conflict = self._conflict_for(check.refs, claimed)
        if conflict is None:
            return check
        stated_all = all(self._mentioned(sentence.text, v.value) for v in conflict.values)
        values = "; ".join(f"{v.note if v.evidence_id == 'check' and v.note else describe(v)} says {_safe(v.value, 40)}"
                           for v in conflict.values)
        check.status = ClaimStatus.CONFLICTING
        check.reason = "CONFLICT_REPORTED" if (conflict.covered_by_data_checks or stated_all) else "EVIDENCE_CONFLICT"
        check.conflict_values = [str(v.value) for v in conflict.values if v.value is not None]
        check.explanation = f"the sources disagree about the {_safe(conflict.subject, 100)}: {values}"
        check.refs = list(check.refs) + [v for v in conflict.values if v not in check.refs]
        return check

    @staticmethod
    def _mentioned(text: str, value: Any) -> bool:
        if value in (None, ""):
            return False
        low = text.lower()
        v = str(value).lower()
        return v[:10] in low if re.match(r"\d{4}-\d{2}-\d{2}", v) else v.replace("_", " ") in low.replace("_", " ")

    # ------------------------------------------------------------------ identifiers
    def _identifier(self, atom: Atom, s: Sentence) -> Optional[ClaimCheck]:
        value = atom.value
        # D8 (AI-10.1): document ids are checked first - a retrieved document cited by its id is a valid reference,
        # and a document-like id that was not retrieved is a fabricated source, not an unknown hospital record.
        document = self._document_ids.get(value)
        if document is not None:
            return self._check(atom, AtomKind.IDENTIFIER, ClaimStatus.SUPPORTED, refs=[ref_for(document)],
                               match="exact", explanation="a document retrieved for this question")
        if self._looks_like_document_id(value, s):
            return self._check(atom, AtomKind.CITATION, ClaimStatus.FABRICATED_SOURCE, "DOCUMENT_NOT_RETRIEVED",
                               explanation=f"the reply cites the document {_safe(atom.text)}, which was not retrieved")
        if value in self.known_entities:
            refs = [ref_for(r, next((p for p, v in r.fields.items() if isinstance(v, str) and v.lower() == value), None))
                    for r in self.records if value in r.entity_keys][:3]
            if refs:
                return self._check(atom, AtomKind.IDENTIFIER, ClaimStatus.SUPPORTED, refs=refs, match="exact")
            # looked up, and no record came back (it does not exist, or is outside the user's hospitals - AI-9
            # deliberately does not say which): only "it was not found" is supported
            refs = [ref_for(l, note="looked up, nothing found") for l in self.record_lookups if value in l.entity_keys][:2]
            if s.says_not_found:
                return self._check(atom, AtomKind.IDENTIFIER, ClaimStatus.SUPPORTED, refs=refs, match="not_found",
                                   explanation="looked up and not found, as the sentence says")
            return self._check(atom, AtomKind.IDENTIFIER, ClaimStatus.UNSUPPORTED, "NOT_FOUND", refs,
                               f"no IMedora record for {_safe(atom.text)} was returned")
        if not self._looks_like_record_id(value):
            in_docs = [d for d in self.passages if value in (d.text or "").lower()]
            if in_docs:
                return self._check(atom, AtomKind.IDENTIFIER, ClaimStatus.SUPPORTED, refs=[ref_for(d) for d in in_docs],
                                   match="exact")
            return None  # not an IMedora id (a model number, a standard...) - not checked
        conv = self._from_conversation(atom)
        if conv:
            return self._check(atom, AtomKind.IDENTIFIER, ClaimStatus.USER_PROVIDED, "FROM_CONVERSATION", [conv],
                               f"{_safe(atom.text)} was mentioned in the conversation but no IMedora record for it was retrieved")
        in_docs = [d for d in self.passages if value in (d.text or "").lower()]
        if in_docs:
            return self._check(atom, AtomKind.IDENTIFIER, ClaimStatus.UNSUPPORTED, "ONLY_IN_DOCUMENT",
                               [ref_for(d) for d in in_docs],
                               f"{_safe(atom.text)} appears only in a document, not in any IMedora record retrieved")
        return self._check(atom, AtomKind.IDENTIFIER, ClaimStatus.UNSUPPORTED, "NO_EVIDENCE",
                           explanation=f"no record with the id {_safe(atom.text)} was retrieved")

    # ------------------------------------------------------------------ dates and times
    def _date_candidates(self, items: Iterable[EvidenceItem]) -> List[DateCandidate]:
        out = []
        for item in items:
            for path, value in item.fields.items():
                parsed = _parse_date(value)
                if parsed:
                    out.append(DateCandidate(parsed[0], parsed[1], parsed[2], parsed[3], item, path))
        return out

    @staticmethod
    def _sentence_date_kinds(clause: str) -> Set[str]:
        kinds = {k for k, p in SENTENCE_DATE_KINDS if p.search(clause)}
        if "due" in kinds:  # D9c: which due date - a calibration/inspection or a maintenance one
            qa, maintenance = bool(QA_WORDS.search(clause)), bool(MAINTENANCE_WORDS.search(clause))
            if qa and not maintenance:
                kinds = (kinds - {"due"}) | {"qa_due"}
            elif not maintenance:
                kinds |= {"qa_due"}  # just "due": either kind of due date
        return kinds

    def _date(self, atom: Atom, s: Sentence, cls: ClaimClass, scope: List[EvidenceItem],
              cited: List[EvidenceItem]) -> ClaimCheck:
        wanted = set(atom.value)
        tz = (atom.extra.get("tz") or "").upper()
        utc_claim = tz in ("Z", "UTC", "GMT")
        offset_utc = _claim_in_utc(atom)  # D10c: "06:30+02:00" is compared as 04:30 UTC

        def hit(c: DateCandidate) -> bool:
            if offset_utc and c.utc_iso:
                return c.utc_iso == offset_utc[0]
            return c.iso in wanted or (utc_claim and c.utc_iso in wanted)

        if cls == ClaimClass.DOCUMENT and scope is self.records:  # no hospital record named: what a document says
            return self._document_value(atom, s, cited, AtomKind.DATE)
        kinds = self._sentence_date_kinds(s.clause_of(atom.start))
        in_scope = self._date_candidates(scope)
        unclear = self._ambiguous(atom, AtomKind.DATE, [  # AI-10.2 (D6): whose date? only fine if every device agrees
            (c.item, c.path, c.iso) for c in in_scope
            if c.item.record_type and (not kinds or c.kind in kinds) and c.item.fields.get(c.path) is not None], "device")
        if unclear is not None:
            return unclear
        if atom.extra.get("ambiguous") and len(wanted) == 2:  # D11: 01/12/2026 - January 12 or December 1?
            readings = sorted(iso for iso in wanted
                              if any(c.iso == iso and (not kinds or c.kind in kinds) for c in in_scope))
            if len(readings) == 1:
                other = next(iso for iso in sorted(wanted) if iso != readings[0])
                return self._check(atom, AtomKind.DATE, ClaimStatus.AMBIGUOUS, "AMBIGUOUS_DATE",
                                   [ref_for(c.item, c.path) for c in in_scope if c.iso == readings[0]],
                                   f"{atom.text} can be read as {readings[0]} or {other}; the records show "
                                   f"{readings[0]} - write dates as YYYY-MM-DD")
        matches = [c for c in in_scope if hit(c)]
        if matches:
            if kinds:
                good = [c for c in matches if c.kind in kinds]
                if not good:
                    right = [c for c in in_scope if c.kind in kinds and c.item.fields.get(c.path) is not None]
                    wrong = matches[0]
                    label = " or ".join(sorted(DATE_KIND_LABEL[k] for k in kinds))
                    explanation = (f"{atom.text} is the {leaf(wrong.path).replace('_', ' ')} in {describe(ref_for(wrong.item))}, "
                                   f"not the {label}")
                    if right:
                        explanation += f"; the {label} recorded is " + ", ".join(sorted({r.iso for r in right}))
                    return self._check(atom, AtomKind.DATE, ClaimStatus.MISATTRIBUTED, "DATE_FIELD_MISMATCH",
                                       [ref_for(c.item, c.path) for c in matches + right], explanation)
                matches = good
            time_check = self._compare_time(atom, matches)
            if time_check is not None:
                return time_check
            check = self._check(atom, AtomKind.DATE, ClaimStatus.SUPPORTED, refs=[ref_for(c.item, c.path) for c in matches],
                                match="exact")
            return self._with_conflict(check, s)
        elsewhere = [c for c in self._date_candidates(self.records) if hit(c)]
        if elsewhere and scope is not self.records:
            return self._check(atom, AtomKind.DATE, ClaimStatus.MISATTRIBUTED, "WRONG_RECORD",
                               [ref_for(c.item, c.path) for c in elsewhere],
                               f"{atom.text} belongs to {describe(ref_for(elsewhere[0].item))}, not to the record this sentence is about")
        if kinds:
            same_kind = [c for c in in_scope if c.kind in kinds]
            label = " or ".join(sorted(DATE_KIND_LABEL[k] for k in kinds))
            # fields of that kind that exist but are empty: the date is not recorded - never inferred
            empty = [p for r in scope for p, v in r.fields.items()
                     if v is None and field_date_kind(p, r.record_type) in kinds]
            if same_kind:
                return self._check(atom, AtomKind.DATE, ClaimStatus.CONTRADICTED, "DATE_MISMATCH",
                                   [ref_for(c.item, c.path) for c in same_kind],
                                   f"the {label} in the records is " + ", ".join(sorted({c.iso for c in same_kind})) +
                                   f", not {atom.text}")
            if empty:
                return self._check(atom, AtomKind.DATE, ClaimStatus.UNSUPPORTED, "DATE_NOT_RECORDED",
                                   explanation=f"the records have no {label}, so {atom.text} cannot be confirmed")
        conv = self._from_conversation(atom)
        if conv:
            return self._check(atom, AtomKind.DATE, ClaimStatus.USER_PROVIDED, "FROM_CONVERSATION", [conv],
                               f"{atom.text} comes from the conversation, not from IMedora records")
        return self._check(atom, AtomKind.DATE, ClaimStatus.UNSUPPORTED, "NO_EVIDENCE",
                           explanation=f"{atom.text} does not appear in the records retrieved")

    def _compare_time(self, atom: Atom, matches: List[DateCandidate]) -> Optional[ClaimCheck]:
        time = atom.extra.get("time")
        if not time:
            return None
        tz = (atom.extra.get("tz") or "").upper()
        with_time = [c for c in matches if c.time]
        if not with_time:
            return self._check(atom, AtomKind.TIME, ClaimStatus.UNSUPPORTED, "TIME_NOT_RECORDED",
                               [ref_for(c.item, c.path) for c in matches],
                               f"the records give only the date, not the time in {atom.text}")
        offset_utc = _claim_in_utc(atom)
        if offset_utc:
            ok = [c for c in with_time if (c.utc_time == offset_utc[1] if c.utc_time else c.time == time)]
        else:
            ok = [c for c in with_time
                  if (c.utc_time == time if tz in ("Z", "UTC", "GMT") and c.utc_time else c.time == time)]
        if ok:
            return None
        return self._check(atom, AtomKind.TIME, ClaimStatus.CONTRADICTED, "TIME_MISMATCH",
                           [ref_for(c.item, c.path) for c in with_time],
                           f"the recorded time is {', '.join(sorted({c.item.fields[c.path] for c in with_time}))}, not {atom.text}")

    def _time(self, atom: Atom, s: Sentence, cls: ClaimClass, scope: List[EvidenceItem]) -> Optional[ClaimCheck]:
        if cls != ClaimClass.RECORD or atom.extra.get("named_zone"):
            return None  # D10c: "06:30 Cairo time" cannot be compared without a timezone database - left unchecked
        tz = (atom.extra.get("tz") or "").upper()
        cands = [c for c in self._date_candidates(scope) if c.time]
        ok = [c for c in cands if (c.utc_time == atom.value if tz in ("Z", "UTC", "GMT") and c.utc_time else c.time == atom.value)]
        if ok:
            return self._check(atom, AtomKind.TIME, ClaimStatus.SUPPORTED, refs=[ref_for(c.item, c.path) for c in ok],
                               match="exact")
        conv = self._from_conversation(atom)
        if conv:
            return self._check(atom, AtomKind.TIME, ClaimStatus.USER_PROVIDED, "FROM_CONVERSATION", [conv])
        return self._check(atom, AtomKind.TIME, ClaimStatus.UNSUPPORTED, "NO_EVIDENCE",
                           explanation=f"the time {atom.text} does not appear in the records retrieved")

    # ------------------------------------------------------------------ numbers
    def _number_candidates(self, items: Sequence[EvidenceItem]) -> List[NumberCandidate]:
        out: List[NumberCandidate] = []
        groups: Dict[int, List[EvidenceItem]] = {}
        for item in items:
            base_terms: Set[str] = set()
            label = frozenset(item.label_terms)
            siblings: Dict[str, List[Tuple[str, float]]] = {}
            for path, value in item.fields.items():
                name = leaf(path)
                if name in ENTITY_FIELDS or name.endswith("_id") or name in ("score", "page"):
                    continue
                terms = base_terms | {t for t in re.split(r"[^a-z0-9]+", path.lower()) if t and not t.isdigit()}
                if isinstance(value, bool):
                    continue
                if isinstance(value, (int, float)):
                    lookup = self._lookup_by_index.get(item.result_index)
                    out.append(NumberCandidate(float(value), item.units.get(path), item, path, terms, label=label,
                                               # AI-10.3: the "count" a search/capped list reports is not a total
                                               incomplete=name == "count" and lookup is not None
                                               and lookup.complete is False))
                    parent = path.rsplit(".", 1)[0] if "." in path else ""
                    siblings.setdefault(parent, []).append((path, float(value)))
                elif isinstance(value, str) and name not in ENTITY_FIELDS and not re.match(r"\d{4}-\d{2}-\d{2}", value):
                    # D1: a digit inside text is evidence only together with the word it labels ("Room 201"); a bare
                    # digit ("Floor 2") is never an independent value
                    for m in re.finditer(r"([A-Za-z]{2,})\s+(\d+(?:\.\d+)?)(?![\w.-])", value):
                        out.append(NumberCandidate(float(m.group(2)), None, item, path, terms, note="in text",
                                                   text_label=m.group(1).lower()))
            for parent, values in siblings.items():  # totals and shares of a distribution of counts
                units = {item.units.get(p) for p, _ in values}
                if (len(values) >= 2 and parent and len(units) == 1 and units != {"%"}
                        and all(isinstance(item.fields[p], int) for p, _ in values)):
                    total = sum(v for _, v in values)
                    unit = item.units.get(values[0][0])
                    out.append(NumberCandidate(total, unit, item, parent, set(parent.lower().split(".")),
                                               note=f"sum of {parent}", derived=True, label=label))
                    if total:
                        for p, v in values:
                            out.append(NumberCandidate(v / total * 100, "%", item, p, {leaf(p).lower()},
                                                       note=f"share of {parent}", derived=True, label=label))
            if item.from_list and item.record_type:
                groups.setdefault(item.result_index, []).append(item)
        for index, records in groups.items():  # counts over the list a tool returned
            n = len(records)
            start = len(out)
            noun = records[0].record_type.replace("_", " ") if records[0].record_type else "record"
            counted = noun.split()[-1]
            out.append(NumberCandidate(float(n), "count", records[0], None, {counted, "count"},
                                       note=f"number of {noun}s returned", derived=True, noun=counted))
            by_value: Dict[Tuple[str, str], int] = {}
            sums: Dict[str, float] = {}
            for r in records:
                for path, value in r.fields.items():
                    name = leaf(path)
                    if "." in path or "[" in path or name in ENTITY_FIELDS or name.endswith("_id"):
                        continue
                    if isinstance(value, str) and len(value) <= 30 and not re.match(r"\d{4}-\d{2}-\d{2}", value):
                        by_value[(name, value.lower())] = by_value.get((name, value.lower()), 0) + 1
                    elif isinstance(value, (int, float)) and not isinstance(value, bool):
                        sums[name] = sums.get(name, 0.0) + float(value)
            for (name, value), count in by_value.items():
                words = set(value.replace("_", " ").split()) | {noun.split()[-1]}
                out.append(NumberCandidate(float(count), "count", records[0], name, words,
                                           note=f"count of {noun}s with {name}={value}", derived=True, noun=counted))
                out.append(NumberCandidate(count / n * 100, "%", records[0], name, words,
                                           note=f"share of {noun}s with {name}={value}", derived=True))
            if n >= 2:
                for name, total in sums.items():
                    out.append(NumberCandidate(total, records[0].units.get(name), records[0], name,
                                               {name, "total"}, note=f"sum of {name} over {n} {noun}s", derived=True))
            lookup = self._lookup_by_index.get(index)
            if lookup is not None and lookup.complete is False:  # AI-10.3: a search / capped list is not "all"
                for c in out[start:]:
                    c.incomplete = True
        return out

    @staticmethod
    def _number_match(atom: Atom, c: NumberCandidate) -> Optional[str]:
        v, u, k = float(atom.value), atom.unit, atom.decimals
        if u and c.unit and u != c.unit:
            if not compatible(u, c.unit):
                return None
            converted = convert(c.value, c.unit, u)
            if converted is not None and _close(v, converted, k):
                return "converted"
            return None
        match = _close(v, c.value, k)
        if match == "rounded" and c.derived is False and float(c.value).is_integer():
            match = None  # an integer in the records is never "rounded"
        if match:
            return "derived" if c.derived and match == "exact" else match
        if u == "%" and c.unit is None and c.path and RATE_FIELD.search(c.path) and abs(c.value) <= 1:
            if _close(v, c.value * 100, k):
                return "converted"
        return None

    def _is_arith_result(self, atom: Atom, s: Sentence, verified: Set[Tuple[int, int]]) -> bool:
        for a in s.atoms:
            if a.kind == "arithmetic" and (a.start, a.end) in verified and a.start <= atom.start < a.end:
                return abs(float(atom.value) - a.value[3]) < 1e-9
        return False

    def _number(self, atom: Atom, s: Sentence, cls: ClaimClass, scope: List[EvidenceItem],
                cited: List[EvidenceItem]) -> Optional[ClaimCheck]:
        if cls == ClaimClass.DOCUMENT:
            return self._document_value(atom, s, cited, AtomKind.NUMBER)
        if atom.extra.get("year_like"):
            year_check = self._year(atom, s, scope)
            if year_check is not None:
                return year_check
        count_check = self._hospital_count(atom, s)  # AI-10.2: "There are 12 ventilators in the ICU"
        if count_check is not None:
            return count_check
        plain = self._stock_or_total(atom, s, scope, cls)
        if plain is not None:
            return plain
        cands = self._number_candidates(scope)
        if not RESULT_WORDS.search(s.text):  # AI-10.3: counts over a search/capped list only describe that search
            cands = [c for c in cands if not c.incomplete]
        clause = s.clause_of(atom.start)
        words = self._terms(clause)  # what THIS number is about: the words of its own clause...
        sentence_words = self._sentence_terms(s)
        if ANAPHOR.search(clause):  # ..."60% of them": what "them" refers to is elsewhere in the sentence
            words |= sentence_words
        promote = cls == ClaimClass.RECORD or (cls == ClaimClass.GENERAL and not s.hedged)
        # 1. the sentence names what the number is ("the MTTR is ...", "3 open tickets"): compare with THAT value
        named = [c for c in cands if self._targets(c, words, sentence_words)]
        targeted = [c for c in named if self._unit_ok(atom, c)]
        # AI-10.3: "the MTTR is 12 kg" - the unit is not the dimension of the recorded attribute the sentence names
        # (only recorded fields define a dimension; shares/totals computed here do not, and hedged general
        # statements are not checked against records)
        defined = [c for c in named if not c.derived and c.text_label is None]
        if defined and atom.unit and promote and not any(self._unit_ok(atom, c) for c in defined):
            c = defined[0]
            expected = "a plain count" if not _measured(c.unit) else f"{_unit_word(c.unit)}"
            return self._check(atom, AtomKind.NUMBER, ClaimStatus.CONTRADICTED, "INCOMPATIBLE_UNIT",
                               [ref_for(c.item, c.path)],
                               f"the {leaf(c.path or 'value').replace('_', ' ')} is {expected} in the records, so "
                               f"{atom.text} cannot be compared with it")
        if targeted:  # keep only the most specific: "3 open tickets" -> the count of OPEN tickets, not of all tickets
            best_len = max(len(self._distinctive(c)) for c in targeted)
            targeted = [c for c in targeted if len(self._distinctive(c)) == best_len]
            unclear = self._ambiguous(atom, AtomKind.NUMBER, [  # AI-10.2 (D6): whose value? several that differ
                (c.item, c.path, round(c.value, 6)) for c in targeted if not c.derived], "record")
            if unclear is not None:
                return unclear
            on_target = [(c, m) for c in targeted if (m := self._number_match(atom, c))]
            if on_target:
                if atom.unit is None and all(_measured(c.unit) for c, _ in on_target):
                    # AI-10.2: "The MTTR is 48" - a measured value is verified only with its unit stated; a count
                    # ("3 open tickets", "reorder threshold 5") is a count by definition and needs none
                    c = on_target[0][0]
                    unit = _unit_word(c.unit)
                    field = leaf(c.path or "value").replace("_", " ")
                    word = atom.extra.get("next_word")
                    if word and word.lower() not in NOT_A_UNIT:  # AI-10.3: "54.5 fortnights" - not a unit we check
                        return self._check(atom, AtomKind.NUMBER, ClaimStatus.UNSUPPORTED, "UNSUPPORTED_UNIT",
                                           [ref_for(c.item, c.path)],
                                           f"“{_safe(word, 30)}” is not a unit IMedora can check; the records give the "
                                           f"{field} in {unit}")
                    return self._check(atom, AtomKind.NUMBER, ClaimStatus.UNSUPPORTED, "MISSING_UNIT",
                                       [ref_for(c.item, c.path)],
                                       f"the records give the {field} in {unit}; {atom.text} is given without a unit")
                return self._supported_number(atom, s, on_target)
            if promote:
                shown = ", ".join(sorted({_with_unit(c.value, c.unit) for c in targeted[:4]}))
                return self._check(atom, AtomKind.NUMBER, ClaimStatus.CONTRADICTED, "NUMBER_MISMATCH",
                                   [ref_for(c.item, c.path, note=c.note) for c in targeted[:4]],
                                   f"the records show {shown}, not {atom.text}")
        # 2. a number repeated with the word that labels it in a text field ("Room 201")
        labelled = [(c, "exact") for c in cands if c.text_label and abs(c.value - float(atom.value)) < 1e-9
                    and re.search(rf"\b{re.escape(c.text_label)}\s+{re.escape(atom.text)}(?!\d|\.\d)", s.text, re.I)]
        if labelled:
            return self._supported_number(atom, s, labelled)
        # 3. D1: without a named field, only an explicit non-count unit (hours, days, %...) may match - and only a
        #    value the records hold, never a derived share/total - or a count of the SAME thing
        hits = self._unit_hits(atom, cands)
        if hits:
            fields = {leaf(c.path) for c, _ in hits if c.path and not c.derived}
            unclear = self._ambiguous(atom, AtomKind.NUMBER, [  # the same field of several records that differ
                (c.item, c.path, round(c.value, 6)) for c in cands
                if c.path and not c.derived and c.text_label is None and leaf(c.path) in fields], "record")
            if unclear is not None:
                return unclear
            return self._supported_number(atom, s, hits)
        # same number, wrong unit: "48 days" when the record says 48 hours
        same_value = [c for c in cands if c.unit and atom.unit and abs(c.value - float(atom.value)) < 1e-9
                      and c.unit != atom.unit and not c.derived]
        if same_value:
            c = same_value[0]
            return self._check(atom, AtomKind.NUMBER, ClaimStatus.CONTRADICTED, "UNIT_MISMATCH",
                               [ref_for(c.item, c.path)],
                               f"{describe(ref_for(c.item))} gives {_with_unit(c.value, c.unit)}, not {atom.text}")
        if scope is not self.records:
            elsewhere = [c for c, _ in self._unit_hits(atom, self._number_candidates(self.records)) if not c.derived]
            if elsewhere and cls == ClaimClass.RECORD:
                return self._check(atom, AtomKind.NUMBER, ClaimStatus.MISATTRIBUTED, "WRONG_RECORD",
                                   [ref_for(c.item, c.path) for c in elsewhere[:3]],
                                   f"{atom.text} belongs to {describe(ref_for(elsewhere[0].item))}, not to the record this sentence is about")
        # D2 (AI-10.1): a tool argument is never evidence - it was chosen by the model, possibly from the user's words.
        conv = self._from_conversation(atom)
        if conv:
            return self._check(atom, AtomKind.NUMBER, ClaimStatus.USER_PROVIDED, "FROM_CONVERSATION", [conv],
                               f"{atom.text} comes from the conversation, not from IMedora records")
        if cls == ClaimClass.GENERAL:
            k = [e for e in self.knowledge + self.passages if self._value_in_text(atom, e.text or "")]
            if k:
                return self._check(atom, AtomKind.NUMBER, ClaimStatus.SUPPORTED, refs=[ref_for(e) for e in k[:2]],
                                   match="exact")
            return self._check(atom, AtomKind.NUMBER, ClaimStatus.GENERAL_KNOWLEDGE, "GENERAL_STATEMENT",
                               explanation="general statement, not checked against hospital records")
        return self._check(atom, AtomKind.NUMBER, ClaimStatus.UNSUPPORTED, "NO_EVIDENCE",
                           explanation=f"{atom.text} does not appear in, and cannot be calculated from, the records retrieved")

    def _supported_number(self, atom: Atom, s: Sentence, hits: List[Tuple[NumberCandidate, str]]) -> ClaimCheck:
        best = sorted(hits, key=lambda h: ["exact", "converted", "derived", "rounded"].index(h[1]))
        c, m = best[0]
        note = c.note or (f"converted from {_with_unit(c.value, c.unit)}" if m == "converted" else None)
        check = self._check(atom, AtomKind.NUMBER, ClaimStatus.SUPPORTED,
                            refs=[ref_for(h[0].item, h[0].path, note=h[0].note) for h in best[:3]], match=m,
                            explanation=note)
        return self._with_conflict(check, s)

    def _sentence_terms(self, s: Sentence) -> Set[str]:
        return self._terms(s.text)

    @staticmethod
    def _terms(text: str) -> Set[str]:
        words = set(re.findall(r"[a-z0-9]+", text.lower()))
        words |= {w[:-1] for w in words if w.endswith("s")}
        words |= {TERM_SYNONYMS[w] for w in list(words) if w in TERM_SYNONYMS}
        if "on hand" in text.lower() or "in stock" in text.lower():
            words |= {"quantity", "hand"}
        return words

    @staticmethod
    def _distinctive(c: NumberCandidate) -> Set[str]:
        def clean(terms: Iterable[str]) -> Set[str]:
            out = {t for t in terms if t not in GENERIC_TERMS and t not in STOPWORDS and len(t) > 2 and not t.isdigit()}
            # words that only restate the unit ("compliance_rate_pct" is named by "compliance")
            out -= {"hours", "days", "minutes", "value", "percentages", "counts", "statistics", "pct", "rate"}
            return {t[:-1] if t.endswith("s") and len(t) > 4 else t for t in out}
        return clean(c.terms) or clean(c.label)

    def _targets(self, c: NumberCandidate, words: Set[str], sentence_words: Optional[Set[str]] = None) -> bool:
        """The sentence names what this value measures (every distinctive word of its field / metric). A count also
        needs what it counts somewhere in the sentence: "7 repeated failures" is not the number of DEVICES found."""
        terms = self._distinctive(c)
        if not terms or c.note == "in text":
            return False
        nouns = self._nouns(c)
        if nouns and not nouns & (sentence_words if sentence_words is not None else words):
            return False
        return terms <= words or (len(terms) >= 2 and len(terms & words) >= len(terms) - 1 and len(terms & words) >= 2)

    @staticmethod
    def _nouns(c: NumberCandidate) -> Set[str]:
        """What a count candidate counts (empty for values that are not counts)."""
        if c.unit != "count":
            return set()
        if c.noun:  # derived from a list of records of one type
            return set(RECORD_TYPE_NOUNS.get(c.item.record_type or "", {c.noun}))
        nouns = {t[:-1] if t.endswith("s") and len(t) > 4 else t for t in c.terms} - GENERIC_TERMS - NOT_NOUNS
        nouns |= CATEGORY_NOUNS.get(c.item.category or "", set())
        if c.item.unit_noun:
            nouns.add(c.item.unit_noun)
        return nouns

    @staticmethod
    def _unit_ok(atom: Atom, c: NumberCandidate) -> bool:
        if atom.unit is None:
            # a derived share is never matched to a bare number; a recorded percentage field may be named without
            # its "%" - and is then reported as a missing unit (AI-10.2), never verified
            return c.unit != "%" or not c.derived
        if c.unit is None:
            # AI-10.3: a field with no unit holds a plain count or number - a measured claim ("3 hours") never matches
            # it; the one exception is a rate stored as a fraction (0.85) stated as a percentage
            return not _measured(atom.unit) or (atom.unit == "%" and bool(c.path and RATE_FIELD.search(c.path)))
        return compatible(atom.unit, c.unit)

    def _unit_hits(self, atom: Atom, cands: Sequence[NumberCandidate]) -> List[Tuple[NumberCandidate, str]]:
        """Matches allowed WITHOUT a named field (decision 3): an explicit non-count unit against a value the records
        hold (not a derived share/total, not a digit in text), or a count against a count of the same thing."""
        unit, hits = atom.unit, []
        if unit is None:
            return hits
        for c in cands:
            if c.text_label is not None:
                continue
            if unit == "count":
                if c.unit != "count" or atom.extra.get("noun") not in self._nouns(c):
                    continue
            else:
                rate_fraction = unit == "%" and c.unit is None and c.path and RATE_FIELD.search(c.path)
                if c.derived or not (rate_fraction or (c.unit and dimension(c.unit) == dimension(unit))):
                    continue
            m = self._number_match(atom, c)
            if m:
                hits.append((c, m))
        return hits

    def _year(self, atom: Atom, s: Sentence, scope: List[EvidenceItem]) -> Optional[ClaimCheck]:
        """D9a: a bare year ("installed in 2019") is a date claim about the sentence's record and date kind."""
        year = str(int(atom.value))
        kinds = self._sentence_date_kinds(s.clause_of(atom.start))
        in_scope = self._date_candidates(scope)
        same_year = [c for c in in_scope if c.iso[:4] == year and (not kinds or c.kind in kinds)]
        if same_year:
            return self._check(atom, AtomKind.DATE, ClaimStatus.SUPPORTED,
                               refs=[ref_for(c.item, c.path) for c in same_year], match="exact")
        recorded = [c for c in in_scope if kinds and c.kind in kinds]
        if recorded:
            label = " or ".join(sorted(DATE_KIND_LABEL[k] for k in kinds))
            return self._check(atom, AtomKind.DATE, ClaimStatus.CONTRADICTED, "DATE_MISMATCH",
                               [ref_for(c.item, c.path) for c in recorded],
                               f"the {label} in the records is " + ", ".join(sorted({c.iso for c in recorded})) +
                               f", not in {year}")
        return None  # not about a recorded date: checked like any other number

    def _value_in_text(self, atom: Atom, text: str) -> bool:
        for sentence in split_sentences(text):
            for a in extract(sentence).atoms:
                if a.kind == atom.kind and a.kind == "number":
                    if (a.unit == atom.unit or not atom.unit or not a.unit) and _close(float(atom.value), float(a.value), atom.decimals):
                        return True
                    if a.unit and atom.unit and (conv := convert(float(a.value), a.unit, atom.unit)) is not None \
                            and _close(float(atom.value), conv, atom.decimals):
                        return True
                if a.kind == atom.kind == "date" and set(a.value) & set(atom.value):
                    return True
        return False

    # ------------------------------------------------------------------ documents
    def _cited_documents(self, s: Sentence) -> List[EvidenceItem]:
        low = s.text.lower()
        cited = []
        for d in self.documents:
            names = [n.lower() for n in (d.document_title, d.document_id) if n and len(n) >= 4]
            if any(n in low for n in names) and d.document_id not in {c.document_id for c in cited}:
                cited.append(d)
        if not cited and s.doc_context:  # named by its printed title or by its words: pages and values are its own too
            for m in QUOTED.finditer(s.text):
                for d in self._quote_sources(m, s, self.passages):
                    if d.document_id not in {c.document_id for c in cited}:
                        cited.append(d)
        return cited

    @staticmethod
    def _quote_sources(m: "re.Match[str]", s: Sentence, passages: Sequence[EvidenceItem]) -> List[EvidenceItem]:
        """The passages that really hold a quoted text of three words or more, word for word. A quote used as the NAME of a
        source must be that document's printed title (its running page header): a document that only mentions another one
        ("see the Atlan handbook") is no evidence that the other one was retrieved."""
        quote = quote_words(m.group(1))
        if len(quote) < MIN_QUOTE_WORDS:
            return []
        is_name = bool(NAMES_SOURCE_BEFORE.search(s.text[:m.start()]) or NAMES_SOURCE_AFTER.match(s.text[m.end():])
                       or SOURCE_LIKE.search(m.group(1)))
        return [d for d in passages if (_in_page_header(quote, d) if is_name else _holds(quote, d.text or ""))]

    def _passages_from(self, cited: Sequence[EvidenceItem]) -> List[EvidenceItem]:
        """The passages of the cited documents; every retrieved passage when the sentence cites none."""
        ids = {c.document_id for c in cited}
        return [d for d in self.passages if not cited or d.document_id in ids]

    def _passages_of(self, docs: Sequence[EvidenceItem]) -> List[Tuple[EvidenceItem, str]]:
        ids = {d.document_id for d in docs}
        return [(d, t) for d, t in self._passage_sentences if d.document_id in ids]

    def _document_value(self, atom: Atom, s: Sentence, cited: List[EvidenceItem], kind: AtomKind) -> ClaimCheck:
        if not self.passages:
            return self._check(atom, kind, ClaimStatus.UNSUPPORTED, "NO_DOCUMENT_RETRIEVED",
                               explanation="no document passage was retrieved for this question")
        title_words = {w.lower() for d in self.documents for w in re.findall(r"[a-z0-9]+", (d.document_title or "").lower())}
        claim_words = content_words(s.text) - title_words
        m = next((m for m in QUOTED.finditer(s.text) if m.start(1) <= atom.start and atom.end <= m.end(1)), None)
        if m is not None:
            # A quotation proves its value only when it says itself what the value is and the sentence adds no topic of its
            # own. Otherwise what the sentence says NEXT TO the quotation is the claim: its words must fit the passage.
            claim_words = content_words(s.text[:m.start()] + " " + s.text[m.end():]) - title_words
            sources = self._quote_sources(m, s, self._passages_from(cited))
            if not claim_words and sources and len(content_words(m.group(1))) >= 2:
                return self._check(atom, kind, ClaimStatus.SUPPORTED, refs=[ref_for(d) for d in sources[:3]], match="exact",
                                   explanation="part of a word-for-word quotation of the retrieved passage")
            if not claim_words:
                return self._check(atom, kind, ClaimStatus.UNSUPPORTED, "NO_TOPICAL_SUPPORT",
                                   explanation=f"the quotation does not say what {atom.text} is about")
        need = 1 if len(claim_words) <= 3 else 2
        pool = self._passages_of(cited) if cited else self._passage_sentences

        def topical(text: str) -> bool:
            return len(claim_words & content_words(text)) >= need

        support = [(d, t) for d, t in pool if self._value_in_text(atom, t) and topical(t)]
        if support:
            check = self._check(atom, kind, ClaimStatus.SUPPORTED, refs=[ref_for(d) for d, _ in support[:3]], match="exact")
            if kind == AtomKind.NUMBER and atom.unit:
                chunks = {d.chunk_id or d.evidence_id for d, _ in support}
                rivals = [(d, v) for d, v in self._document_rivals(atom, claim_words, need, self._passage_sentences)
                          if (d.chunk_id or d.evidence_id) not in chunks]
                if rivals:  # another passage on the same topic gives a different value: keep both, choose neither
                    check.status = ClaimStatus.CONFLICTING
                    check.reason = ("CONFLICT_REPORTED" if all(self._value_stated(s.text, v) for _, v in rivals)
                                    else "DOCUMENT_CONFLICT")
                    listed = "; ".join(f"{describe(ref_for(d))} says {_safe(v, 30)}"
                                       for d, v in [(support[0][0], atom.text)] + rivals[:3])
                    check.explanation = f"the retrieved documents disagree: {listed}"
                    check.refs += [ref_for(d) for d, _ in rivals[:3]]
                    check.conflict_values = [atom.text] + [v for _, v in rivals]
            return check
        if cited:
            other = [(d, t) for d, t in self._passage_sentences
                     if d.document_id not in {c.document_id for c in cited} and self._value_in_text(atom, t) and topical(t)]
            if other:
                return self._check(atom, kind, ClaimStatus.MISATTRIBUTED, "WRONG_DOCUMENT", [ref_for(d) for d, _ in other[:3]],
                                   f"{atom.text} comes from {describe(ref_for(other[0][0]))}, not from the document cited")
        mentions = [(d, t) for d, t in pool if self._value_in_text(atom, t)]
        if kind == AtomKind.NUMBER and atom.unit:
            rivals = self._document_rivals(atom, claim_words, need, pool)
            if rivals:  # the passage about this gives another value
                listed = "; ".join(f"{describe(ref_for(d))} says {_safe(v, 30)}" for d, v in rivals[:4])
                return self._check(atom, kind, ClaimStatus.CONTRADICTED, "NUMBER_MISMATCH",
                                   [ref_for(d) for d, _ in rivals[:4]], f"the retrieved documents say: {listed}")
        if mentions:
            return self._check(atom, kind, ClaimStatus.UNSUPPORTED, "NO_TOPICAL_SUPPORT", [ref_for(d) for d, _ in mentions[:2]],
                               f"{atom.text} appears in a retrieved document, but not in a passage about this")
        return self._check(atom, kind, ClaimStatus.UNSUPPORTED, "NO_EVIDENCE",
                           explanation=f"{atom.text} does not appear in the documents retrieved")

    def _document_rivals(self, atom: Atom, claim_words: Set[str], need: int,
                         pool: List[Tuple[EvidenceItem, str]]) -> List[Tuple[EvidenceItem, str]]:
        """Passage sentences on the same topic that state ONE value of the same dimension, different from the claim's.
        (Sentences with several values of that dimension are skipped: which one is meant cannot be told in code.)"""
        dim = dimension(atom.unit)
        out: List[Tuple[EvidenceItem, str]] = []
        for d, text in pool:
            if len(claim_words & content_words(text)) < need:
                continue
            values = [a for a in extract(text).atoms if a.kind == "number" and a.unit and dimension(a.unit) == dim]
            if len(values) != 1:
                continue
            a = values[0]
            converted = convert(float(a.value), a.unit, atom.unit)
            if converted is None:
                continue  # months vs years, temperatures: never converted, so not compared
            if not _close(float(atom.value), converted, atom.decimals):
                out.append((d, a.text))
        return out

    @staticmethod
    def _value_stated(text: str, value_text: str) -> bool:
        text, value_text = as_digits(text), as_digits(value_text)
        number = re.match(r"-?\d+(?:\.\d+)?", value_text.strip())
        return bool(number) and re.search(rf"(?<![\d.]){re.escape(number.group(0))}(?![\d])", text) is not None

    def _page(self, atom: Atom, cited: List[EvidenceItem]) -> ClaimCheck:
        pages = set(atom.value)
        if not self.passages:
            return self._check(atom, AtomKind.CITATION, ClaimStatus.FABRICATED_SOURCE, "NO_DOCUMENT_RETRIEVED",
                               explanation=f"the reply cites {atom.text}, but no document passage was retrieved")
        pool = [d for d in self.passages if not cited or d.document_id in {c.document_id for c in cited}]
        good = [d for d in pool if d.page in pages]
        if good:
            return self._check(atom, AtomKind.CITATION, ClaimStatus.SUPPORTED, refs=[ref_for(d) for d in good[:3]], match="exact")
        other = [d for d in self.passages if d.page in pages]
        if other:
            return self._check(atom, AtomKind.CITATION, ClaimStatus.MISATTRIBUTED, "WRONG_DOCUMENT",
                               [ref_for(d) for d in other[:3]], f"{atom.text} is from {describe(ref_for(other[0]))}, "
                                                                 "not from the document cited")
        known = sorted({d.page for d in pool if d.page})
        return self._check(atom, AtomKind.CITATION, ClaimStatus.FABRICATED_SOURCE, "PAGE_NOT_RETRIEVED",
                           [ref_for(d) for d in pool[:2]],
                           f"{atom.text} was not among the retrieved passages" +
                           (f" (pages retrieved: {', '.join(map(str, known))})" if known else " (no page numbers are known)"))

    def _citations(self, s: Sentence, cited: List[EvidenceItem]) -> List[ClaimCheck]:
        checks = []
        pseudo = Atom("citation", "", 0, 0)
        titles = [(d.document_title or "").lower() for d in self.documents] + [(d.document_id or "").lower() for d in self.documents]
        sources = [str(d.retrieval.get("source", "")).lower() for d in self.documents]
        for name in s.filenames:
            low = name.lower()
            if not any(low in t or (t and t in low) for t in titles + sources if t):
                pseudo.text = name
                checks.append(self._check(pseudo, AtomKind.CITATION, ClaimStatus.FABRICATED_SOURCE, "DOCUMENT_NOT_RETRIEVED",
                                          explanation=f"the reply cites {_safe(name)}, which was not retrieved", value=name))
        if s.doc_context:
            for m in QUOTED.finditer(s.text):
                quoted = m.group(1)
                q = quoted.lower()
                pool = self._passages_from(cited)
                if not any(q in t or (t and t in q) for t in titles if t) and not self._quote_sources(m, s, pool):
                    pseudo.text = f"“{quoted}”"
                    checks.append(self._check(pseudo, AtomKind.CITATION, ClaimStatus.FABRICATED_SOURCE,
                                              "DOCUMENT_NOT_RETRIEVED", value=quoted,
                                              explanation=f"the reply cites “{_safe(quoted)}”, which was not retrieved"))
        for d in cited:
            pseudo.text = d.document_title or d.document_id or ""
            checks.append(self._check(pseudo, AtomKind.CITATION, ClaimStatus.SUPPORTED, refs=[ref_for(d)], match="exact",
                                      value=d.document_id))
        if s.doc_provenance and not cited and not self.passages:
            pseudo.text = "document citation"
            checks.append(self._check(pseudo, AtomKind.CITATION, ClaimStatus.FABRICATED_SOURCE, "NO_DOCUMENT_RETRIEVED",
                                      explanation="the reply refers to a document, but no document was retrieved for this question"))
        if s.record_provenance:
            pseudo.text = "record citation"
            made = self.record_lookups
            if not made:
                checks.append(self._check(pseudo, AtomKind.CITATION, ClaimStatus.FABRICATED_SOURCE, "NO_LOOKUP_MADE",
                                          explanation="the reply refers to the records, but no record lookup was made for this question"))
            elif all(l.execution_status in FAILED for l in made):
                checks.append(self._check(pseudo, AtomKind.CITATION, ClaimStatus.FABRICATED_SOURCE, "LOOKUP_FAILED",
                                          [ref_for(l) for l in made[:3]],
                                          explanation="the reply refers to the records, but every record lookup failed"))
        return checks

    # ------------------------------------------------------------------ attributes
    def _attribute(self, atom: Atom, s: Sentence, scope: List[EvidenceItem]) -> ClaimCheck:
        spec = atom.extra["spec"]
        negated = atom.extra.get("negated", False)
        values = [(r, p, v) for r in scope for p, v in r.fields.items()
                  if leaf(p) in spec.fields and "[" not in p and "." not in p and v is not None
                  and (not spec.record_types or r.record_type in spec.record_types)]
        if spec.name == "risk level" and not HISTORICAL.search(s.clause_of(atom.start)):
            values = self._current_risk(values)  # D9b: "current"/present tense = the latest assessment only
        if values:  # D6: whose status? only fine if every device agrees
            unclear = self._ambiguous(atom, AtomKind.ATTRIBUTE, values, "device")
            if unclear is not None:
                return unclear
        if not values:
            used = [l for l in self.record_lookups if l.execution_status in ("ok", NOT_FOUND)
                    and (any(isinstance(v, str) and _norm(v) == _norm(atom.value) for v in l.arguments.values())
                         or (l.tool_name in DEVICE_LIST_TOOLS and f"_{atom.value}_" in (l.tool_name or "")))]
            if used and QUERY_WORDS.search(s.text):  # it says what was searched for, not what a device is
                return self._check(atom, AtomKind.ATTRIBUTE, ClaimStatus.SUPPORTED, refs=[ref_for(l) for l in used[:2]],
                                   match="derived", explanation="the filter this lookup used")
            conv = self._from_conversation(atom)
            if conv:
                return self._check(atom, AtomKind.ATTRIBUTE, ClaimStatus.USER_PROVIDED, "FROM_CONVERSATION", [conv],
                                   f"the {spec.name} “{_safe(atom.text, 40)}” comes from the conversation, not from IMedora records")
            return self._check(atom, AtomKind.ATTRIBUTE, ClaimStatus.UNSUPPORTED, "NO_EVIDENCE",
                               explanation=f"no {spec.name} was retrieved for this, so “{_safe(atom.text, 40)}” cannot be confirmed")
        matching = [(r, p, v) for r, p, v in values if str(v).lower() == atom.value]
        refs = [ref_for(r, p) for r, p, _ in (matching or values)][:6]
        if negated:
            if matching:
                return self._check(atom, AtomKind.ATTRIBUTE, ClaimStatus.CONTRADICTED, "VALUE_MISMATCH", refs,
                                   f"{describe(refs[0])} says {spec.name} is {matching[0][2]}")
            return self._check(atom, AtomKind.ATTRIBUTE, ClaimStatus.SUPPORTED, refs=refs, match="exact")
        if matching:
            check = self._check(atom, AtomKind.ATTRIBUTE, ClaimStatus.SUPPORTED, refs=refs, match="exact")
            return self._with_conflict(check, s)
        shown = "; ".join(f"{describe(ref_for(r))} says {_safe(v, 30)}" for r, _, v in values[:3])
        return self._check(atom, AtomKind.ATTRIBUTE, ClaimStatus.CONTRADICTED, "VALUE_MISMATCH", refs,
                           f"the {spec.name} is not {atom.value.replace('_', ' ')}: {shown}")

    # ------------------------------------------------------------------ hospital counts (AI-10.2, hardened AI-10.3)
    def _hospital_count(self, atom: Atom, s: Sentence) -> Optional[ClaimCheck]:
        """A count of devices (of a type), tickets or parts in a hospital / department / status / risk level.

        Verified only by a COMPLETE list returned by the AI-9 session (not a search, not capped) whose own filters
        are all part of what the sentence counts, recounted here. Every qualifier in the sentence must be checkable:
        either the list itself applied it, or every counted record carries the field - otherwise UNVERIFIABLE.
        Hospitals are identified only through records inside the trusted scope; an unknown or unauthorized place is
        never counted, and "our hospital" is AMBIGUOUS when the user's scope has several. Analytics totals are never
        mixed in. Returns None for plain list counts ("5 devices in the Main Building", AI-10.1 rules)."""
        noun = atom.extra.get("noun")
        kind = "device" if noun in DEVICE_TYPES or noun == "device" else COUNT_RECORD_TYPES.get(noun or "")
        if atom.unit != "count" or kind is None or s.hedged:
            return None
        typed = noun in DEVICE_TYPES
        hospitals, departments, unknown, unknown_is_hospital = self._places(s)
        whole_hospital = bool(WHOLE_HOSPITAL.search(s.text))
        risk = self._risk_qualifier(s, atom) if kind == "device" else None
        if not (typed or hospitals or departments or unknown or whole_hospital or risk):
            return None
        what = f"{noun}s" if noun else "records"

        def unverifiable(reason: str, why: str, refs: Sequence[EvidenceReference] = ()) -> ClaimCheck:
            return self._check(atom, AtomKind.NUMBER, ClaimStatus.UNVERIFIABLE, reason, refs, why)

        if unknown and (unknown_is_hospital or kind == "device"):
            return unverifiable("PLACE_NOT_RETRIEVED",
                                f"no IMedora records for {_safe(unknown, 60)} within your hospitals were returned for "
                                f"this question, so the count of {what} there cannot be checked")
        if (departments or unknown) and kind != "device":
            return unverifiable("FILTER_NOT_VERIFIABLE",
                                f"{kind.replace('_', ' ')} records carry no department, so a count of {what} in "
                                f"{_safe(', '.join(sorted(departments)) or unknown, 60)} cannot be checked")
        scope_hospitals = sorted(self._authorized_hospitals or {r.hospital_id for r in self.records
                                                                 if r.record_type == kind and r.hospital_id})
        if whole_hospital and not hospitals and len(scope_hospitals) > 1:
            return self._check(atom, AtomKind.NUMBER, ClaimStatus.AMBIGUOUS, "AMBIGUOUS_SCOPE",
                               explanation=f"your access covers several hospitals ({', '.join(scope_hospitals)}) and "
                                           "the sentence does not say which one it counts")
        statuses = self._count_statuses(s, kind)
        where = (f" in {', '.join(sorted(departments))}" if departments else "") + \
                (f" at {', '.join(sorted(self._hospital_names.get(h, h) for h in hospitals))}" if hospitals else "")
        base = [l for l in self.lookups if self._covers(l, kind, noun, typed, departments, hospitals, statuses, risk, s)]
        if not base:
            return unverifiable("INCOMPLETE_COUNT",
                                f"no complete list of {what}{where} was returned for this question (a search, a capped "
                                "list, a narrower list or an analytics total cannot be counted), so the count cannot "
                                "be checked", [ref_for(l) for l in self.record_lookups[:3]])
        pool = [r for r in self.records if r.result_index in {l.result_index for l in base} and r.record_type == kind]
        covering = base
        if risk:  # the risk level must have been applied by the list, or be recorded on every device
            covering = [l for l in base if self._risk_filtered(l, risk)
                        or all(r.fields.get("current_risk_level") for r in pool if r.result_index == l.result_index)]
            if not covering:
                return unverifiable("FILTER_NOT_VERIFIABLE",
                                    f"the lists retrieved do not record the risk level of each device, so a count of "
                                    f"{risk} {what}{where} cannot be checked", [ref_for(l) for l in base[:3]])
            pool = [r for r in pool if r.result_index in {l.result_index for l in covering}]
        missing = [f for f, wanted in (("department_name", departments), ("status", statuses)) if wanted
                   and any(not r.fields.get(f) for r in pool)]
        if missing:
            return unverifiable("FILTER_NOT_VERIFIABLE",
                                f"some {what} retrieved have no {missing[0].replace('_', ' ')}, so the count cannot "
                                "be checked", [ref_for(l) for l in covering[:3]])
        counted: Dict[str, EvidenceItem] = {}
        for r in pool:
            if self._counts_as(r, noun, typed, departments, hospitals, statuses, risk):
                counted[(r.record_id or r.evidence_id).lower()] = r
        n = len(counted)
        refs = [ref_for(r, note=f"counted: {n} {what}{where}") for r in list(counted.values())[:6]] or \
               [ref_for(l) for l in covering[:3]]
        if abs(float(atom.value) - n) < 1e-9:
            return self._check(atom, AtomKind.NUMBER, ClaimStatus.SUPPORTED, refs=refs, match="derived",
                               explanation=f"recounted: {n} {what}{where}")
        return self._check(atom, AtomKind.NUMBER, ClaimStatus.CONTRADICTED, "COUNT_MISMATCH", refs,
                           f"the complete list retrieved has {n} {what}{where}, not {_fmt(float(atom.value))}")

    def _places(self, s: Sentence) -> Tuple[Set[str], Set[str], Optional[str], bool]:
        """(authorized hospital ids named, departments named, an unknown/unauthorized place, whether that place is a
        hospital). Hospitals are resolved only through records of the trusted scope (see __init__)."""
        low = s.text.lower()
        hospitals = {hid for name, hid in self._hospital_ids.items()
                     if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", low)}
        departments = {d for d in self._departments if re.search(rf"(?<![\w-]){re.escape(d)}(?![\w-])", low)}
        for name in self._unauthorized_names:  # named by a record outside the trusted scope: refused
            if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", low):
                return hospitals, departments, name.title(), True
        for m in HOSPITAL_NAME.finditer(s.text):
            if m.group(1).lower() not in self._hospital_ids:
                return hospitals, departments, m.group(1), True
        for m in PLACE_PHRASE.finditer(s.text):
            place = m.group(1).strip()
            if place.lower() in NOT_PLACES or re.match(r"[A-Za-z]+-?\d", place):
                continue
            if not any(place.lower() in known or known in place.lower() for known in self._known_places):
                return hospitals, departments, place, False
        return hospitals, departments, None, False

    @staticmethod
    def _risk_qualifier(s: Sentence, atom: Atom) -> Optional[str]:
        """"1 critical device", "2 high-risk ventilators": a risk level between the number and what it counts."""
        counted = COUNT_PHRASE.match(s.text, atom.end)
        region = s.text[atom.end:counted.end()] if counted else ""
        m = re.search(r"\b(critical|high|medium|low)\b", region, re.I)
        return m.group(1).lower() if m else None

    @staticmethod
    def _risk_filtered(lookup: EvidenceItem, risk: str) -> bool:
        implicit = IMPLICIT_LIST_FILTERS.get(lookup.tool_name or "")
        if implicit and implicit[0] == "risk":
            return implicit[1] == frozenset({risk})
        return str(lookup.arguments.get("risk_level") or "").lower() == risk

    @staticmethod
    def _count_statuses(s: Sentence, kind: str) -> Optional[Set[str]]:
        low = s.text.lower()
        words = DEVICE_STATUS_WORDS if kind == "device" else TICKET_STATUS_WORDS if kind == "ticket" else ()
        found: Set[str] = set()
        for phrase, values in words:
            if re.search(rf"(?<![\w-]){phrase}(?![\w-])", low):
                found |= set(values)
        return found or None

    def _covers(self, lookup: EvidenceItem, kind: str, noun: Optional[str], typed: bool, departments: Set[str],
                hospitals: Set[str], statuses: Optional[Set[str]], risk: Optional[str], s: Sentence) -> bool:
        """A complete list counts what the sentence counts only if every filter the list applied is part of the
        sentence's own description - an ICU list cannot count ventilators "across all departments"."""
        if lookup.complete is not True or lookup.execution_status not in ("ok", NOT_FOUND):
            return False
        returned = [r for r in self.records if r.result_index == lookup.result_index]
        if returned and not any(r.record_type == kind for r in returned):
            return False
        if not returned and lookup.category != CATEGORY_OF_KIND.get(kind):
            return False
        implicit = IMPLICIT_LIST_FILTERS.get(lookup.tool_name or "")
        if implicit:
            dimension_, allowed = implicit
            if dimension_ == "status" and not (statuses and statuses <= allowed):
                return False  # an open-tickets list covers "open" / "in progress" claims, nothing wider
            if dimension_ == "risk" and not (risk and frozenset({risk}) == allowed):
                return False  # a critical-risk list counts only critical-risk devices
            if dimension_ == "low_stock" and not re.search(r"\blow\b", s.text, re.I):
                return False
        low = s.text.lower()
        for arg, value in lookup.arguments.items():
            if not isinstance(value, str):
                continue
            v = value.lower()
            if arg == "department" and v not in departments:
                return False
            if arg == "location" and v not in low:
                return False
            if arg == "category" and not (typed and noun and (noun in v or v in noun)):
                return False
            if arg == "status" and (not statuses or statuses != {v}):
                return False
            if arg == "risk_level" and risk != v:
                return False
            if arg == "hospital_id":
                scope_hospitals = (lookup.scope or {}).get("hospital_ids") or []
                if not ((hospitals and v in hospitals) or (not hospitals and scope_hospitals == [value])):
                    return False
        return True

    @staticmethod
    def _counts_as(r: EvidenceItem, noun: Optional[str], typed: bool, departments: Set[str], hospitals: Set[str],
                   statuses: Optional[Set[str]], risk: Optional[str] = None) -> bool:
        if typed:
            label = " ".join(str(r.fields.get(f) or "") for f in ("name", "category")).lower()
            if not re.search(rf"\b{re.escape(noun)}", label):
                return False
        if departments and str(r.fields.get("department_name") or "").lower() not in departments:
            return False
        if hospitals and r.hospital_id not in hospitals:
            return False
        if statuses and str(r.fields.get("status") or "").lower() not in statuses:
            return False
        if risk and r.fields.get("current_risk_level") and str(r.fields["current_risk_level"]).lower() != risk:
            return False
        return True

    @staticmethod
    def _current_risk(values: List[Tuple[EvidenceItem, str, Any]]) -> List[Tuple[EvidenceItem, str, Any]]:
        """The device's current_risk_level plus, per device, only the most recent risk assessment."""
        latest: Dict[str, Tuple[str, Tuple[EvidenceItem, str, Any]]] = {}
        out = []
        for r, p, v in values:
            if r.record_type != "risk_assessment":
                out.append((r, p, v))
                continue
            device = str(r.fields.get("device_id") or r.record_id or r.evidence_id).lower()
            when = str(r.fields.get("assessed_at") or "")
            if device not in latest or when > latest[device][0]:
                latest[device] = (when, (r, p, v))
        return out + [entry for _, entry in latest.values()]

    # ------------------------------------------------------------------ calculations
    def _arithmetic(self, atom: Atom) -> ClaimCheck:
        a, op, b, stated = atom.value
        if op in ("/", "÷", "share") and b == 0:
            return self._check(atom, AtomKind.ARITHMETIC, ClaimStatus.CONTRADICTED, "ARITHMETIC_ERROR",
                               explanation="division by zero")
        result = {"+": a + b, "-": a - b, "−": a - b, "×": a * b, "x": a * b, "*": a * b, "/": a / (b or 1),
                  "÷": a / (b or 1), "share": a / (b or 1) * 100}[op]
        if _close(stated, result, atom.decimals):
            return self._check(atom, AtomKind.ARITHMETIC, ClaimStatus.SUPPORTED, match="derived",
                               explanation=f"recomputed: {_fmt(round(result, 4))}")
        shown = f"{_fmt(round(result, max(atom.decimals or 0, 1)))}" + ("%" if op == "share" else "")
        return self._check(atom, AtomKind.ARITHMETIC, ClaimStatus.CONTRADICTED, "ARITHMETIC_ERROR",
                           explanation=f"the calculation “{_safe(atom.text, 60)}” is wrong: it comes to {shown}")

    # ------------------------------------------------------------------ absence
    def _stock_or_total(self, atom: Atom, s: Sentence, scope: List[EvidenceItem], cls: ClaimClass) -> Optional[ClaimCheck]:
        """M-1: two plain statements that were compared with the number of records of the lookup instead:
        "the stock of batteries is 8" (the recorded quantity of that part) and "there are 2 devices without this
        filter" (the total an empty filtered list gives)."""
        if atom.unit not in (None, "count"):
            return None
        clause, noun, value = s.clause_of(atom.start), atom.extra.get("noun"), float(atom.value)
        if noun == "device" and NO_FILTER.search(clause) \
                and not self._count_statuses_in(FILTER_TEXT.sub(" ", clause).lower().replace("_", " "), "device"):
            for item in scope:
                total = item.fields.get("devices_without_this_filter")
                if isinstance(total, (int, float)):
                    ok = float(total) == value
                    return self._check(atom, AtomKind.NUMBER, ClaimStatus.SUPPORTED if ok else ClaimStatus.CONTRADICTED,
                                       None if ok else "NUMBER_MISMATCH", [ref_for(item, "devices_without_this_filter")],
                                       None if ok else f"the records show {total} devices, not {atom.text}",
                                       match="exact" if ok else None)
        if cls == ClaimClass.DOCUMENT or noun in ("record", "part") or not STOCK_QUANTITY.search(clause) \
                or re.search(r"\b(?:threshold|reorder|used|tracked|types?)\b", clause, re.I):
            return None
        rows = [r for r in scope if isinstance(r.fields.get("quantity_on_hand"), (int, float))
                and _name_words(r.fields.get("part_name")) & _name_words(s.text)]
        if len({r.fields["quantity_on_hand"] for r in rows}) != 1:
            return None  # no such part, or several with different stock: the general rules decide
        quantity = rows[0].fields["quantity_on_hand"]
        ok = float(quantity) == value
        return self._check(atom, AtomKind.NUMBER, ClaimStatus.SUPPORTED if ok else ClaimStatus.CONTRADICTED,
                           None if ok else "NUMBER_MISMATCH", [ref_for(r, "quantity_on_hand") for r in rows[:3]],
                           None if ok else f"the records show {quantity} in stock, not {atom.text}",
                           match="exact" if ok else None)

    # Rule (qvl-1.1): "there are none" is SUPPORTED only by a lookup that was not cut short and whose every filter the
    # sentence itself states. A filter by NAME that matched nothing proves nothing: the name may be spelled
    # differently. Anything else that found no record is UNSUPPORTED, whatever the wording.
    def _absence(self, atom: Atom, s: Sentence, entities: Set[str]) -> Optional[ClaimCheck]:
        category, noun, form = atom.value, atom.extra.get("noun", "records"), atom.extra.get("form")
        if DISCLAIMED.search(s.text[:atom.start]):
            return None  # "this does not mean that there are no devices": says it is NOT established
        if category == "rag":
            relevant = [l for l in self.lookups if l.category == "rag"]
        elif category is None:
            relevant = [l for l in self.lookups if l.category != "knowledge"]
        else:
            relevant = [l for l in self.lookups if l.category == category
                        or (category == "device" and l.tool_name in DEVICE_LIST_TOOLS)]

        def unsupported(reason: str, why: str, refs: Sequence[EvidenceItem] = ()) -> ClaimCheck:
            return self._check(atom, AtomKind.ABSENCE, ClaimStatus.UNSUPPORTED, reason, [ref_for(l) for l in refs[:3]],
                               f"{why}, so it cannot be said that there are none")

        if not relevant:
            return unsupported("NOT_LOOKED_UP", f"no {noun} lookup was made")
        ok = [l for l in relevant if l.execution_status == "ok"]
        empty = [l for l in relevant if l.execution_status == NOT_FOUND]
        if category is None and ok and form != "nothing":
            return None  # "no record of it": which kind of record cannot be told, so it is not checked
        if not ok and not empty:
            return unsupported("LOOKUP_FAILED", f"the {noun} lookup failed", relevant)
        if empty and QUERY_WORDS.search(s.text) and self._describes_lookup(atom, s, empty):
            # "the query for X returned no results": true of that lookup, and says nothing beyond it (match "lookup")
            return self._check(atom, AtomKind.ABSENCE, ClaimStatus.SUPPORTED, refs=[ref_for(l) for l in empty[:3]],
                               match="lookup", explanation="what the lookup returned; not that no record exists")
        pool = ok + empty
        clause = self._absence_clause(atom, s)
        subjects: Set[str] = set()
        if entities:  # D5 (strict): "there are none FOR this device"
            unconfirmed = sorted(e for e in entities if e not in self._record_entities)
            if unconfirmed:
                # a lookup's arguments are not evidence, and AI-9 answers a device outside the user's hospitals
                # with the same empty list as a device that has none: a record must show the device is in scope
                return self._check(atom, AtomKind.ABSENCE, ClaimStatus.UNSUPPORTED, "DEVICE_NOT_CONFIRMED",
                                   [ref_for(l) for l in pool[:3]],
                                   f"no IMedora record returned for this question confirms {', '.join(unconfirmed)} "
                                   f"is in your hospitals, so it cannot be said that it has no {noun}")
            subjects = self._aliases(entities)
        elif PRONOUN_SUBJECT.search(s.text) or THIS_DEVICE.search(s.text):
            subjects = self._aliases(self._last_subject or self.focus)
        elif self._names_in(s.text):
            subjects = self._aliases(self._names_in(s.text))
        proving = [l for l in pool if self._establishes(l, atom, clause, subjects)]
        found: List[EvidenceItem] = []
        undecided = False
        for r in self.records:
            if r.result_index in {l.result_index for l in ok if l in pool} and r.record_type \
                    and (not subjects or subjects & set(r.entity_keys)):
                matches = self._is_denied(r, atom, clause, s)
                undecided |= matches is None
                if matches:
                    found.append(r)
        if re.search(r"\b(?:other|additional|further|more|else)\b", atom.text, re.I):
            found, undecided = [], False  # "no other open tickets": besides the ones it lists
        if found:
            return self._check(atom, AtomKind.ABSENCE, ClaimStatus.CONTRADICTED, "RECORDS_FOUND",
                               [ref_for(r) for r in found[:4]],
                               f"the records retrieved include {len(found)} matching {noun}")
        if undecided:
            return unsupported("QUALIFIER_NOT_CHECKABLE", f"the {noun} retrieved do not show what this sentence rules out",
                               pool)
        if not proving:
            if subjects:
                return unsupported("INCOMPLETE_LOOKUP", f"the {noun} lookup was a search, an incomplete list or about "
                                                        f"something else, not one covering {', '.join(sorted(entities or subjects))}", pool)
            return unsupported("FILTERED_LOOKUP", f"the {noun} lookup was a search or used a filter that this sentence "
                                                  "does not prove by itself", pool)
        return self._check(atom, AtomKind.ABSENCE, ClaimStatus.SUPPORTED, refs=[ref_for(l) for l in proving[:3]],
                           match="exact")

    def _aliases(self, keys: Iterable[str]) -> Set[str]:
        """The other ids of the same devices (DEMO-MON-01 <-> its device_id), from their own device records."""
        keys = {k.lower() for k in keys if isinstance(k, str)}
        for r in self.records:
            if r.record_type == "device" and keys & set(r.entity_keys):
                keys |= set(r.entity_keys)
        return keys

    @staticmethod
    def _absence_clause(atom: Atom, s: Sentence) -> str:
        """The clause that says there are none ("No devices are under maintenance, and both are active")."""
        end = next((e for b, e in s.clauses if b <= atom.start < e), len(s.text))
        begin = next((b for b, e in s.clauses if b <= atom.start < e), 0)
        return s.text[begin:max(end, atom.end)]

    def _part_of_absence(self, atom: Atom, s: Sentence) -> bool:
        for a in s.atoms:
            if a.kind == "absence" and a.start < atom.end and a.value in ("device", "ticket", None):
                clause_end = next((e for b, e in s.clauses if b <= a.start < e), len(s.text))
                if atom.start < max(clause_end, a.end) and not any(
                        i.kind == "identifier" and a.end <= i.start < atom.start for i in s.atoms):
                    return True
        return False

    def _name_number_spans(self, s: Sentence) -> List[Tuple[int, int]]:
        """Where the sentence repeats, letter for letter, a recorded name that contains a digit."""
        names = {v.strip().lower() for r in self.records for p, v in r.fields.items()
                 if isinstance(v, str) and (leaf(p) == "location" or leaf(p).endswith("name"))
                 and re.search(r"[A-Za-z]", v) and re.search(r"\d", v)}
        low = s.text.lower()
        return [m.span() for n in names for m in re.finditer(rf"(?<![\w-]){re.escape(n)}(?![\w-])", low)]

    def _describes_lookup(self, atom: Atom, s: Sentence, empty: Sequence[EvidenceItem]) -> bool:
        """The sentence reports what a lookup returned: it says "no results", or names the text that was searched for."""
        if atom.extra.get("noun", "").startswith("result") or THIS_CRITERION.search(s.text[atom.end:]):
            return True
        low = s.text.lower().replace("_", " ")
        values = [str(v).lower().replace("_", " ") for l in empty for k, v in l.arguments.items() if k in NAME_FILTERS]
        return bool(re.search(r"\bmatch(?:es|ed|ing)?\b", low)) and any(v in low for v in values)

    def _establishes(self, lookup: EvidenceItem, atom: Atom, clause: str, subjects: Set[str]) -> bool:
        """Whether this lookup covers everything the statement speaks about: nothing was cut, and each filter it used
        is stated in the same clause - not negated, and not as one of several alternatives."""
        if lookup.complete is False or lookup.category == "rag":
            return False
        low = clause.lower().replace("_", " ")
        if atom.value in ("device", None) and ARCHIVED.search(low):
            return False
        narrowed = lookup.tool_name in TOOL_FILTER_WORDS or any(
            k not in NOT_NARROWING and k != "device_id" for k in lookup.arguments)
        if narrowed and WIDENING.search(low.replace(atom.text.lower().replace("_", " "), " ", 1)):
            return False
        words = TOOL_FILTER_WORDS.get(lookup.tool_name or "")
        if words and not words.search(low):
            return False
        for name, value in lookup.arguments.items():
            if name in NOT_NARROWING or value is None:
                continue
            text = str(value).lower().replace("_", " ")
            if name in ("device_id", "ticket_id", "part_id"):
                if text.replace(" ", "_") not in {k.replace(" ", "_") for k in subjects} and str(value).lower() not in subjects:
                    return False
            elif name in NAME_FILTERS and lookup.execution_status == NOT_FOUND:
                return False
            elif not re.search(rf"(?<![\w-]){re.escape(text)}(?![\w-])", low):
                return False
        return True

    def _is_denied(self, r: EvidenceItem, atom: Atom, clause: str, s: Sentence) -> Optional[bool]:
        """Whether a retrieved record is one of the things the sentence says there are none of. None: the sentence
        rules out something the record does not show."""
        fields = {leaf(p): v for p, v in r.fields.items() if "." not in p and "[" not in p}
        noun = singular_noun(atom.extra.get("noun", ""))
        if atom.extra.get("form") == "stock" or (atom.value == "inventory" and noun == "stock"):
            quantity = fields.get("quantity_on_hand")
            if not isinstance(quantity, (int, float)):
                return None
            if not _name_words(fields.get("part_name")) & _name_words(s.text):
                return None  # another part
            return quantity > 0
        low = clause.lower().replace("_", " ")
        kind = r.record_type
        if noun in DEVICE_TYPES:
            label = " ".join(str(fields.get(f) or "") for f in ("name", "category")).lower()
            if noun not in label:
                return None
        if noun in ("calibration", "inspection") and str(fields.get("record_type", noun)).lower() != noun:
            return False
        statuses = self._count_statuses_in(low, "device" if kind == "device" else "ticket" if kind == "ticket" else "")
        if statuses and str(fields.get("status") or "").lower() not in statuses:
            return False
        _, departments, unknown, _ = self._places(s)
        if departments and kind == "device" and str(fields.get("department_name") or "").lower() not in departments:
            return False
        if unknown or (departments and kind != "device"):
            return None
        qualifiers = [w for w in re.findall(r"[a-z]+", atom.extra.get("qualifier", "").lower().replace("_", " "))
                      if w not in STOPWORDS and w not in PLAIN_QUALIFIERS and w not in DEVICE_TYPES]
        values = {str(v).lower().replace("_", " ") for f, v in fields.items() if f in QUALIFIER_FIELDS and v is not None}
        status_words = {w for phrase, _ in (*DEVICE_STATUS_WORDS, *TICKET_STATUS_WORDS) for w in phrase.split()}
        for word in qualifiers:
            if statuses and word in status_words:
                continue
            word = {"risk": "", "priority": ""}.get(word, word)
            if not word:
                continue
            if word not in KNOWN_QUALIFIERS:
                return None
            if not any(word == v or (len(word) > 3 and v.startswith(word[:4])) for v in values):
                return False
        level = re.search(r"\b(low|medium|high|critical)(?:[- ](?:risk|priority))", low)
        if level and level.group(1) not in values:
            return False
        return True

    @staticmethod
    def _count_statuses_in(low: str, kind: str) -> Set[str]:
        table = DEVICE_STATUS_WORDS if kind == "device" else TICKET_STATUS_WORDS if kind == "ticket" else ()
        found: Set[str] = set()
        for phrase, values in table:
            if re.search(rf"(?<![\w-]){phrase}(?![\w-])", low):
                found |= set(values)
        return found


def _name_words(text: Any) -> Set[str]:
    """The longer words of a name, in the singular ("batteries" and "battery" are the same word)."""
    return {w[:-3] + "y" if w.endswith("ies") else w.rstrip("s") for w in re.findall(r"[a-z]{4,}", str(text or "").lower())}


def singular_noun(noun: str) -> str:
    word = noun.strip().lower().split(" ")[-1]
    return NOUN_SINGULAR.get(word, word[:-1] if word.endswith("s") and not word.endswith("ss") else word)
