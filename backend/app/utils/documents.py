"""PDF documents on devices and maintenance records (B13; Master Prompt §23: manuals, service reports,
calibration certificates).

A PDF is accepted only when it is a complete, unencrypted PDF without active content:
- the content starts with "%PDF-" and ends with "%%EOF" (a truncated or disguised file is refused);
- no encryption (/Encrypt): an encrypted file cannot be inspected;
- none of the names that make a PDF do something when opened: JavaScript (/JavaScript, /JS), launching
  programs (/Launch), embedded files (/EmbeddedFile, /EmbeddedFiles), rich media (/RichMedia), XFA forms
  (/XFA), submitting or importing data (/SubmitForm, /ImportData), and /GoToR / /GoToE jumps out of the
  document. Names are compared after resolving "#xx" escapes (/J#61vaScript is /JavaScript), and the
  check also reads inside Flate-compressed streams (object streams can hold dictionaries), with a cap on
  the total decompressed size so a compression bomb costs nothing.

The type comes from the content, never from the name or the client's Content-Type. The file is stored as
uploaded (unlike photos there is no metadata to strip safely without rewriting the PDF).
"""
import re
import zlib
from dataclasses import dataclass

PDF_MIME = "application/pdf"
MAX_INFLATED_BYTES = 64 * 1024 * 1024
FORBIDDEN_NAMES = frozenset({
    b"JavaScript", b"JS", b"Launch", b"EmbeddedFile", b"EmbeddedFiles", b"RichMedia", b"XFA", b"SubmitForm",
    b"ImportData", b"GoToR", b"GoToE", b"Encrypt",
})

_NAME = re.compile(rb"/([^\s/<>\[\]()%{}]+)")
_HEX = re.compile(rb"#([0-9A-Fa-f]{2})")
_STREAM = re.compile(rb"stream\r?\n")


class InvalidDocument(ValueError):
    """Not a PDF this API accepts (the message is safe to show)."""


@dataclass(frozen=True)
class CleanDocument:
    content: bytes
    mime_type: str = PDF_MIME
    extension: str = ".pdf"


def is_pdf(data: bytes) -> bool:
    return data[:5] == b"%PDF-"


def _names(chunk: bytes):
    for m in _NAME.finditer(chunk):
        yield _HEX.sub(lambda h: bytes([int(h.group(1), 16)]), m.group(1))


def _streams(data: bytes):
    """Decompressed contents of the Flate streams, within the total budget."""
    budget = MAX_INFLATED_BYTES
    for m in _STREAM.finditer(data):
        start = m.end()
        end = data.find(b"endstream", start)
        if end < 0:
            return
        inflater = zlib.decompressobj()
        try:
            out = inflater.decompress(data[start:end], budget + 1)
        except zlib.error:
            continue  # not Flate (images, other filters): nothing readable to check
        if len(out) > budget:
            raise InvalidDocument("The PDF expands to more data than allowed.")
        budget -= len(out)
        yield out


def check_pdf(data: bytes) -> CleanDocument:
    if not is_pdf(data):
        raise InvalidDocument("Only PDF documents, JPEG and PNG images are accepted.")
    if b"%%EOF" not in data[-2048:]:
        raise InvalidDocument("The PDF is incomplete (no end-of-file marker).")
    for chunk in (data, *_streams(data)):
        found = FORBIDDEN_NAMES.intersection(_names(chunk))
        if b"Encrypt" in found:
            raise InvalidDocument("Encrypted or password-protected PDFs are not accepted.")
        if found:
            raise InvalidDocument("PDFs with active content (scripts, launch actions, embedded files or forms that "
                                  "send data) are not accepted; print it to a new PDF and upload that.")
    return CleanDocument(data)
