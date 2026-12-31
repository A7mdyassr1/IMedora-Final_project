"""Pure validation rules shared by the schemas (on load) and gate eligibility (re-checked independently).

- Script checks for EN / AR / MIX text.
- The reviewer-approval rule (spec gate G2): AR and MIX need >= 2 native-Arabic reviewers with a biomedical
  role whose latest decision is "approve", who confirmed equivalence and naturalness, and who did not author the
  query. Any reviewer whose latest decision is "revise" or "reject" blocks approval. EN needs >= 1 non-author
  approver. Gold candidates (or the negative classification) need >= 1 named gold reviewer.
- Stage 8.4.1 reviewer independence, part of G2: within a topic one person holds at most one of the roles validator,
  approver, gold reviewer (any language, any decision outcome), and no coordinator holds any of them. Roles are
  derived here from the stored history, independently of the import-time checks.
- A heuristic patient-information screen. It is a safety net, not a substitute for the dataset owner's
  attestation (`contains_patient_information: false`) and reviewer checks.
"""
import hashlib
import re
from typing import TYPE_CHECKING, AbstractSet, Any, Dict, FrozenSet, Iterable, Iterator, List, Sequence, Set, Tuple

from ai.evaluation.xling.constants import MIN_EN_APPROVERS, MIN_NATIVE_ARABIC_APPROVERS

if TYPE_CHECKING:  # pragma: no cover
    from ai.evaluation.xling.schemas import ReviewRecord, Topic

ARABIC_LETTER_RE = re.compile(r"[ؠ-يٮ-ۓۺ-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-ﻼ]")
LATIN_LETTER_RE = re.compile(r"[A-Za-z]")


def has_arabic(text: str) -> bool:
    return bool(ARABIC_LETTER_RE.search(text))


def has_latin(text: str) -> bool:
    return bool(LATIN_LETTER_RE.search(text))


# ---------------------------------------------------------------------------------------------------------------
# Reviewer approval
# ---------------------------------------------------------------------------------------------------------------
def latest_by_reviewer(records: Sequence["ReviewRecord"]) -> Dict[str, "ReviewRecord"]:
    latest: Dict[str, "ReviewRecord"] = {}
    for record in sorted(records, key=lambda r: r.at):
        latest[record.reviewer_id] = record
    return latest


def _qualified_arabic_approver(record: "ReviewRecord", author_id: str) -> bool:
    return (record.decision.value == "approve" and record.native_arabic and bool(record.biomedical_role.strip())
            and record.reviewer_id != author_id and record.equivalent_to_en is True and record.natural is True)


_TRIVIAL_RE = re.compile(r"^\W*(ok(ay)?|approved?|validated?|lgtm|fine|good|yes|done|correct|looks? (good|fine|ok))\W*$",
                         re.I)
MIN_RATIONALE_WORDS = 6


def trivial_rationale(text: str) -> bool:
    """True for an empty, formulaic or too-short rationale (a rubber stamp, not a review)."""
    words = re.findall(r"\w+", text or "")
    return bool(_TRIVIAL_RE.match(text or "")) or len(set(w.lower() for w in words)) < MIN_RATIONALE_WORDS


def _text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _binding_records(query, records):
    """For an AI-assisted query, which reviews bind the current (validated) text.

    Stage 8.3 correction: a review of a DIFFERENT text is stale - it is ignored (never counted, never blocking) and
    reported by `stale_reviews`. A revise / reject of the SAME text still binds (it blocks until that reviewer
    resolves it, even if it predates the validation). An approval counts only if it binds the same text AND was
    made after the validation.
    """
    if query.origin.value != "ai_assisted_human_validated":
        return list(records), []
    digest, since = _text_sha256(query.text), query.validation.at
    keep, stale = [], []
    for r in records:
        same_text = r.reviewed_text_sha256 == digest
        timely = r.at.tzinfo is not None and r.at >= since
        bound = same_text and (timely or r.decision.value != "approve")
        (keep if bound else stale).append(r)
    return keep, sorted({r.reviewer_id for r in stale})


def stale_reviews(topic: "Topic") -> Dict[str, List[str]]:
    """Per variant: reviewers whose records do not bind the current validated text (ignored, shown for traceability)."""
    out = {}
    for variant in ("EN", "AR", "MIX"):
        _, stale = _binding_records(getattr(topic.queries, variant), getattr(topic.review, variant))
        if stale:
            out[variant] = stale
    return out


# ---------------------------------------------------------------------------------------------------------------
# Stage 8.4.1: topic-level reviewer independence, derived from the stored (immutable) history
# ---------------------------------------------------------------------------------------------------------------
REVIEWER_ROLES = ("validator", "approver", "gold reviewer")
_HUMAN_ORIGINS = ("human_authored", "human_authored_native")


def status_actors(topic: "Topic") -> Set[str]:
    """Coordinator identities known from one topic: whoever changed its status after the creation entry."""
    return {s.by for s in topic.review.status_history[1:]}


def dataset_coordinators(topics: Iterable["Topic"]) -> FrozenSet[str]:
    return frozenset(alias for t in topics for alias in status_actors(t))


def topic_roles(topic: "Topic") -> Tuple[Dict[str, Set[str]], List[str]]:
    """alias -> reviewer roles held in this topic, and every way the stored history is inconsistent with how the
    workflow writes it (a sign of editing outside the workflow). Roles come from the assignment, not the outcome:
    an approver who decided `revise` or `reject` is still an approver; a validator who rejected is a validator."""
    roles: Dict[str, Set[str]] = {}
    problems: List[str] = []
    for variant in ("EN", "AR", "MIX"):
        query = getattr(topic.queries, variant)
        validation = query.validation
        if validation is not None:
            roles.setdefault(validation.validator_id, set()).add("validator")
        workflow = query.origin.value not in _HUMAN_ORIGINS
        for r in getattr(topic.review, variant):
            where = f"{variant}: review by {r.reviewer_id} at {r.at.isoformat()}"
            role = r.role.value if r.role is not None else (None if workflow else "approver")
            if role is None:
                problems.append(f"{where} records no role (unverifiable history)")
                continue
            if role == "validator":
                if not workflow or r.decision.value != "reject" or (validation is not None and r.at > validation.at):
                    problems.append(f"{where} is not a validator's rejection of the draft (inconsistent history)")
            elif query.origin.value == "ai_draft" or (validation is not None and r.at < validation.at):
                problems.append(f"{where} is an approval of a text that was not yet validated (inconsistent history)")
            roles.setdefault(r.reviewer_id, set()).add(role)
    named = set(topic.review.gold_reviewer_ids)
    deciders = {a.reviewer_id for a in topic.gold_page_approvals}
    if topic.negative.adjudication is not None:
        deciders.add(topic.negative.adjudication.adjudicator_id)
    if deciders - named:
        problems.append(f"gold decisions by {', '.join(sorted(deciders - named))} are not recorded as gold reviewers "
                        "(inconsistent history)")
    for alias in named | deciders:
        roles.setdefault(alias, set()).add("gold reviewer")
    return roles, problems


INCONSISTENT_HISTORY = "unverifiable or inconsistent review history"


def _independence_findings(topic: "Topic", coordinators: AbstractSet[str]) -> List[Tuple[str, str]]:
    """(category, detailed message) for every independence violation; the category never names a reviewer."""
    roles, problems = topic_roles(topic)
    findings = [(INCONSISTENT_HISTORY, p) for p in problems]
    coordinators = set(coordinators) | status_actors(topic)
    for alias in sorted(roles):
        held = " + ".join(r for r in REVIEWER_ROLES if r in roles[alias])
        if len(roles[alias]) > 1:
            findings.append((held, f"independence: {alias} holds more than one reviewer role in this topic ({held})"))
        if alias in coordinators:
            findings.append(("coordinator + reviewer",
                             f"independence: {alias} is a coordinator and also acts as {held} in this topic"))
    return findings


def role_conflicts(topic: "Topic", coordinators: AbstractSet[str] = frozenset()) -> List[str]:
    """Every independence violation in the topic (empty = none). `coordinators` adds coordinator identities known
    beyond this topic (e.g. dataset_coordinators of the whole dataset)."""
    return [message for _, message in _independence_findings(topic, coordinators)]


def role_conflict_categories(topic: "Topic", coordinators: AbstractSet[str] = frozenset()) -> List[str]:
    """The same violations as role_conflicts, as anonymous categories (e.g. "validator + approver") - for messages
    that must not reveal reviewer identities. Empty exactly when role_conflicts is empty."""
    return sorted({category for category, _ in _independence_findings(topic, coordinators)})


def approval_problems(topic: "Topic", coordinators: AbstractSet[str] = frozenset()) -> List[str]:
    """Every reason the topic does not meet the approval rule (G2). Empty list = rule satisfied."""
    problems: List[str] = []
    review = topic.review
    for variant in ("EN", "AR", "MIX"):
        if getattr(topic.queries, variant).origin.value == "ai_draft":
            who = "a native-Arabic human author" if variant != "EN" else "a human author"
            problems.append(f"{variant}: query is an AI draft; {who} must write or adopt it before approval")
    for variant in ("AR", "MIX"):
        query = getattr(topic.queries, variant)
        records, _stale = _binding_records(query, getattr(review, variant))
        latest = latest_by_reviewer(records)
        blocking = sorted(r for r, rec in latest.items() if rec.decision.value != "approve")
        if blocking:
            problems.append(f"{variant}: outstanding revise/reject from {', '.join(blocking)}")
        approvers = [r for r, rec in latest.items() if _qualified_arabic_approver(rec, query.author_id)]
        if len(approvers) < MIN_NATIVE_ARABIC_APPROVERS:
            problems.append(f"{variant}: {len(approvers)} qualified native-Arabic biomedical approver(s); "
                            f"{MIN_NATIVE_ARABIC_APPROVERS} required (author excluded)")
    en_records, _en_stale = _binding_records(topic.queries.EN, review.EN)
    en_latest = latest_by_reviewer(en_records)
    en_blocking = sorted(r for r, rec in en_latest.items() if rec.decision.value != "approve")
    if en_blocking:
        problems.append(f"EN: outstanding revise/reject from {', '.join(en_blocking)}")
    en_approvers = [r for r, rec in en_latest.items()
                    if rec.decision.value == "approve" and r != topic.queries.EN.author_id]
    if len(en_approvers) < MIN_EN_APPROVERS:
        problems.append(f"EN: {len(en_approvers)} approver(s); {MIN_EN_APPROVERS} required (author excluded)")
    if not review.gold_reviewer_ids:
        problems.append("gold candidates / negative classification have no named gold reviewer")
    if not review.status_history or review.status_history[-1].status != topic.status:
        problems.append("status history does not end in the current status")
    problems.extend(role_conflicts(topic, coordinators))
    return problems


# ---------------------------------------------------------------------------------------------------------------
# Patient-information screen (heuristic)
# ---------------------------------------------------------------------------------------------------------------
# Policy (approved for Stage 2):
#   BLOCKING - strong evidence of patient data: the dataset is refused (blocked pending review).
#   WARNING  - weak signals such as digit runs or e-mail addresses (catalogue/part numbers, vendor contacts are
#              legitimate in device manuals). Reported to the reviewer, never an automatic rejection on their own.
BLOCKING = "blocking"
WARNING = "warning"

_PHI_PATTERNS: Tuple[Tuple[str, str, "re.Pattern[str]"], ...] = (
    (BLOCKING, "date of birth", re.compile(r"\b(?:date\s+of\s+birth|d\.?o\.?b\.?)\b", re.I)),
    (BLOCKING, "medical record number", re.compile(r"\b(?:MRN|medical\s+record\s+(?:number|no\.?))\b", re.I)),
    (BLOCKING, "patient identifier", re.compile(r"\bpatient(?:'s)?\s+(?:name|id|identifier|number|no\.|no|#)(?![A-Za-z])", re.I)),
    (BLOCKING, "national/social ID", re.compile(r"\b(?:national\s+id|SSN|social\s+security|passport\s+(?:number|no\.?))\b", re.I)),
    (BLOCKING, "Arabic patient identifier",
     re.compile(r"اسم\s+المريض|رقم\s+المريض|هوية\s+المريض|تاريخ\s+الميلاد|رقم\s+الملف\s+الطبي|رقم\s+الهوية|رقم\s+جواز")),
    (WARNING, "long digit sequence (possible record/ID/phone number)",
     re.compile(r"(?:[0-9٠-٩۰-۹][\s-]?){9,}")),
    (WARNING, "email address", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
)
# Keys whose values are machine identifiers or hashes, not free text.
_SKIP_KEYS = {"schema_version", "sha256", "corpus_sha256"}


def _skip(key: str) -> bool:
    return (key in _SKIP_KEYS or key == "at" or key.endswith("_at")
            or key.endswith("_id") or key.endswith("_ids"))


def iter_free_text(value: Any, path: str = "") -> Iterator[Tuple[str, str]]:
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            if not _skip(str(key)):
                yield from iter_free_text(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            yield from iter_free_text(item, f"{path}[{index}]")


def patient_information_findings(texts: Iterable[Tuple[str, str]], severity: str) -> List[str]:
    """Findings of one severity (BLOCKING or WARNING)."""
    if severity not in (BLOCKING, WARNING):
        raise ValueError(f"unknown severity {severity!r}")
    findings = []
    for path, text in texts:
        for level, label, pattern in _PHI_PATTERNS:
            if level == severity and pattern.search(text):
                findings.append(f"{path}: possible {label}")
    return findings


# ---------------------------------------------------------------------------------------------------------------
# Advisories (never block): preferences recorded by policy
# ---------------------------------------------------------------------------------------------------------------
_ENGINEERING_ROLE_RE = re.compile(r"biomedical|clinical\s+engineer", re.I)


def approval_advisories(topic: "Topic") -> List[str]:
    """Non-blocking notes. EN approvers with a Biomedical or Clinical Engineering background are preferred."""
    notes = []
    approvers = [r for r, rec in latest_by_reviewer(topic.review.EN).items()
                 if rec.decision.value == "approve" and r != topic.queries.EN.author_id]
    if approvers and not any(_ENGINEERING_ROLE_RE.search(latest_by_reviewer(topic.review.EN)[r].biomedical_role)
                             for r in approvers):
        notes.append("EN: no approver records a Biomedical or Clinical Engineering background (preferred)")
    return notes
