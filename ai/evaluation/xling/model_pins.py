"""Model revisions known to the harness, with an explicit PILOT vs FINAL-APPROVED distinction (Stage 7.1 / 7.2).

PILOT_PINS        resolved from `main` on 2026-11-19 and fixed for setup, smoke tests and pilot runs. A pilot revision is
                  NOT approved for final evaluation.
FINAL_APPROVED_REVISIONS
                  revisions the project owner has approved for final evaluation. EMPTY: no revision is approved yet.
                  Adding one is a recorded human decision, never automatic.

`model_specs.MODEL_REGISTRY` keeps revision=None; real runs name their revision explicitly (orchestrator
RealEncoderSpec) and the gate report flags any run whose revision is not final-approved.

Identity of the pinned artifacts (from the verified snapshots; see setup/MODEL_SETUP.md): the harness manifest hash
covers every file; the tokenizer files are additionally pinned here so tokenizer identity is checked on its own.
"""
from typing import Dict, Literal

from ai.evaluation.xling.model_specs import MODEL_REGISTRY, validate_commit_sha

PILOT_PINS: Dict[str, str] = {
    "e5-small": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
    "bge-small-en": "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
}
FINAL_APPROVED_REVISIONS: Dict[str, str] = {}   # human decision pending - deliberately empty

MANIFEST_SHA256: Dict[str, str] = {
    "e5-small": "325e342ef9bf2c9f990f176d4846b93be08c51f8b7813be881ec9835e938cbd3",
    "bge-small-en": "cb13e8a8d1dcd7a213dfab2d994dd75fe4f183b53aed63e778896921ed78733f",
}
TOKENIZER_IDENTITY: Dict[str, Dict[str, object]] = {
    "e5-small": {"tokenizer_class": "XLMRobertaTokenizer", "vocab_size": 250037, "model_max_length": 512,
                 "files": {"tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
                           "sentencepiece.bpe.model": "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
                           "tokenizer_config.json": "a1d6bc8734a6f635dc158508bef000f8e2e5a759c7d92f984b2c86e5ff53425b",
                           "special_tokens_map.json": "d05497f1da52c5e09554c0cd874037a083e1dc1b9cfd48034d1c717f1afc07a7"}},
    "bge-small-en": {"tokenizer_class": "BertTokenizer", "vocab_size": 30522, "model_max_length": 512,
                     "files": {"tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
                               "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
                               "tokenizer_config.json": "9261e7d79b44c8195c1cada2b453e55b00aeb81e907a6664974b4d7776172ab3",
                               "special_tokens_map.json": "b6d346be366a7d1d48332dbc9fdf3bf8960b5d879522b7799ddba59e76237ee3"}},
}

SETUP_PINS = PILOT_PINS   # Stage 7.1 name, kept for the fetch script and smoke tests

RevisionStatus = Literal["final_approved", "pilot", "unregistered"]


def revision_status(model_name_or_key: str, revision: str) -> RevisionStatus:
    key = next((k for k, s in MODEL_REGISTRY.items() if model_name_or_key in (k, s.name)), None)
    if key is None:
        return "unregistered"
    if FINAL_APPROVED_REVISIONS.get(key) == revision:
        return "final_approved"
    if PILOT_PINS.get(key) == revision:
        return "pilot"
    return "unregistered"


for _pins in (PILOT_PINS, FINAL_APPROVED_REVISIONS):
    for _key, _sha in _pins.items():
        if _key not in MODEL_REGISTRY:
            raise ImportError(f"pinned model {_key} is not in the approved registry")
        validate_commit_sha(_sha)
