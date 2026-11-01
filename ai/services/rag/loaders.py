"""Reads supported files into (page_number | None, text) pairs."""
import logging
from pathlib import Path
from typing import List, Optional, Tuple

# pypdf logs one warning per font it cannot fully decode (hundreds for a big manual). Text still extracts.
logging.getLogger("pypdf").setLevel(logging.ERROR)

SUPPORTED_SUFFIXES = {".pdf": "pdf", ".txt": "txt", ".md": "markdown", ".markdown": "markdown"}


def document_type_for(path: Path) -> Optional[str]:
    return SUPPORTED_SUFFIXES.get(path.suffix.lower())


def load_pages(path: Path) -> List[Tuple[Optional[int], str]]:
    kind = document_type_for(path)
    if kind is None:
        raise ValueError(f"Unsupported file type: {path.suffix}")
    if kind == "pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("Reading PDFs needs `pip install pypdf`.") from exc
        reader = PdfReader(str(path))
        if getattr(reader, "is_encrypted", False):
            # Most manuals are only "owner-protected" (no open password): an empty password unlocks them.
            try:
                unlocked = reader.decrypt("")
            except Exception as exc:  # noqa: BLE001 - e.g. AES needs the `cryptography` package
                raise ValueError(
                    f"PDF is protected and could not be unlocked ({exc}). Try: pip install cryptography"
                ) from exc
            if not unlocked:
                raise ValueError("PDF needs a password to open - get an unprotected copy of the file")
        pages = [(i + 1, (page.extract_text() or "")) for i, page in enumerate(reader.pages)]
        if not any(text.strip() for _, text in pages):
            raise ValueError("No extractable text (scanned PDF? it needs OCR first)")
        return pages
    return [(None, path.read_text(encoding="utf-8", errors="replace"))]
