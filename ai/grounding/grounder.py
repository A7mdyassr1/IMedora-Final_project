"""
Grounding stage (Phase AI-10): the pipeline that runs after the model has written a reply.

    evidence collection + normalisation   ai/grounding/evidence.py      (tool results already authorized by AI-9)
    claim extraction                      ai/grounding/extraction.py    (sentences -> checkable atoms)
    claim-to-evidence mapping,
    verification, conflict detection      ai/grounding/verification.py
    grounded answer                       here: the reply is never rewritten; every problem found is appended as a
                                          short "Fact check" note, so a wrong value is never silently replaced
    serialization                         unchanged ChatResponse (the GroundingResult stays internal)

Grounding only READS the evidence of the current request. It never calls a tool, never widens scope and never
uses the language model, so it cannot bypass AI-9 authorization and cannot be steered by text in the evidence.
"""
import logging
import re
from typing import Any, Callable, Iterable, List, Optional, Sequence, Tuple

from ai.grounding.evidence import EvidenceCollector, ExecutedCall, conflicts_from_issues
from ai.grounding.extraction import as_digits, extract_all, split_sentences
from ai.grounding.models import AtomKind, ClaimCheck, ClaimStatus, EvidenceKind, GroundingResult
from ai.grounding.verification import Verifier, _safe

logger = logging.getLogger("imedora.ai.grounding")

NOTE_TITLE = "Fact check (added automatically):"
NOTE_FOOTER = "Please rely on the IMedora records shown and confirm these points before acting on them."
CHECK_FAILED_NOTE = ("Fact check (added automatically): the automatic check of this reply could not be completed. "
                     "Please confirm important values in IMedora before relying on them.")
GENERAL_LABEL_NOTE = ("Note: the device-type guidance in this reply is general knowledge - not this hospital's records "
                      "and not a manufacturer procedure.")
MAX_NOTE_LINES = 8
GENERAL_LABEL_PATTERN = re.compile(r"\bgeneral(?:ly)?\b|\bgeneric\b|\bnot (?:specific to )?(?:this|your) hospital", re.I)

# AI-10.1 - Arabic safety gate. The checks understand English only; a partial verdict on an Arabic reply could call a
# misread value "verified". Any Arabic-script character (letters, Arabic-Indic digits ٠-٩ / ۰-۹, ٪ ٫ ٬) means the
# reply gets NO automatic verdict - mixed Arabic/English replies included, as a whole - and a fixed bilingual note.
ARABIC_SCRIPT = re.compile("[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
LATIN_WORD = re.compile(r"[A-Za-z]{2,}")
ID_TOKEN = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
                      r"|(?<![A-Za-z0-9_-])[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+(?![A-Za-z0-9_-])", re.I)
ARABIC_NOTE = ("تنبيه: لم يتم التحقق تلقائياً من هذا الرد مقابل سجلات IMedora. يُرجى التأكد من القيم المهمة قبل "
               "الاعتماد عليها.\n"
               "Note: this reply was not checked automatically against IMedora records (automatic checks currently "
               "support English only). Please confirm important values before relying on them.")


def detect_language(message: str) -> str:
    """"en" (no Arabic script), "ar" (Arabic, possibly with ids/codes such as DEV-010) or "mixed"."""
    if not ARABIC_SCRIPT.search(message or ""):
        return "en"
    without_ids = ID_TOKEN.sub(" ", message)
    return "mixed" if LATIN_WORD.search(without_ids) else "ar"


class Grounder:
    def __init__(self, category_of: Callable[[str], Optional[str]]):
        self.collector = EvidenceCollector(category_of)

    def ground(self, message: str, executed: Sequence[ExecutedCall], question: str = "",
               history: Iterable[Tuple[str, str]] = (), issues: Sequence[Any] = (),
               focus_ids: Iterable[str] = ()) -> GroundingResult:
        """Check one reply against the evidence of its request. Never raises: a failure gives completed=False
        and a note telling the user the check could not run (fail visible, not silent)."""
        try:
            evidence = self.collector.collect(executed, question, history)
            language = detect_language(message)
            if language != "en":  # Arabic gate: before any sentence is split or checked
                return GroundingResult(
                    checked=False, language=language, evidence_counts=evidence.counts(), warnings=evidence.warnings,
                    retrieved_documents=retrieved_documents(evidence),
                    notes=[ARABIC_NOTE] if self._arabic_note_needed(message, evidence) else [])
            verifier = Verifier(evidence, focus_ids, conflicts_from_issues(issues, evidence.items))
            claims = [c for c in (verifier.verify(s) for s in extract_all(message)) if c is not None]
            result = GroundingResult(claims=claims, conflicts=verifier.conflicts, evidence_counts=evidence.counts(),
                                     warnings=evidence.warnings, retrieved_documents=retrieved_documents(evidence))
            lookups = [l for l in verifier.record_lookups if not l.cross_check]
            result.record_lookups = len(lookups)
            result.empty_record_lookups = sum(l.execution_status == "DATA_NOT_FOUND" for l in lookups)
            whole_reply_checks(result, message)  # D7: across sentences
            result.document_answer_unchecked = document_answer_unchecked(result, message)
            result.notes = self._notes(result, message, evidence)
            return result
        except Exception as exc:  # noqa: BLE001 - the answer must still be returned, with a visible warning
            logger.exception("grounding failed")
            return GroundingResult(completed=False, warnings=[f"grounding failed ({type(exc).__name__})"],
                                   notes=[CHECK_FAILED_NOTE])

    @staticmethod
    def _arabic_note_needed(message: str, evidence: Any) -> bool:
        """Decision 1: the note is added when the request looked up records or documents, or the reply states digits
        (any script) or ids. A plain greeting gets no note."""
        looked_up = any(e.kind in (EvidenceKind.LOOKUP, EvidenceKind.RECORD, EvidenceKind.DOCUMENT)
                        for e in evidence.items)
        return looked_up or bool(re.search(r"\d", message)) or bool(ID_TOKEN.search(message))

    @staticmethod
    def _notes(result: GroundingResult, message: str, evidence: Any) -> List[str]:
        lines: List[str] = []
        for check in result.flagged:
            line = _line(check)
            if line and line not in lines:
                lines.append(line)
        notes: List[str] = []
        if lines:
            shown = lines[:MAX_NOTE_LINES]
            if len(lines) > MAX_NOTE_LINES:
                shown.append(f"- ...and {len(lines) - MAX_NOTE_LINES} more.")
            notes.append("\n".join([NOTE_TITLE, *shown, NOTE_FOOTER]))
        knowledge_used = any(e.kind == EvidenceKind.GENERAL_KNOWLEDGE for e in evidence.items)
        if knowledge_used and not GENERAL_LABEL_PATTERN.search(message):
            notes.append(GENERAL_LABEL_NOTE)
        return notes


# "The retrieved passages do not cover this.": says only that there is no answer, so there is nothing to compare
NOT_COVERED = re.compile(
    r"[^,;:]*\b(?:passages?|excerpts?|documents?|manuals?|guides?|results?)\b[^,;:]*\b(?:do|does|did)(?: not|n['’]t) "
    r"(?:cover|contain|specify|mention|include|provide|state|give|answer|address|list)\b"
    r"(?:(?!\b(?:so|but|and|because|therefore|however|which|any|never)\b)[^,;:])*", re.I)


def document_answer_unchecked(result: GroundingResult, message: str) -> bool:
    """Documents were retrieved and no record was looked up, but the reply holds nothing that was compared with a passage: a
    source that exists says nothing about whether the statement next to it is true."""
    if not result.retrieved_documents or result.record_lookups:
        return False
    if any(c.atom != AtomKind.CITATION for c in result.checks()):
        return False
    return not all(NOT_COVERED.fullmatch(s.strip()) for s in split_sentences(message))


def _line(check: ClaimCheck) -> Optional[str]:
    said = _safe(check.text, 60)
    why = check.explanation or ""
    if check.reason == "REPLY_SELF_CONTRADICTION":
        return f"- The reply contradicts itself: {why}."
    if check.status == ClaimStatus.CONTRADICTED:
        return f"- “{said}” does not match the evidence: {why}." if said else f"- {why}."
    if check.status == ClaimStatus.MISATTRIBUTED:
        return f"- “{said}” is attributed to the wrong source: {why}."
    if check.status == ClaimStatus.AMBIGUOUS:
        return f"- “{said}” is ambiguous: {why}."
    if check.status == ClaimStatus.UNVERIFIABLE:
        return f"- “{said}” could not be verified: {why}."
    if check.status == ClaimStatus.CONFLICTING:
        return f"- The sources disagree, so “{said}” cannot be confirmed: {why}."
    if check.status == ClaimStatus.FABRICATED_SOURCE:
        return f"- Source not retrieved: {why}."
    if check.status == ClaimStatus.USER_PROVIDED:
        return f"- “{said}” comes from the conversation, not from IMedora records; it has not been verified."
    if check.status == ClaimStatus.UNSUPPORTED:
        return f"- “{said}” could not be verified: {why}."
    return None


def whole_reply_checks(result: GroundingResult, message: str) -> None:
    """D7 (AI-10.1) - checks that need the whole reply, not one sentence:
    1. a conflict is "reported" when the reply states every conflicting value anywhere (not only in one sentence);
    2. the reply contradicts itself: the same record and the same field given different values in different
       sentences - unless that is a conflict between sources being reported, or a list of separate maintenance visits."""
    for check in result.checks(ClaimStatus.CONFLICTING):
        if check.reason in ("EVIDENCE_CONFLICT", "DOCUMENT_CONFLICT") and check.conflict_values:
            if all(_stated(message, value) for value in check.conflict_values):
                check.reason, check.flagged = "CONFLICT_REPORTED", False

    seen: dict = {}
    one_visit = any(ONE_VISIT.search(line) for line in message.splitlines() if line.rstrip().endswith(":"))
    for claim in result.claims:
        for check in list(claim.checks):
            if not (check.subject and check.field_kind):
                continue
            key = (check.subject, check.field_kind)
            value = tuple(sorted(check.value)) if isinstance(check.value, list) else str(check.value).lower()
            earlier = seen.setdefault(key, (value, check, claim.text))
            if earlier[0] == value or ClaimStatus.CONFLICTING in (check.status, earlier[1].status):
                continue
            if not one_visit and _separate_visits(earlier[1], earlier[2], check, claim.text):
                continue
            first = earlier[1]
            claim.checks.append(ClaimCheck(
                atom=check.atom, text=check.text, value=check.value, status=ClaimStatus.CONTRADICTED,
                reason="REPLY_SELF_CONTRADICTION", flagged=True, subject=check.subject, field_kind=check.field_kind,
                explanation=(f"the reply gives two different values for the {check.field_kind} of "
                             f"{_safe(check.subject, 40)}: “{_safe(first.text, 40)}” and “{_safe(check.text, 40)}”")))
            claim.status = ClaimStatus.CONTRADICTED


# Words that name ONE visit: two dates for "the last maintenance" are a contradiction, whatever the records hold.
ONE_VISIT = re.compile(r"\b(?:last|latest|most recent|newest|previous|next|first|earliest|only|final)\b", re.I)


def _separate_visits(a: ClaimCheck, a_text: str, b: ClaimCheck, b_text: str) -> bool:
    """Two dates that are two entries of a maintenance history, not two values of one fact: each was found, as the date of
    that kind, only in maintenance records that do not have the other date. A device has many visits."""
    def visits(check: ClaimCheck) -> set:
        ids = {r.record_id if r.record_type == "maintenance_record" else None for r in check.refs}
        found = check.atom == AtomKind.DATE and check.status == ClaimStatus.SUPPORTED and None not in ids
        return ids if found else set()

    first, second = visits(a), visits(b)
    return bool(first and second) and first.isdisjoint(second) \
        and not (ONE_VISIT.search(a_text) or ONE_VISIT.search(b_text))


def _stated(message: str, value: str) -> bool:
    """Whether the reply states a value: a number as a number, a date by its day, a code word with or without '_'."""
    text, value = as_digits(message.lower()), as_digits(str(value).strip().lower())
    number = re.match(r"-?\d+(?:\.\d+)?", value)
    if re.match(r"\d{4}-\d{2}-\d{2}", value):
        return value[:10] in text
    if number and number.group(0) == value.split()[0]:
        return re.search(rf"(?<![\d.]){re.escape(number.group(0))}(?![\d])", text) is not None
    return value.replace("_", " ") in text.replace("_", " ")


def retrieved_documents(evidence: Any) -> List[Any]:
    from ai.grounding.evidence import ref_for
    return [ref_for(e) for e in evidence.items if e.kind == EvidenceKind.DOCUMENT]


def render_note(result: Optional[GroundingResult]) -> Optional[str]:
    if result is None or not result.notes:
        return None
    return "\n\n".join(result.notes)
