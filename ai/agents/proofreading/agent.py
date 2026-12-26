"""
Arabic Proofreading Agent (ARCH-1): a specialised role inside the existing multi-agent system.

    request text  -> which sections to check (e.g. "A3", "A1-A4", "A2, A7"; none named = A1-A10). The text is
                     used for that selection only: it never reaches the language model.
    document      -> the fixed, read-only reviewer instructions (ai/agents/proofreading/source.py)
    1. automated checks (checks.py) - deterministic, no model, always run
    2. model review, one call per selected section, only when the configured model may receive the text:
         unscripted mock      -> skipped (an empty answer would look like "no issues")
         remote provider      -> skipped unless PROOFREADING_ALLOW_REMOTE_LLM=true (ARCH-1c, the data-handling
                                 decision, is still open), local OpenAI-compatible servers are allowed
       bounded: at most 10 calls, a time budget for the whole run, no further calls after a failed one
    3. every model proposal is validated in code before it becomes a finding (see _validate)
    4. a ProofreadingReport: proposals for the human proofreader. Nothing is approved, nothing is written.

The agent has no tools (permitted_tools is empty), so it can read no hospital or tenant data, and no file
other than the instructions document.
"""
import logging
import os
import re
import time
import traceback
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from pydantic import BaseModel, Field

from ai.agents.prompts import load_prompt
from ai.agents.proofreading.checks import ARABIC_INDIC, BIDI_CONTROLS, CODE_SPAN, NUMBER, normalise_arabic, run_checks
from ai.agents.proofreading.source import InstructionsDocument, SectionPair, SourceError, load_instructions
from ai.agents.untrusted import fence, new_boundary
from ai.models.agent import AgentResult, ExecutionStatus
from ai.models.chat import ChatMessage
from ai.models.proofreading import (
    MAX_EXPLANATION_CHARS, MAX_WORDING_CHARS, Confidence, FindingCategory, FindingOrigin, ModelReviewStatus,
    ProofreadingFinding, ProofreadingReport, SectionReview,
)
from ai.security.errors import AuthErrorCode
from ai.security.permissions import INSTRUCTIONS_PROOFREAD
from ai.services.llm.base import LLMService
from ai.services.llm.errors import LLMError, LLMOutputError
from ai.services.llm.locality import llm_locality

logger = logging.getLogger("imedora.ai.agents.proofreading")

AGENT_NAME = "arabic_proofreader"
MAX_REQUEST_CHARS = 500
MAX_PROPOSALS_PER_SECTION = 8
DEFAULT_TIME_BUDGET_SECONDS = 50.0  # checked before each call: 50 + one 60 s LLM call stays under the 120 s agent timeout

# Boundaries are Latin letters, digits and "_" only (not \b): an Arabic word written against the reference
# ("راجعA3") still ends it. Arabic-Indic digits are read as digits (parse_selection translates them first).
_NOT_LATIN_WORD_BEFORE, _NOT_LATIN_WORD_AFTER = r"(?<![A-Za-z0-9_])", r"(?![A-Za-z0-9_])"
_SECTION_REF = re.compile(_NOT_LATIN_WORD_BEFORE + r"A(10|[1-9])(?:\s*[-–]\s*A?(10|[1-9]))?" + _NOT_LATIN_WORD_AFTER)
_UNKNOWN_SECTION = re.compile(_NOT_LATIN_WORD_BEFORE + r"A(0|1[1-9]|[2-9][0-9]|[0-9]{3,})" + _NOT_LATIN_WORD_AFTER)


# ---- the model's answer: lenient strings, every value is validated in code ----
class _Proposal(BaseModel):
    category: str = ""
    current_wording: str = ""
    suggested_wording: str = ""
    explanation: str = ""
    confidence: str = ""


class _Proposals(BaseModel):
    findings: List[_Proposal] = Field(default_factory=list)


def parse_selection(request: str) -> Tuple[int, ...]:
    """Section numbers named in the request (deduplicated, in order); all ten when none is named."""
    if not isinstance(request, str):
        raise ValueError("The request must be text.")
    if len(request) > MAX_REQUEST_CHARS:
        raise ValueError(f"The request is too long (max {MAX_REQUEST_CHARS} characters).")
    request = request.translate(ARABIC_INDIC)  # "A٣" is A3, "A١١" is refused like A11
    if _UNKNOWN_SECTION.search(request):
        raise ValueError("Only sections A1 to A10 exist.")
    chosen: List[int] = []
    for match in _SECTION_REF.finditer(request):
        first, last = int(match.group(1)), int(match.group(2) or match.group(1))
        if last < first:
            raise ValueError("A section range must go from the lower to the higher number, e.g. A2-A5.")
        chosen.extend(n for n in range(first, last + 1) if n not in chosen)
    return tuple(chosen) if chosen else tuple(range(1, 11))


def _collapse(text: str) -> str:
    return " ".join(normalise_arabic(text).split())


def _prompt(pair: SectionPair, boundary: str) -> str:
    return (
        f"Section {pair.section_id} of the reviewer instructions. Compare the Arabic section with the English "
        f"section {pair.number} and list your proposed corrections to the Arabic text.\n\n"
        + fence(f"ENGLISH SECTION {pair.number}", pair.english.text, boundary) + "\n\n"
        + fence(f"ARABIC SECTION {pair.section_id}", pair.arabic.text, boundary)
    )


def _validate(pair: SectionPair, proposal: _Proposal) -> Tuple[Optional[dict], Optional[str]]:
    """Accepted fields, or the reason the proposal is refused. The model's text is never trusted as such."""
    try:
        category = FindingCategory(proposal.category.strip().lower())
    except ValueError:
        return None, "category_not_allowed"
    try:
        confidence = Confidence(proposal.confidence.strip().lower())
    except ValueError:
        return None, "invalid_confidence"
    current, suggested = proposal.current_wording.strip(), proposal.suggested_wording.strip()
    explanation = " ".join(proposal.explanation.split())
    if not current or not suggested or not explanation:
        return None, "incomplete"
    if len(current) > MAX_WORDING_CHARS or len(suggested) > MAX_WORDING_CHARS or len(explanation) > MAX_EXPLANATION_CHARS:
        return None, "too_long"
    if _collapse(current) not in _collapse(pair.arabic.text):
        return None, "quote_not_in_section"          # a quote the section does not contain is not a finding
    if _collapse(current) == _collapse(suggested):
        return None, "no_change"
    if any(ch in BIDI_CONTROLS for ch in suggested + explanation):  # both are shown to the human proofreader
        return None, "invisible_characters"
    if any(token not in suggested for token in CODE_SPAN.findall(current)):
        return None, "drops_technical_token"         # technical tokens stay verbatim
    known = set(NUMBER.findall(pair.english.text)) | set(NUMBER.findall(pair.arabic.text))
    if any(n not in known for n in NUMBER.findall(suggested)):
        return None, "introduces_new_number"          # would change a requirement
    line = None
    position = pair.arabic.text.find(current)
    if position >= 0:
        line = pair.arabic.line_of(position)
    return {"category": category, "confidence": confidence, "current": current, "suggested": suggested,
            "explanation": explanation, "line": line}, None


class ArabicProofreadingAgent:
    def __init__(self, llm: LLMService, *, session=None,
                 document_loader: Callable[[], InstructionsDocument] = load_instructions,
                 allow_remote_llm: bool = False, time_budget_seconds: float = DEFAULT_TIME_BUDGET_SECONDS,
                 clock: Callable[[], float] = time.monotonic):
        self._llm, self._session, self._load = llm, session, document_loader
        self._allow_remote, self._budget, self._clock = allow_remote_llm, time_budget_seconds, clock

    def run(self, question: str, device_id: Optional[str] = None, history: Sequence[ChatMessage] = ()) -> AgentResult:
        """Never raises: failures are an AgentResult with a status and error code."""
        try:
            denied = self._denied()
            if denied is not None:
                return denied
            try:
                if device_id is not None:
                    raise ValueError("The proofreading assistant does not take a device.")
                sections = parse_selection(question)
            except ValueError as exc:
                # Only the request is the caller's input: its messages are written for the user. A ValueError from
                # the review itself (e.g. a pydantic ValidationError, which repeats document text) is internal.
                return AgentResult(agent_name=AGENT_NAME, success=False, status=ExecutionStatus.INVALID_INPUT,
                                   error=str(exc))
            document = self._load()
            report = self._review(document, sections)
        except SourceError as exc:
            logger.warning("proofreading source unusable: %s", exc)  # fixed texts only (source.py)
            return AgentResult(agent_name=AGENT_NAME, success=False, status=ExecutionStatus.TOOL_ERROR,
                               error_code=AuthErrorCode.AGENT_EXECUTION_FAILED.value,
                               error="The reviewer instructions could not be read.")
        except Exception as exc:  # noqa: BLE001 - one failing agent must not take the caller down
            # Metadata only: the exception text can repeat document text or model output (pydantic input_value).
            frame = traceback.extract_tb(exc.__traceback__)[-1:]
            where = f"{os.path.basename(frame[0].filename)}:{frame[0].lineno}" if frame else "-"
            logger.error("proofreading agent failed unexpectedly error=%s at=%s", type(exc).__name__, where)
            return AgentResult(agent_name=AGENT_NAME, success=False, status=ExecutionStatus.TOOL_ERROR,
                               error_code=AuthErrorCode.AGENT_EXECUTION_FAILED.value,
                               error=f"Internal error in the proofreading agent ({type(exc).__name__}).")
        return AgentResult(agent_name=AGENT_NAME, success=True, status=ExecutionStatus.SUCCESS,
                           output=self._summary(report), response=report)

    # ---- steps ----
    def _denied(self) -> Optional[AgentResult]:
        """Defence in depth: the orchestrator already authorized the agent; check the same context again."""
        if self._session is None:
            return None
        engine = self._session.registry.engine
        checked = engine.check_context(self._session.trusted)
        if not checked.allowed or not engine.agent_usable(self._session.trusted, {INSTRUCTIONS_PROOFREAD}):
            code = checked.code.value if not checked.allowed else AuthErrorCode.PERMISSION_DENIED.value
            return AgentResult(agent_name=AGENT_NAME, success=False, status=ExecutionStatus.DENIED, error_code=code)
        return None

    def _model_gate(self) -> Optional[ModelReviewStatus]:
        locality = llm_locality(self._llm)
        if locality == "mock" and not getattr(self._llm, "scripted", False):
            return "skipped_mock_provider"
        if locality == "remote" and not self._allow_remote:
            return "skipped_remote_provider"
        return None

    def _review(self, document: InstructionsDocument, sections: Tuple[int, ...]) -> ProofreadingReport:
        pairs = [document.pair(n) for n in sections]
        findings: List[ProofreadingFinding] = run_checks(pairs)
        discarded: Dict[str, int] = {}
        reviews: List[SectionReview] = []
        gate = self._model_gate()
        started = self._clock()
        failed = False
        system = f"{load_prompt('proofreading', 'system')}\n\n{load_prompt('shared', 'glossary')}" if gate is None else ""
        for pair in pairs:
            status: Optional[ModelReviewStatus] = gate
            received, accepted = 0, []
            if status is None and failed:
                status = "skipped_after_failure"
            elif status is None and self._clock() - started >= self._budget:
                status = "skipped_time_budget"
            if status is None:
                try:
                    answer = self._llm.generate_structured(_prompt(pair, new_boundary()), _Proposals, system=system)
                    status = "completed"
                    received = len(answer.findings)
                    for index, proposal in enumerate(answer.findings):
                        if index >= MAX_PROPOSALS_PER_SECTION:
                            discarded["over_limit"] = discarded.get("over_limit", 0) + 1
                            continue
                        fields, reason = _validate(pair, proposal)
                        if reason:
                            discarded[reason] = discarded.get(reason, 0) + 1
                        else:
                            accepted.append(fields)
                except LLMOutputError:
                    status = "malformed"
                except LLMError as exc:
                    status, failed = "failed", True
                    logger.warning("proofreading model call failed section=%s cause=%s error=%s", pair.section_id,
                                   exc.cause, type(exc).__name__)
            for i, fields in enumerate(accepted, start=1):
                line = fields["line"] or pair.arabic.line
                findings.append(ProofreadingFinding(
                    issue_id=f"MDL-{pair.section_id}-{i:02d}", section=pair.section_id,
                    location=f"{pair.section_id} (line {line})", line=line, category=fields["category"],
                    origin=FindingOrigin.MODEL_PROPOSAL, current_wording=fields["current"],
                    suggested_wording=fields["suggested"], explanation=fields["explanation"],
                    confidence=fields["confidence"]))
            assert status is not None  # every branch above sets it
            reviews.append(SectionReview(section=pair.section_id, english_line=pair.english.line,
                                         arabic_line=pair.arabic.line, model_review=status,
                                         proposals_received=received, proposals_accepted=len(accepted),
                                         proposals_discarded=received - len(accepted)))
        order = {f"A{n}": i for i, n in enumerate(sections)}
        findings.sort(key=lambda f: (order[f.section], f.origin != FindingOrigin.AUTOMATED_CHECK, f.issue_id))
        logger.info("proofreading sections=%d findings=%d model=%s discarded=%d", len(pairs), len(findings),
                    gate or "used", sum(discarded.values()))
        return ProofreadingReport(document=document.path_label, document_sha256=document.sha256,
                                  sections_checked=[p.section_id for p in pairs], findings=findings,
                                  sections=reviews, discarded_proposals=dict(sorted(discarded.items())))

    @staticmethod
    def _summary(report: ProofreadingReport) -> str:
        automated = sum(f.origin == FindingOrigin.AUTOMATED_CHECK for f in report.findings)
        model = len(report.findings) - automated
        statuses = sorted({s.model_review for s in report.sections})
        span = report.sections_checked[0] if len(report.sections_checked) == 1 else \
            f"{len(report.sections_checked)} sections ({', '.join(report.sections_checked)})"
        return (f"{len(report.findings)} proposed finding(s) for {span}: {automated} from automated checks, "
                f"{model} from the language model (model review: {', '.join(statuses)}). These are proposals "
                f"only; the qualified native-Arabic proofreader decides on each one.")
