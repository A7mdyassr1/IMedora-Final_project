"""Grounding and anti-hallucination checks (Phase AI-10). Internal: nothing here changes the public ChatResponse."""
from ai.grounding.evidence import EvidenceCollector, EvidenceSet
from ai.grounding.grounder import Grounder, render_note
from ai.grounding.models import (
    AtomKind, ClaimCheck, ClaimClass, ClaimStatus, EvidenceConflict, EvidenceItem, EvidenceKind, EvidenceReference,
    GroundedClaim, GroundingResult,
)

__all__ = [
    "AtomKind", "ClaimCheck", "ClaimClass", "ClaimStatus", "EvidenceCollector", "EvidenceConflict", "EvidenceItem",
    "EvidenceKind", "EvidenceReference", "EvidenceSet", "GroundedClaim", "Grounder", "GroundingResult", "render_note",
]
