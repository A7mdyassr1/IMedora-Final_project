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


class ExecutionStatus(str, Enum):
    """Outcome of an agent or orchestrated run (Phase AI-9). Failures are never reported as empty results."""
    SUCCESS = "SUCCESS"
    DENIED = "DENIED"
    INVALID_INPUT = "INVALID_INPUT"
    NOT_FOUND = "NOT_FOUND"
    DATA_CONFLICT = "DATA_CONFLICT"
    TOOL_ERROR = "TOOL_ERROR"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"


STATUS_FOR_TOOL_ERROR = {
    ToolErrorCode.DATA_NOT_FOUND: ExecutionStatus.NOT_FOUND,
    ToolErrorCode.INVALID_INPUT: ExecutionStatus.INVALID_INPUT,
    ToolErrorCode.PERMISSION_DENIED: ExecutionStatus.DENIED,
    ToolErrorCode.TOOL_EXECUTION_ERROR: ExecutionStatus.TOOL_ERROR,
    ToolErrorCode.SERVICE_UNAVAILABLE: ExecutionStatus.SERVICE_UNAVAILABLE,
    ToolErrorCode.DATA_CONFLICT: ExecutionStatus.DATA_CONFLICT,
}


class ToolResult(BaseModel):
    tool_name: str
    success: bool
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    error_code: Optional[ToolErrorCode] = Field(
        default=None, description="None when data was returned; otherwise the reason there is none."
    )
    reason_code: Optional[str] = Field(
        default=None, description="Authorization/validation reason (AI-9), e.g. HOSPITAL_SCOPE_DENIED."
    )
    scope: Optional[Dict[str, Any]] = Field(
        default=None, description="Trusted scope the call ran under: scope level, hospital_ids, organization_id."
    )


class AgentResult(BaseModel):
    agent_name: str
    success: bool
    output: Optional[str] = None
    tool_results: List[ToolResult] = Field(default_factory=list)
    error: Optional[str] = None
    status: Optional[ExecutionStatus] = None
    error_code: Optional[str] = Field(default=None, description="Structured error code when not successful (AI-9).")
    response: Optional[Any] = Field(
        default=None, description="The agent's full response object (for the chatbot: a ChatResponse with sources)."
    )
