"""
Agent contracts (Phase AI-9).

Every agent - the chatbot today, Knowledge/Analytics/Report agents later - is
described by an AgentSpec and built per request by its factory. The factory gets
an immutable ToolSession created by the orchestrator: bound to the SAME verified
TrustedAuthContext the orchestrator received and to the tools this agent may use
for this user. Every tool call through it is authorized again against the context.
"""
import re
from dataclasses import dataclass, field
from typing import Any, Callable, FrozenSet, Optional, Protocol, Sequence, Tuple

from ai.models.agent import AgentResult
from ai.models.chat import ChatMessage
from ai.services.llm.base import LLMService
from ai.tools.registry import ToolRegistry, ToolSession

AGENT_NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]{1,49}")


class Agent(Protocol):
    def run(self, question: str, device_id: Optional[str] = None, history: Sequence[ChatMessage] = ()) -> AgentResult:
        """Answer one request. Must never raise: failures are an AgentResult with a status and error_code."""


@dataclass(frozen=True)
class AgentDependencies:
    llm: LLMService
    tools: ToolRegistry


# factory(dependencies, session) -> Agent ; session.trusted is the verified context
AgentFactory = Callable[[AgentDependencies, ToolSession], Agent]


@dataclass(frozen=True)
class AgentSpec:
    name: str
    description: str
    factory: AgentFactory
    capabilities: FrozenSet[str] = frozenset()
    permitted_tools: FrozenSet[str] = frozenset()       # the most this agent may ever call
    required_permissions_any: FrozenSet[str] = frozenset()  # context must hold at least one to use the agent

    def __post_init__(self) -> None:
        if not AGENT_NAME_PATTERN.fullmatch(self.name):
            raise ValueError(f"invalid agent name: {self.name!r}")
        for attr in ("capabilities", "permitted_tools", "required_permissions_any"):
            if not isinstance(getattr(self, attr), frozenset):
                raise TypeError(f"{attr} must be a frozenset")
        if not callable(self.factory):
            raise TypeError("factory must be callable")


@dataclass(frozen=True)
class AgentRequest:
    """One user task, as it enters the orchestrator. `context` must be the verified TrustedAuthContext."""
    question: str
    context: Any
    device_id: Optional[str] = None
    history: Tuple[ChatMessage, ...] = field(default_factory=tuple)
    agent: Optional[str] = None  # explicit agent selection; validated, never trusted to grant anything
    # Decision 7: the request's read-only data token (ai.services.data.backend_provider.DataCredential), from its
    # own header - never from the payload. Used only by the data provider; never shown to agents or the model.
    data_credential: Any = field(default=None, repr=False, compare=False)
