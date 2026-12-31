"""
Tool registry - the single place tools are looked up and executed.

`build_registry(provider)` binds the 47 tools to a DataProvider and attaches
each tool's permission policy (ai/security/tool_policies.py). A tool without a
policy makes the build fail - nothing executes unclassified.

Two ways to run a tool:

registry.session(trusted_context, permitted_tools).execute(name, arguments)   <- agents (Phase AI-9)
    For one request, under one verified TrustedAuthContext:
      1. unknown tool -> INVALID_INPUT;  context missing/invalid/expired -> denied;
         tool outside the agent's permitted tools -> TOOL_NOT_AUTHORIZED
      2. AuthorizationEngine.authorize_tool: permission + hospital scope (deny by default)
      3. the trusted scope fills a missing hospital selector; arguments are validated
      4. the tool runs on a ScopedDataProvider limited to the authorized hospitals
      5. the result carries scope metadata; failure messages are made safe to show
    Every step is decided in code; the language model cannot change any of it.

registry.call(name, **arguments)   <- tests and offline tooling ONLY
    Runs without any authorization context, over ALL hospitals. Refused unless the
    registry was built with allow_unscoped_calls=True (fail closed). Production code
    never builds such a registry.

Arguments are validated before any tool runs (ai/tools/validation.py, AI-8.1).
"""
import functools
import inspect
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional

from ai.models.agent import ToolErrorCode, ToolResult
from ai.security.audit import log_security_event
from ai.security.authorization import AuthorizationEngine
from ai.security.errors import PUBLIC_MESSAGES, AuthErrorCode
from ai.security.permissions import Scope
from ai.security.scoped_provider import ReferenceOnlyProvider, ScopedDataProvider
from ai.security.tool_policies import TOOL_POLICIES, ToolPolicy
from ai.services.data.base import DataProvider
from ai.tools.base import ToolInputError
from ai.tools.validation import signature_of, validate_arguments
from ai.tools.analytics_tools.analytics_tools import TOOLS as ANALYTICS_TOOLS
from ai.tools.device_tools.device_tools import TOOLS as DEVICE_TOOLS
from ai.tools.inventory_tools.inventory_tools import TOOLS as INVENTORY_TOOLS
from ai.tools.knowledge_tools.knowledge_tools import TOOLS as KNOWLEDGE_TOOLS
from ai.tools.maintenance_tools.maintenance_tools import TOOLS as MAINTENANCE_TOOLS
from ai.tools.qa_tools.qa_tools import TOOLS as QA_TOOLS
from ai.tools.rag_tools.rag_tools import TOOLS as RAG_TOOLS
from ai.tools.risk_tools.risk_tools import TOOLS as RISK_TOOLS
from ai.tools.ticket_tools.ticket_tools import TOOLS as TICKET_TOOLS

ALL_TOOLS = [*DEVICE_TOOLS, *MAINTENANCE_TOOLS, *TICKET_TOOLS, *RISK_TOOLS, *QA_TOOLS, *INVENTORY_TOOLS, *ANALYTICS_TOOLS,
             *KNOWLEDGE_TOOLS, *RAG_TOOLS]

logger = logging.getLogger("imedora.ai.tools")

# Failure messages shown to the model/user instead of raw exception text (which can hold host names, SQL...).
SAFE_FAILURE = {
    ToolErrorCode.SERVICE_UNAVAILABLE: "The data service could not be reached.",
    ToolErrorCode.TOOL_EXECUTION_ERROR: "The lookup failed.",
    ToolErrorCode.PERMISSION_DENIED: PUBLIC_MESSAGES[AuthErrorCode.TOOL_NOT_AUTHORIZED],
}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    category: str
    description: str
    parameters: List[str]
    func: Callable[..., ToolResult]  # bound to the registry's provider - used only by unscoped call()
    required: List[str] = field(default_factory=list)  # the parameters without a default value
    signature: Optional[Dict[str, inspect.Parameter]] = None  # used to validate arguments; None = not validated
    tool_fn: Optional[Callable[..., ToolResult]] = None  # the unbound tool: tool_fn(provider, **arguments)
    policy: Optional[ToolPolicy] = None


def _failure(tool: str, code: ToolErrorCode, message: str, reason: Optional[str] = None) -> ToolResult:
    return ToolResult(tool_name=tool, success=False, error=message, error_code=code, reason_code=reason)


class ToolRegistry:
    def __init__(self, specs: Dict[str, ToolSpec], provider: Optional[DataProvider] = None,
                 engine: Optional[AuthorizationEngine] = None, allow_unscoped_calls: bool = False):
        self._specs = specs
        self.provider = provider
        # known tools this data source cannot answer: not registered, but not a typo either (AgentRegistry.validate_tools)
        self.unsupported: FrozenSet[str] = frozenset(getattr(provider, "unsupported_tools", ()))
        self.engine = engine or AuthorizationEngine()
        self._allow_unscoped = allow_unscoped_calls

    def names(self) -> List[str]:
        return sorted(self._specs)

    def get(self, name: str) -> ToolSpec:
        return self._specs[name]

    def has(self, name: str) -> bool:
        return name in self._specs

    def by_category(self, category: str) -> List[ToolSpec]:
        return [s for s in self._specs.values() if s.category == category]

    def describe(self, names: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
        wanted = None if names is None else set(names)
        return [
            {"name": s.name, "category": s.category, "description": s.description, "parameters": s.parameters,
             "required": s.required}
            for s in sorted(self._specs.values(), key=lambda s: s.name) if wanted is None or s.name in wanted
        ]

    def usable_tools(self, trusted: Any, permitted: Optional[Iterable[str]] = None) -> FrozenSet[str]:
        """Tools this context could use (and, if given, that are in `permitted`). For catalogues, not enforcement."""
        allowed = None if permitted is None else set(permitted)
        return frozenset(n for n, s in self._specs.items()
                         if (allowed is None or n in allowed) and self.engine.tool_usable(trusted, s.policy))

    def session(self, trusted: Any, permitted_tools: Optional[Iterable[str]] = None,
                data_credential: Any = None, deadline: Any = None) -> "ToolSession":
        """`data_credential`: this request's Decision 7 data token. A provider that reads per request
        (BackendDataProvider.for_request) is bound to it once, for the whole session; others ignore it.
        `deadline`: AI-12 Phase 2 - the request's RequestDeadline (ai/services/llm/limits.py), or None."""
        provider = self.provider
        bind = getattr(provider, "for_request", None)
        if callable(bind):
            provider = bind(data_credential)
        return ToolSession(self, trusted, None if permitted_tools is None else frozenset(permitted_tools), provider,
                           deadline)

    def call(self, name: str, /, **kwargs: Any) -> ToolResult:  # positional-only: an argument called "name" can't collide
        """UNSCOPED execution for tests/offline tooling. Refused unless built with allow_unscoped_calls=True."""
        if not self._allow_unscoped:
            log_security_event("tool_authorization", outcome="deny", code=AuthErrorCode.AUTH_CONTEXT_MISSING.value,
                               tool=str(name)[:100], detail="unscoped call refused")
            return _failure(str(name)[:100], ToolErrorCode.PERMISSION_DENIED,
                            PUBLIC_MESSAGES[AuthErrorCode.AUTH_CONTEXT_MISSING], AuthErrorCode.AUTH_CONTEXT_MISSING.value)
        spec = self._specs.get(name)
        if spec is None:
            logger.info("tool call rejected: unknown tool")
            return _failure(str(name)[:100], ToolErrorCode.INVALID_INPUT, f"Unknown tool: {str(name)[:100]}",
                            AuthErrorCode.INVALID_TOOL_ARGUMENTS.value)
        if spec.signature is not None:
            try:
                kwargs = validate_arguments(name, spec.signature, kwargs)
            except ToolInputError as exc:
                logger.info("tool call rejected: tool=%s reason=invalid_input", name)
                return _failure(name, ToolErrorCode.INVALID_INPUT, f"Invalid input: {exc}",
                                AuthErrorCode.INVALID_TOOL_ARGUMENTS.value)
        return spec.func(**kwargs)


class ToolSession:
    """Executes tools for ONE request under ONE verified context. Create with ToolRegistry.session()."""

    __slots__ = ("registry", "trusted", "permitted_tools", "_provider", "deadline")

    def __init__(self, registry: ToolRegistry, trusted: Any, permitted_tools: Optional[FrozenSet[str]],
                 provider: Any = None, deadline: Any = None):
        object.__setattr__(self, "registry", registry)
        object.__setattr__(self, "trusted", trusted)
        object.__setattr__(self, "permitted_tools", permitted_tools)
        object.__setattr__(self, "_provider", registry.provider if provider is None else provider)
        object.__setattr__(self, "deadline", deadline)  # AI-12 Phase 2: checked before every tool call

    def __setattr__(self, name: str, value: Any) -> None:  # context and tool set are fixed for the request
        raise AttributeError("ToolSession is immutable")

    def execute(self, name: str, arguments: Optional[Mapping[str, Any]] = None) -> ToolResult:
        registry, engine = self.registry, self.registry.engine
        tool = str(name)[:100]
        if self.deadline is not None:  # AI-12 Phase 2: a cancelled / timed-out request starts no tool (raises)
            self.deadline.check(f"the {tool} lookup")
        spec = registry._specs.get(name)
        if spec is None:
            return _failure(tool, ToolErrorCode.INVALID_INPUT, f"Unknown tool: {tool}", AuthErrorCode.INVALID_TOOL_ARGUMENTS.value)
        if arguments is not None and not isinstance(arguments, Mapping):
            return _failure(tool, ToolErrorCode.INVALID_INPUT, "Invalid input: arguments must be an object.",
                            AuthErrorCode.INVALID_TOOL_ARGUMENTS.value)
        args = dict(arguments or {})
        context_check = engine.check_context(self.trusted)
        if not context_check.allowed:
            log_security_event("tool_authorization", outcome="deny", code=context_check.code.value, tool=tool,
                               detail=context_check.detail)
            return _failure(tool, ToolErrorCode.PERMISSION_DENIED, context_check.public_message, context_check.code.value)
        context = self.trusted.context
        if self.permitted_tools is not None and name not in self.permitted_tools:
            log_security_event("tool_authorization", outcome="deny", code=AuthErrorCode.TOOL_NOT_AUTHORIZED.value,
                               tool=tool, correlation_id=context.correlation_id, user_id=context.user_id,
                               organization_id=context.organization_id, detail="not permitted for this agent")
            return _failure(tool, ToolErrorCode.PERMISSION_DENIED, f"The tool {tool} is not available to this assistant.",
                            AuthErrorCode.TOOL_NOT_AUTHORIZED.value)

        decision = engine.authorize_tool(self.trusted, name, spec.policy, args)
        if not decision.allowed:
            code = (ToolErrorCode.INVALID_INPUT if decision.code == AuthErrorCode.INVALID_TOOL_ARGUMENTS
                    else ToolErrorCode.PERMISSION_DENIED)
            return _failure(tool, code, decision.public_message, decision.code.value)

        # The trusted scope selects the hospital when the request didn't (never the other way round).
        selector = spec.policy.hospital_param
        if selector and args.get(selector) is None and len(decision.hospital_ids) == 1:
            args[selector] = decision.hospital_ids[0]
        try:
            clean = validate_arguments(name, spec.signature, args)
        except ToolInputError as exc:
            return _failure(tool, ToolErrorCode.INVALID_INPUT, f"Invalid input: {exc}",
                            AuthErrorCode.INVALID_TOOL_ARGUMENTS.value)

        if decision.scope in (Scope.HOSPITAL, Scope.MULTI_HOSPITAL):
            provider: Any = ScopedDataProvider(self._provider, decision.hospital_ids, context.organization_id,
                                               context.correlation_id, tool)
        else:
            provider = ReferenceOnlyProvider()
        started = time.perf_counter()
        if self.deadline is not None:  # AI-12 Phase 2: visible to a provider that makes several calls per tool call
            from ai.services.llm.limits import active_deadline
            with active_deadline(self.deadline):
                result = spec.tool_fn(provider, **clean)
        else:
            result = spec.tool_fn(provider, **clean)

        update: Dict[str, Any] = {"scope": {"level": decision.scope.value, "hospital_ids": list(decision.hospital_ids),
                                            "organization_id": context.organization_id}}
        if not result.success and result.error_code in SAFE_FAILURE:
            update["error"] = SAFE_FAILURE[result.error_code]  # raw exception text stays out of prompts and replies
            if result.error_code == ToolErrorCode.PERMISSION_DENIED:
                update["reason_code"] = AuthErrorCode.TOOL_NOT_AUTHORIZED.value
        log_security_event(
            "tool_execution",
            outcome="allow" if result.success else ("deny" if result.error_code == ToolErrorCode.PERMISSION_DENIED else "error"),
            code=(result.error_code.value if result.error_code else None), tool=tool,
            correlation_id=context.correlation_id, user_id=context.user_id, organization_id=context.organization_id,
            hospital_ids=decision.hospital_ids, detail=f"{(time.perf_counter() - started) * 1000:.0f}ms",
        )
        return result.model_copy(update=update)


def build_registry(provider: DataProvider, *, engine: Optional[AuthorizationEngine] = None,
                   allow_unscoped_calls: bool = False) -> ToolRegistry:
    specs: Dict[str, ToolSpec] = {}
    unsupported = getattr(provider, "unsupported_tools", frozenset())  # lookups this data source cannot answer
    for fn in ALL_TOOLS:
        if fn.tool_name in unsupported:  # type: ignore[attr-defined]
            continue
        # `fn.__wrapped__` is the undecorated function - used to read the real signature/docstring.
        raw = fn.__wrapped__  # type: ignore[attr-defined]
        signature = signature_of(raw)
        params = list(signature)
        doc = (inspect.getdoc(raw) or "").strip().splitlines()[0] if inspect.getdoc(raw) else ""
        policy = TOOL_POLICIES.get(fn.tool_name)  # type: ignore[attr-defined]
        if policy is None:
            raise ValueError(f"Tool {fn.tool_name} has no permission policy")  # type: ignore[attr-defined]
        spec = ToolSpec(
            name=fn.tool_name,  # type: ignore[attr-defined]
            category=fn.category,  # type: ignore[attr-defined]
            description=doc,
            parameters=params,
            func=functools.partial(fn, provider),
            required=[n for n, p in signature.items() if p.default is inspect.Parameter.empty],
            signature=signature,
            tool_fn=fn,
            policy=policy,
        )
        if spec.name in specs:
            raise ValueError(f"Duplicate tool name: {spec.name}")
        specs[spec.name] = spec
    return ToolRegistry(specs, provider=provider, engine=engine, allow_unscoped_calls=allow_unscoped_calls)
