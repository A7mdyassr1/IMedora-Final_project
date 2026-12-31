"""General device knowledge (Phase AI-5). Curated, manufacturer-neutral, and always labeled as such."""
from typing import List, Optional

from pydantic import BaseModel, Field

KNOWLEDGE_LABEL = "GENERAL KNOWLEDGE - generic guidance for this device type, not hospital data and not a manufacturer procedure"


class CommonIssue(BaseModel):
    issue: str
    typical_causes: List[str] = Field(min_length=1)
    first_checks: List[str] = Field(min_length=1)


class ArabicKnowledge(BaseModel):
    """The same entry in Arabic, so that the model does not have to translate technical terms itself."""
    category: str
    aliases: List[str] = Field(min_length=1)
    common_issues: List[CommonIssue] = Field(min_length=1)
    safety_notes: List[str] = Field(min_length=1)


class DeviceKnowledge(BaseModel):
    category: str
    aliases: List[str] = Field(default_factory=list)
    description: str
    intended_use: str
    key_components: List[str] = Field(min_length=1)
    common_issues: List[CommonIssue] = Field(min_length=1)
    routine_checks: List[str] = Field(min_length=1)
    safety_notes: List[str] = Field(min_length=1)
    source: str = "IMedora curated general knowledge"
    used_on_patients: bool = Field(default=False, description="May be connected to a patient while it is checked.")
    manuals: List[str] = Field(default_factory=list, description="Names of indexed manuals about this device type.")
    arabic: Optional[ArabicKnowledge] = None
