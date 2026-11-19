"""Planner prompt variants. Identifiers and policy only; no prompt text is defined or changed here.

P0 - the unchanged production planner prompts (ai/prompts/chatbot/system.md and plan.md), referenced by path.
     These files are never edited by the harness; later stages record their SHA-256 in each planner run.
P1 - experimental, harness-only (e.g. an explicit "write the search query in English" instruction).
     Its content is an open human decision. P1 is never production and never feeds a final acceptance gate.
"""
from enum import Enum
from typing import Literal, Tuple

from pydantic import BaseModel, ConfigDict, model_validator


class PromptVariantId(str, Enum):
    P0 = "P0"
    P1 = "P1"


class PromptVariant(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: PromptVariantId
    description: str
    production: bool
    eligible_for_final_gates: bool
    prompt_files: Tuple[str, ...] = ()
    modifies_production_prompts: Literal[False] = False

    @model_validator(mode="after")
    def _policy(self) -> "PromptVariant":
        if self.production != (self.id is PromptVariantId.P0):
            raise ValueError("only P0 is the production prompt")
        if self.id is PromptVariantId.P1 and self.eligible_for_final_gates:
            raise ValueError("P1 is experimental only and can never feed a final acceptance gate")
        if self.id is PromptVariantId.P1 and self.prompt_files:
            raise ValueError("P1 must not point at production prompt files")
        return self


P0 = PromptVariant(
    id=PromptVariantId.P0,
    description="Unchanged production planner prompts.",
    production=True,
    eligible_for_final_gates=True,
    prompt_files=("ai/prompts/chatbot/system.md", "ai/prompts/chatbot/plan.md"),
)
P1 = PromptVariant(
    id=PromptVariantId.P1,
    description="Experimental harness-only planner variant. Content pending a human decision.",
    production=False,
    eligible_for_final_gates=False,
)
PROMPT_VARIANTS = {P0.id: P0, P1.id: P1}


def is_final_gate_prompt(variant: PromptVariantId) -> bool:
    return PROMPT_VARIANTS[variant].eligible_for_final_gates
