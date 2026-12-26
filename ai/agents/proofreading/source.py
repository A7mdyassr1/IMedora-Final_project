"""
The one document the Arabic Proofreading Agent reads: the P18 reviewer instructions (English 1-10, Arabic A1-A10).

Read only: the file is opened in binary read mode, never written, and its path is fixed here - no request,
user text or model output can choose another file. The document is protected (reviewer instructions,
P18 governance); corrections are made by people, in a new instructions version.
"""
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[3]
INSTRUCTIONS_PATH = REPO_ROOT / "ai" / "evaluation" / "xling" / "review" / "REVIEWER_INSTRUCTIONS.md"
MAX_DOCUMENT_BYTES = 256 * 1024
SECTION_COUNT = 10
ARABIC_PART_HEADING = "# تعليمات المراجعين"

_EN_HEADING = re.compile(r"^## (\d+)\. (.+)$")
_AR_HEADING = re.compile(r"^## A(\d+)\. (.+)$")


class SourceError(ValueError):
    """The instructions document is missing, too large, not UTF-8, or not structured as 1-10 / A1-A10."""


@dataclass(frozen=True)
class Section:
    number: int
    title: str
    body: str
    line: int  # 1-based line of the heading

    @property
    def text(self) -> str:
        """Heading title and body: what the checks compare."""
        return f"{self.title}\n{self.body}"

    def line_of(self, offset_in_text: int) -> int:
        """Document line of a character offset within `text` (title = heading line)."""
        return self.line + self.text.count("\n", 0, offset_in_text)


@dataclass(frozen=True)
class SectionPair:
    number: int
    english: Section
    arabic: Section

    @property
    def section_id(self) -> str:
        return f"A{self.number}"


@dataclass(frozen=True)
class InstructionsDocument:
    path_label: str
    sha256: str
    pairs: Tuple[SectionPair, ...]

    def pair(self, number: int) -> SectionPair:
        return self.pairs[number - 1]


def _sections(lines: List[str], start: int, heading: re.Pattern) -> List[Section]:
    found: List[Section] = []
    current = None  # (number, title, line_index, body_lines)
    for index, line in enumerate(lines):
        match = heading.match(line)
        ends_section = line.startswith("#") or line.strip() == "---"
        if current is not None and (match or ends_section):
            number, title, at, body = current
            found.append(Section(number, title.strip(), "\n".join(body).strip("\n"), start + at + 1))
            current = None
        if match:
            current = (int(match.group(1)), match.group(2), index, [])
        elif current is not None:
            current[3].append(line)
    if current is not None:
        number, title, at, body = current
        found.append(Section(number, title.strip(), "\n".join(body).strip("\n"), start + at + 1))
    return found


def parse_instructions(text: str, path_label: str, sha256: str) -> InstructionsDocument:
    lines = text.replace("\r\n", "\n").split("\n")
    starts = [i for i, line in enumerate(lines) if line.startswith(ARABIC_PART_HEADING)]
    if len(starts) != 1:
        raise SourceError("expected exactly one Arabic part heading")
    split = starts[0]
    english = _sections(lines[:split], 0, _EN_HEADING)
    arabic = _sections(lines[split + 1:], split + 1, _AR_HEADING)
    expected = list(range(1, SECTION_COUNT + 1))
    if [s.number for s in english] != expected or [s.number for s in arabic] != expected:
        raise SourceError("sections must be exactly 1-10 (English) and A1-A10 (Arabic), in order")
    if any(not s.body.strip() for s in english + arabic):
        raise SourceError("a section has no text")
    pairs = tuple(SectionPair(n, english[n - 1], arabic[n - 1]) for n in expected)
    return InstructionsDocument(path_label, sha256, pairs)


def load_instructions(path: Path = INSTRUCTIONS_PATH) -> InstructionsDocument:
    try:
        with open(path, "rb") as handle:          # binary READ only
            data = handle.read(MAX_DOCUMENT_BYTES + 1)
    except OSError:
        raise SourceError("the reviewer instructions could not be read") from None
    if len(data) > MAX_DOCUMENT_BYTES:
        raise SourceError("the reviewer instructions are larger than expected")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise SourceError("the reviewer instructions are not UTF-8") from None
    try:
        label = path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        label = path.name
    return parse_instructions(text, label, hashlib.sha256(data).hexdigest())
