"""Agent registry (Phase AI-9): which agents exist, what they can do, which tools they may use."""
from typing import Any, Dict, List, Optional

from ai.agents.base import AgentSpec
from ai.security.authorization import AuthorizationEngine
from ai.tools.registry import ToolRegistry


class AgentRegistry:
    def __init__(self) -> None:
        self._specs: Dict[str, AgentSpec] = {}
        self._default: Optional[str] = None

    def register(self, spec: AgentSpec, default: bool = False) -> None:
        if not isinstance(spec, AgentSpec):
            raise TypeError("register() expects an AgentSpec")
        if spec.name in self._specs:
            raise ValueError(f"Agent already registered: {spec.name}")
        self._specs[spec.name] = spec
        if default:
            self._default = spec.name

    def has(self, name: str) -> bool:
        return name in self._specs

    def get(self, name: str) -> AgentSpec:
        return self._specs[name]

    def names(self) -> List[str]:
        return sorted(self._specs)

    @property
    def default(self) -> Optional[str]:
        return self._default

    def describe(self) -> List[Dict[str, Any]]:
        return [{"name": s.name, "description": s.description, "capabilities": sorted(s.capabilities)}
                for s in sorted(self._specs.values(), key=lambda s: s.name)]

    def validate_tools(self, tools: ToolRegistry) -> None:
        """Every tool an agent may use must exist - a typo must not silently become 'no tools'."""
        for spec in self._specs.values():
            missing = sorted(t for t in spec.permitted_tools if not tools.has(t) and t not in tools.unsupported)
            if missing:
                raise ValueError(f"Agent {spec.name} lists unknown tools: {missing}")

    def available_for(self, trusted: Any, engine: AuthorizationEngine) -> List[str]:
        return [n for n, s in sorted(self._specs.items()) if engine.agent_usable(trusted, s.required_permissions_any)]
