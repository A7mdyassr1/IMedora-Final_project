"""The agents IMedora ships: the chatbot (Phase AI-9, default) and the Arabic Proofreading Agent (ARCH-1).

Future agents (Knowledge, Analytics, Report) register here with their own
permitted tools and required permissions - nothing else has to change.
"""
from ai.agents.base import AgentDependencies, AgentSpec
from ai.agents.chatbot.agent import ChatbotAgent
from ai.agents.proofreading.agent import AGENT_NAME as PROOFREADER_NAME, ArabicProofreadingAgent
from ai.agents.registry import AgentRegistry
from ai.config import get_settings
from ai.security.permissions import DOCUMENTS_READ, HOSPITAL_PERMISSIONS, INSTRUCTIONS_PROOFREAD, KNOWLEDGE_READ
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


def _proofreader(deps: AgentDependencies, session: ToolSession) -> ArabicProofreadingAgent:
    settings = get_settings()
    return ArabicProofreadingAgent(deps.llm, session=session,
                                   allow_remote_llm=settings.proofreading_allow_remote_llm,
                                   time_budget_seconds=settings.proofreading_time_budget_seconds)


ARABIC_PROOFREADER = AgentSpec(
    name=PROOFREADER_NAME,
    description="Proposes corrections to the Arabic reviewer instructions A1-A10 against their English sections "
                "(fidelity, terminology, clarity, language, RTL formatting). Proposals for the human proofreader only.",
    factory=_proofreader,
    capabilities=frozenset({"arabic_proofreading", "translation_review"}),
    permitted_tools=frozenset(),  # no tools: it reads only the fixed instructions document, never tenant data
    required_permissions_any=frozenset({INSTRUCTIONS_PROOFREAD}),
)


def build_agent_registry() -> AgentRegistry:
    registry = AgentRegistry()
    registry.register(CHATBOT, default=True)
    registry.register(ARABIC_PROOFREADER)
    return registry
