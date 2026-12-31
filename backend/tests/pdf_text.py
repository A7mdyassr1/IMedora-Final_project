"""Reads the text of a PDF a test received (pypdfium2, tests only)."""
import pypdfium2


def pages(content: bytes) -> list:
    assert content.startswith(b"%PDF")
    document = pypdfium2.PdfDocument(content)
    try:
        out = []
        for i in range(len(document)):
            page = document[i]
            text = page.get_textpage()
            out.append(" ".join(text.get_text_range().split()))
            text.close()
            page.close()
        return out
    finally:
        document.close()


def text(content: bytes) -> str:
    return " ".join(pages(content))
