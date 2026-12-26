"""
General device knowledge base (Phase AI-5).

Loads one JSON file per device type from `ai/data/device_knowledge/`
(add a device type = drop another JSON file there; nothing else changes).
Everything returned from here is GENERAL KNOWLEDGE and callers must label
it as such - it is never hospital data.
"""
import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

from ai.config import get_settings
from ai.models.knowledge import DeviceKnowledge
from ai.services.text_utils import plain_words, slugify, tokenize

logger = logging.getLogger("imedora.ai.knowledge")


@dataclass(frozen=True)
class KnowledgeMatch:
    category: str
    section: str
    text: str
    score: float


class KnowledgeBase:
    def __init__(self, entries: Dict[str, DeviceKnowledge]):
        self._entries = entries
        self._alias_index: Dict[str, str] = {}
        for slug, entry in entries.items():
            for name in [slug, entry.category, *entry.aliases, *(entry.arabic.aliases if entry.arabic else [])]:
                self._alias_index.setdefault(slugify(name), slug)
        names = {plain_words(n): slug for slug, e in entries.items()
                 for n in [e.category, *e.aliases, *(e.arabic.aliases if e.arabic else [])]}
        self._names = sorted(((n, s) for n, s in names.items() if n), key=lambda x: -len(x[0]))
        self._flat = self._flatten()

    # ---- loading ----
    @classmethod
    def from_directory(cls, directory: Path) -> "KnowledgeBase":
        entries: Dict[str, DeviceKnowledge] = {}
        for path in sorted(Path(directory).glob("*.json")):
            try:
                entry = DeviceKnowledge(**json.loads(path.read_text(encoding="utf-8")))
            except Exception as exc:  # noqa: BLE001 - one bad file must not hide the others
                logger.warning("Skipping invalid knowledge file %s: %s", path.name, exc)
                continue
            entries[slugify(entry.category)] = entry
        return cls(entries)

    # ---- lookup ----
    def categories(self) -> List[str]:
        return sorted(e.category for e in self._entries.values())

    def resolve(self, name: str) -> Optional[str]:
        """Category/alias text -> slug, or None. Matches exactly after normalisation; no guessing."""
        return self._alias_index.get(slugify(name)) if name and name.strip() else None

    def get(self, name: str) -> Optional[DeviceKnowledge]:
        slug = self.resolve(name)
        return self._entries[slug] if slug else None

    def mentioned_in(self, text: str) -> Optional[str]:
        """The one device type a text names (longest name first), or None: none, or more than one."""
        rest, found = f" {plain_words(text)} ", set()
        for name, slug in self._names:
            if f" {name} " in rest:
                found.add(slug)
                rest = rest.replace(f" {name} ", "  ")
        return self._entries[found.pop()].category if len(found) == 1 else None

    # ---- search ----
    def _flatten(self) -> List[KnowledgeMatch]:
        flat: List[KnowledgeMatch] = []
        for entry in self._entries.values():
            c = entry.category
            flat.append(KnowledgeMatch(c, "description", f"{entry.description} {entry.intended_use}", 0))
            flat += [KnowledgeMatch(c, "key_component", comp, 0) for comp in entry.key_components]
            for issue in entry.common_issues:
                text = (f"{issue.issue}. Typical causes: {'; '.join(issue.typical_causes)}. "
                        f"First checks: {'; '.join(issue.first_checks)}.")
                flat.append(KnowledgeMatch(c, "common_issue", text, 0))
            flat += [KnowledgeMatch(c, "routine_check", chk, 0) for chk in entry.routine_checks]
            flat += [KnowledgeMatch(c, "safety_note", note, 0) for note in entry.safety_notes]
        return flat

    def search(self, query: str, limit: int = 5) -> List[KnowledgeMatch]:
        """Keyword search across every section. Score = share of query words found in the entry."""
        q = set(tokenize(query))
        if not q:
            return []
        scored: List[KnowledgeMatch] = []
        for m in self._flat:
            words = set(tokenize(m.text)) | set(tokenize(m.category))
            hit = len(q & words)
            if hit:
                scored.append(KnowledgeMatch(m.category, m.section, m.text, round(hit / len(q), 3)))
        scored.sort(key=lambda m: (-m.score, m.category, m.section))
        return scored[:limit]


@lru_cache
def get_knowledge_base() -> KnowledgeBase:
    return KnowledgeBase.from_directory(get_settings().knowledge_path)
