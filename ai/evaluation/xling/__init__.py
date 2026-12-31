"""IMedora cross-lingual retrieval evaluation harness - Stage 1 (foundation only).

Isolated from production: no module here is imported by production code, and nothing here imports production
AI services, providers, prompts or the RAG runtime. Stage 1 contains no retrieval, embedding or LLM execution.
See README.md in this folder.
"""
from ai.evaluation.xling.constants import CORPUS_SHA256, DATASET_SCHEMA_VERSION, HARNESS_STAGE

__all__ = ["CORPUS_SHA256", "DATASET_SCHEMA_VERSION", "HARNESS_STAGE"]
