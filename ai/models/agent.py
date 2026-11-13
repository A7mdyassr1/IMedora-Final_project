"""
Agent/tool result models - the common envelope every tool call and every
agent run returns, so the orchestrator (Phase AI-12) can reason about
success/failure uniformly instead of each agent inventing its own shape.
"""
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class Intent(str, Enum):
    DEVICE_QUERY = "DEVICE_QUERY"
    MAINTENANCE_QUERY = "MAINTENANCE_QUERY"
    TICKET_QUERY = "TICKET_QUERY"
    RISK_QUERY = "RISK_QUERY"
    QA_QUERY = "QA_QUERY"
    INVENTORY_QUERY = "INVENTORY_QUERY"
    ANALYTICS_QUERY = "ANALYTICS_QUERY"
    REPORT_QUERY = "REPORT_QUERY"
    KNOWLEDGE_QUERY = "KNOWLEDGE_QUERY"
    DOCUMENT_SEARCH = "DOCUMENT_SEARCH"
    GENERAL_QUERY = "GENERAL_QUERY"


class ToolErrorCode(str, Enum):
    """Why a tool call produced no usable data (Phase AI-8.1).

    DATA_NOT_FOUND is the only one with success=True: the call worked and nothing matched.
    All the others are failures (success=False) and must never be presented as an empty result.
    DATA_CONFLICT is raised by agents when two records disagree, not by individual tools.
    """
    DATA_NOT_FOUND = "DATA_NOT_FOUND"
    INVALID_INPUT = "INVALID_INPUT"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    TOOL_EXECUTION_ERROR = "TOOL_EXECUTION_ERROR"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    DATA_CONFLICT = "DATA_CONFLICT"


class ToolResult(BaseModel):
    tool_name: str
    success: bool
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    error_code: Optional[ToolErrorCode] = Field(
        default=None, description="None when data was returned; otherwise the reason there is none."
    )


class AgentResult(BaseModel):
    agent_name: str
    success: bool
    output: Optional[str] = None
    tool_results: List[ToolResult] = Field(default_factory=list)
    error: Optional[str] = None
