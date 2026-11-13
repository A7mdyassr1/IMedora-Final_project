"""The agents IMedora ships (Phase AI-9): only the chatbot so far.

Future agents (Knowledge, Analytics, Report) register here with their own
permitted tools and required permissions - nothing else has to change.
"""
from ai.agents.base import AgentDependencies, AgentSpec
from ai.agents.chatbot.agent import ChatbotAgent
from ai.agents.registry import AgentRegistry
from ai.security.permissions import DOCUMENTS_READ, HOSPITAL_PERMISSIONS, KNOWLEDGE_READ
from ai.security.tool_policies import TOOL_POLICIES
from ai.tools.registry import ToolSession


def _chatbot(deps: AgentDependencies, session: ToolSession) -> ChatbotAgent:
    return ChatbotAgent(deps.llm, deps.tools, session=session)


CHATBOT = AgentSpec(
    name="chatbot",
    description="Answers questions about devices, maintenance, tickets, risk, QA, stock and general device guidance.",
    factory=_chatbot,
    capabilities=frozenset({"question_answering", "device_lookup", "maintenance", "tickets", "risk", "quality_assurance",
                            "inventory", "analytics", "general_knowledge", "documents"}),
    permitted_tools=frozenset(TOOL_POLICIES),  # general assistant: any tool - each call still authorized per user
    required_permissions_any=HOSPITAL_PERMISSIONS | {KNOWLEDGE_READ, DOCUMENTS_READ},
)


def build_agent_registry() -> AgentRegistry:
    registry = AgentRegistry()
    registry.register(CHATBOT, default=True)
    return registry
