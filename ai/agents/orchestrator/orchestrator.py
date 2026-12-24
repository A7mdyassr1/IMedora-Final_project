"""
Orchestrator (Phase AI-9): runs one user task end to end.

    AgentRequest (question + verified TrustedAuthContext)
      1. context check            -> DENIED if missing / unverified / expired / inactive
      2. agent selection          -> explicit `agent` or the registry default; unknown -> INVALID_INPUT
      3. agent authorization      -> DENIED if the context holds none of the agent's required permissions
      4. agent built per request  -> factory(deps, session): an immutable ToolSession bound to the SAME context and
                                     to the agent's tools that this user may use
      5. agent.run with a timeout -> SERVICE_UNAVAILABLE on timeout; any crash -> TOOL_ERROR (never raised)
      6. OrchestrationResult      -> status, response (ChatResponse with sources/issues), structured error

Routing between several agents by intent is AI-12; today the default agent is the chatbot, and the Arabic
Proofreading Agent is reached only by naming it (`agent: "arabic_proofreader"`).
Note: Python threads cannot be killed - a timed-out agent finishes in the background and its result is discarded.
AI-12 Phase 2: each request gets a RequestDeadline (ai/services/llm/limits.py). The agent's LLM is wrapped per request
(RequestBoundLLM: deadline check, call timeout = time left, context budget) and its ToolSession carries the same
deadline; on timeout the deadline is cancelled, so the abandoned agent starts no further model or tool call. A model
call already in flight runs until its (deadline-bounded) HTTP timeout - it cannot be interrupted from here.
"""
import contextvars
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any, Dict, List, Optional, Set

from pydantic import BaseModel, Field

from ai.agents.base import AgentDependencies, AgentRequest
from ai.agents.registry import AgentRegistry
from ai.models.agent import AgentResult, ExecutionStatus, ToolResult
from ai.models.chat import ChatResponse
from ai.models.proofreading import ProofreadingReport
from ai.security.audit import log_security_event
from ai.security.context import TrustedAuthContext
from ai.security.errors import PUBLIC_MESSAGES, AuthErrorCode
from ai.services.llm.base import LLMService
from ai.tools.registry import ToolRegistry

logger = logging.getLogger("imedora.ai.orchestrator")
TIMEOUT_MESSAGE = "The assistant took too long to answer. Please try again."


class OrchestrationResult(BaseModel):
    correlation_id: Optional[str] = None
    status: ExecutionStatus
    agent_name: Optional[str] = None
    message: Optional[str] = None
    response: Optional[ChatResponse] = None
    proofreading: Optional[ProofreadingReport] = Field(
        default=None, description="Arabic Proofreading Agent only: proposals for the human proofreader.")
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    tool_results: List[ToolResult] = Field(default_factory=list, description="Internal: for backend audit, not for users.")

    def public_dict(self) -> Dict[str, Any]:
        """What the backend may forward to the client: no tool payloads."""
        excluded = {"tool_results"} | ({"proofreading"} if self.proofreading is None else set())
        return self.model_dump(mode="json", exclude=excluded)  # chatbot replies keep their exact AI-9 shape


class Orchestrator:
    def __init__(self, agents: AgentRegistry, tools: ToolRegistry, llm: LLMService,
                 timeout_seconds: float = 120.0, max_workers: int = 4, budget: Any = None):
        agents.validate_tools(tools)
        if agents.default is None:
            raise ValueError("The agent registry has no default agent")
        self._agents, self._tools, self._llm = agents, tools, llm
        if budget is None:
            from ai.services.llm.budget import ContextBudget
            budget = ContextBudget.from_settings()
        self._budget = budget  # AI-12 Phase 2: every model call of every request must fit the context window
        self._engine = tools.engine
        self._timeout = timeout_seconds
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="imedora-agent")
        self._active: Set[Any] = set()  # the RequestDeadline of every request being handled
        self._active_lock = threading.Lock()

    def close(self) -> None:
        """Process shutdown: every request still running has its deadline cancelled - it starts no further model or
        tool call (a call already in flight ends at its own bounded timeout) - and no queued agent starts."""
        with self._active_lock:
            running = list(self._active)
        for deadline in running:
            deadline.cancel()
        self._pool.shutdown(wait=False, cancel_futures=True)

    def handle(self, request: AgentRequest) -> OrchestrationResult:
        trusted = getattr(request, "context", None)
        cid = trusted.correlation_id if isinstance(trusted, TrustedAuthContext) else None
        user = trusted.context.user_id if isinstance(trusted, TrustedAuthContext) else None
        agent_name: Optional[str] = None
        deadline: Any = None
        try:
            checked = self._engine.check_context(trusted)
            if not checked.allowed:
                return self._refuse(cid, user, None, ExecutionStatus.DENIED, checked.code, checked.detail)
            agent_name = request.agent or self._agents.default
            if not isinstance(agent_name, str) or not self._agents.has(agent_name):
                return self._refuse(cid, user, None, ExecutionStatus.INVALID_INPUT, AuthErrorCode.ORCHESTRATION_FAILED,
                                    "unknown agent", message="Unknown assistant.")
            spec = self._agents.get(agent_name)
            decision = self._engine.authorize_agent(trusted, agent_name, spec.required_permissions_any)
            if not decision.allowed:
                return self._refuse(cid, user, agent_name, ExecutionStatus.DENIED, decision.code, decision.detail, logged=True)

            from ai.services.llm.limits import RequestBoundLLM, RequestDeadline
            deadline = RequestDeadline(self._timeout)  # this request's only: another request is never affected
            with self._active_lock:
                self._active.add(deadline)
            session = self._tools.session(trusted, self._tools.usable_tools(trusted, spec.permitted_tools),
                                          data_credential=getattr(request, "data_credential", None),
                                          deadline=deadline)
            llm = RequestBoundLLM(self._llm, deadline, self._budget)
            agent = spec.factory(AgentDependencies(llm, self._tools), session)
            # the agent thread runs in a copy of this request's context: its log lines keep the request id
            future = self._pool.submit(contextvars.copy_context().run, agent.run, request.question,
                                       request.device_id, tuple(request.history))
            timed_out, result = False, None
            try:
                result = future.result(timeout=self._timeout)
                # An agent that FAILED after its time was up failed because of the deadline (its last model call
                # was cut at the time left): say so, the same as when it was still running.
                timed_out = not getattr(result, "success", False) and deadline.remaining() <= 0
            except FutureTimeout:
                deadline.cancel()  # the abandoned agent starts no further model or tool call
                future.cancel()
                timed_out = True
            if timed_out:
                return self._refuse(cid, user, agent_name, ExecutionStatus.SERVICE_UNAVAILABLE,
                                    AuthErrorCode.AGENT_EXECUTION_FAILED, "timeout",
                                    message=TIMEOUT_MESSAGE, outcome="error")
        except Exception as exc:  # noqa: BLE001 - nothing escapes the orchestrator
            logger.exception("orchestration failed")
            return self._refuse(cid, user, agent_name, ExecutionStatus.TOOL_ERROR, AuthErrorCode.ORCHESTRATION_FAILED,
                                type(exc).__name__, outcome="error")
        finally:
            if deadline is not None:
                with self._active_lock:
                    self._active.discard(deadline)
        return self._from_agent(cid, user, agent_name, result)

    # ---- helpers ----
    def _refuse(self, cid: Optional[str], user: Optional[str], agent: Optional[str], status: ExecutionStatus,
                code: AuthErrorCode, detail: str, message: Optional[str] = None, logged: bool = False,
                outcome: str = "deny") -> OrchestrationResult:
        if not logged:
            log_security_event("orchestration", outcome=outcome, code=code.value, correlation_id=cid, user_id=user,
                               agent=agent, detail=detail)
        return OrchestrationResult(correlation_id=cid, status=status, agent_name=agent, error_code=code.value,
                                   error_message=message or PUBLIC_MESSAGES[code])

    def _from_agent(self, cid: Optional[str], user: Optional[str], agent: str, result: Any) -> OrchestrationResult:
        if not isinstance(result, AgentResult):
            return self._refuse(cid, user, agent, ExecutionStatus.TOOL_ERROR, AuthErrorCode.AGENT_EXECUTION_FAILED,
                                "agent returned no AgentResult", outcome="error")
        status = result.status or (ExecutionStatus.SUCCESS if result.success else ExecutionStatus.TOOL_ERROR)
        code = result.error_code
        if result.success:
            error_message = None
        elif code in AuthErrorCode.__members__:
            error_message = PUBLIC_MESSAGES[AuthErrorCode(code)]
        elif status == ExecutionStatus.INVALID_INPUT:
            error_message = result.error  # e.g. "The question is too long" - safe and useful
        else:
            error_message = PUBLIC_MESSAGES[AuthErrorCode.AGENT_EXECUTION_FAILED]
        log_security_event("orchestration", outcome="allow" if result.success else ("deny" if status == ExecutionStatus.DENIED else "error"),
                           code=code, correlation_id=cid, user_id=user, agent=agent, detail=status.value)
        return OrchestrationResult(
            correlation_id=cid, status=status, agent_name=agent, message=result.output,
            response=result.response if isinstance(result.response, ChatResponse) else None,
            proofreading=result.response if isinstance(result.response, ProofreadingReport) else None,
            error_code=code, error_message=error_message, tool_results=result.tool_results,
        )
