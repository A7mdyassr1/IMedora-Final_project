"""Pinned model revisions of the Stage 7.1 real-model setup (single source for the fetch script and smoke tests).

These commits were resolved from `main` on 2026-11-19 and are fixed. Pinning a revision for setup and smoke testing is
NOT an approval for final evaluation: `model_specs.MODEL_REGISTRY` keeps `revision=None`, and real runs name their
revision explicitly (orchestrator `RealEncoderSpec`), so the choice stays visible in every run plan.
"""
from ai.evaluation.xling.model_specs import MODEL_REGISTRY, validate_commit_sha

SETUP_PINS = {
    "e5-small": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
    "bge-small-en": "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
}
MANIFEST_SHA256 = {
    "e5-small": "325e342ef9bf2c9f990f176d4846b93be08c51f8b7813be881ec9835e938cbd3",
    "bge-small-en": "cb13e8a8d1dcd7a213dfab2d994dd75fe4f183b53aed63e778896921ed78733f",
}

for _key, _sha in SETUP_PINS.items():
    if _key not in MODEL_REGISTRY:
        raise ImportError(f"pinned model {_key} is not in the approved registry")
    validate_commit_sha(_sha)
