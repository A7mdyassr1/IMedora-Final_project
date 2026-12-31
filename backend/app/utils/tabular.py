"""Reading uploaded spreadsheets for the data import (B12, Master Prompt §36).

Accepted: Excel workbooks (.xlsx, first worksheet) and CSV text (UTF-8, comma / semicolon / tab).
The format is recognised from the CONTENT, never from the file name or the client's content type.

What a hostile file cannot do here:
- Zip bombs: the workbook's zip directory is checked before anything is decompressed (entry count,
  total uncompressed size, compression ratio); encrypted entries are refused.
- XML attacks: openpyxl parses the workbook XML with defusedxml (a pinned dependency), so entity
  expansion and external entities are refused.
- Formulas: never evaluated; a formula cell is reported as an error on its row ("type the value").
- Size: at most `max_rows` data rows and MAX_COLUMNS columns; the caller limits the file size.
- External links and macros are never loaded (.xlsm / .xls are refused as unsupported).

Result: the header row (row 1) normalised to column keys, then every non-empty data row with its
spreadsheet row number. Cell values are strings (numbers written without a trailing ".0") or ISO
date strings for Excel date cells; empty cells are None. Nothing here knows about devices: column
meaning and validation belong to app/services/imports.
"""
import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Dict, List, Optional

MAX_COLUMNS = 50
MAX_CELL_CHARS = 10_000
# Zip-bomb limits for .xlsx (a real 5 000-row register is a few MB uncompressed).
MAX_ZIP_ENTRIES = 1_000
MAX_UNCOMPRESSED_BYTES = 200 * 1024 * 1024
MAX_COMPRESSION_RATIO = 200

FORMULA_MESSAGE = "Formulas are not accepted; type the value itself."

_XLSX_MAGIC = b"PK\x03\x04"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # legacy .xls / encrypted Office files


class TabularError(Exception):
    """The file cannot be read as a table. `unsupported` = wrong format (415), else malformed (422)."""

    def __init__(self, message: str, *, unsupported: bool = False):
        super().__init__(message)
        self.message = message
        self.unsupported = unsupported


@dataclass
class DataRow:
    number: int                                   # spreadsheet row number (the header is row 1)
    values: Dict[str, Optional[str]]              # column key -> text (None = empty)
    issues: Dict[str, str] = field(default_factory=dict)  # column key -> problem found while reading


@dataclass
class Table:
    format: str                                   # "xlsx" | "csv"
    columns: List[str]
    rows: List[DataRow]


def column_key(header) -> str:
    """'Device Code', 'device-code', ' DEVICE_CODE ' -> 'device_code'."""
    text = "" if header is None else str(header)
    return re.sub(r"[\s\-]+", "_", text.strip().lower()).strip("_")


def _number_text(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return repr(value)
    return str(value)


def _cell_text(value) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return value.isoformat()
    if isinstance(value, (int, float)):
        return _number_text(value)
    text = str(value).strip()
    return text or None


def _build(fmt: str, header: List, body, max_rows: int) -> Table:
    columns = [column_key(h) for h in header]
    while columns and not columns[-1]:
        columns.pop()  # trailing empty header cells
    if not any(columns):
        raise TabularError("The first row must contain the column names.")
    if len(columns) > MAX_COLUMNS:
        raise TabularError(f"The file has more than {MAX_COLUMNS} columns.")
    if any(not c for c in columns):
        raise TabularError("Every column needs a name in the first row.")
    duplicates = sorted({c for c in columns if columns.count(c) > 1})
    if duplicates:
        raise TabularError(f"Column names appear more than once: {', '.join(duplicates)}.")

    rows: List[DataRow] = []
    for number, cells in body:
        values: Dict[str, Optional[str]] = {}
        issues: Dict[str, str] = {}
        extra = cells[len(columns):]
        for i, key in enumerate(columns):
            cell = cells[i] if i < len(cells) else None
            if isinstance(cell, _Formula):
                values[key], issues[key] = None, FORMULA_MESSAGE
                continue
            text = _cell_text(cell)
            if text is not None and len(text) > MAX_CELL_CHARS:
                values[key], issues[key] = None, f"The value is longer than {MAX_CELL_CHARS} characters."
                continue
            values[key] = text
        if all(v is None for v in values.values()) and not issues and all(_cell_text(c) is None for c in extra
                                                                           if not isinstance(c, _Formula)):
            continue  # an empty line
        if any(_cell_text(c) is not None or isinstance(c, _Formula) for c in extra):
            issues["_row"] = "The row has values in columns without a name."
        rows.append(DataRow(number, values, issues))
        if len(rows) > max_rows:
            raise TabularError(f"The file has more than {max_rows} data rows; split it into smaller files.")
    if not rows:
        raise TabularError("The file has no data rows.")
    return Table(fmt, columns, rows)


class _Formula:
    """Marker for a formula cell (its text is never used)."""


_FORMULA = _Formula()


# ---- .xlsx ------------------------------------------------------------------------------------------
def _check_zip(content: bytes) -> None:
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile:
        raise TabularError("The file is not a valid Excel workbook.") from None
    with archive:
        entries = archive.infolist()
        if len(entries) > MAX_ZIP_ENTRIES:
            raise TabularError("The workbook has too many parts.")
        total = 0
        for e in entries:
            if e.flag_bits & 0x1:
                raise TabularError("Encrypted workbooks are not accepted; remove the password and upload again.")
            total += e.file_size
            if e.compress_size and e.file_size / e.compress_size > MAX_COMPRESSION_RATIO and e.file_size > 1024 * 1024:
                raise TabularError("The workbook is compressed suspiciously well; it is refused.")
        if total > MAX_UNCOMPRESSED_BYTES:
            raise TabularError("The workbook is too large once uncompressed.")
        names = {e.filename for e in entries}
        if "xl/workbook.xml" not in names:
            raise TabularError("The file is not an Excel workbook (.xlsx).", unsupported=True)
        if "xl/vbaProject.bin" in names:
            raise TabularError("Macro-enabled workbooks are not accepted; save it as .xlsx.", unsupported=True)


def _read_xlsx(content: bytes, max_rows: int) -> Table:
    _check_zip(content)
    import openpyxl  # imported here: only uploads need it
    from openpyxl.xml import DEFUSEDXML

    if not DEFUSEDXML:  # pragma: no cover - defusedxml is a pinned dependency
        raise RuntimeError("defusedxml must be installed to read uploaded workbooks safely")
    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=False, keep_links=False)
    except Exception:
        raise TabularError("The file is not a valid Excel workbook.") from None
    try:
        sheets = wb.worksheets
        if not sheets:
            raise TabularError("The workbook has no worksheet.")
        ws = sheets[0]

        def cells(row):
            return [_FORMULA if getattr(c, "data_type", None) == "f" else getattr(c, "value", None) for c in row]

        # Never wider than one column past the limit: a sheet that claims 16 384 columns stays cheap.
        it = ws.iter_rows(max_col=MAX_COLUMNS + 1)
        header = None
        for row in it:
            header = cells(row)
            break
        if header is None:
            raise TabularError("The file has no data rows.")
        if any(isinstance(h, _Formula) for h in header):
            raise TabularError("Column names must be typed, not formulas.")

        def body():
            seen = 0
            for number, row in enumerate(it, start=2):
                values = cells(row)
                seen += 1
                # Blank rows count too, so a sheet with a million formatted-but-empty rows stops early.
                if seen > max_rows * 4 + 1000:
                    raise TabularError(f"The file has more than {max_rows} data rows; split it into smaller files.")
                yield number, values

        return _build("xlsx", header, body(), max_rows)
    except TabularError:
        raise
    except Exception:
        raise TabularError("The file is not a valid Excel workbook.") from None
    finally:
        wb.close()


# ---- CSV ---------------------------------------------------------------------------------------------
def _read_csv(content: bytes, max_rows: int) -> Table:
    if b"\x00" in content:
        raise TabularError("The file is not a text (CSV) file or an Excel workbook.", unsupported=True)
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise TabularError("CSV files must be saved as UTF-8 (in Excel: \"CSV UTF-8\").") from None
    first = text.split("\n", 1)[0]
    delimiter = max(",;\t", key=first.count)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        header = next(reader, None)
        if header is None:
            raise TabularError("The file has no data rows.")

        def body():
            for number, row in enumerate(reader, start=2):  # record number, as a spreadsheet shows it
                yield number, row

        table = _build("csv", header, body(), max_rows)
    except csv.Error:
        raise TabularError("The CSV file is malformed (check the quotes).") from None
    return table


def read_table(content: bytes, max_rows: int) -> Table:
    if not content:
        raise TabularError("The file is empty.")
    if content.startswith(_XLSX_MAGIC):
        return _read_xlsx(content, max_rows)
    if content.startswith(_OLE_MAGIC):
        raise TabularError("Old Excel files (.xls) and password-protected workbooks are not accepted; "
                           "save the file as .xlsx or CSV UTF-8.", unsupported=True)
    return _read_csv(content, max_rows)
