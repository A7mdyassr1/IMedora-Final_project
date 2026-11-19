"""The only sanctioned access path to diagnostic-only labels (for descriptive breakdowns in reports).

Gate code (eligibility.py and any later gates module) must not import this module or read `diagnostic_labels`;
tests/test_isolation.py enforces that statically.
"""
from types import MappingProxyType
from typing import Mapping

from ai.evaluation.xling.schemas import Dataset, DiagnosticLabels


def diagnostic_labels_by_topic(dataset: Dataset) -> Mapping[str, DiagnosticLabels]:
    return MappingProxyType({t.topic_id: t.diagnostic_labels for t in dataset.topics})
