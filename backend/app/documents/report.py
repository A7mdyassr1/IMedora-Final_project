"""A report as neutral blocks, and its two printed forms: PDF and Excel. Both are made from the SAME blocks, so their
figures cannot differ. Cells hold real values (int, Decimal, date, naive local datetime, str); the form decides how
they look. Blocks are filled by app/services/report_service.py.
"""
import io
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, List, Optional, Sequence, Tuple, Union

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.documents.layout import Brand, Document, clean, render, short_date, short_time


@dataclass
class Facts:
    title: str
    items: Sequence[Tuple[str, Any]]


@dataclass
class Tiles:
    items: Sequence[Tuple[str, Any]]


@dataclass
class Paragraph:
    title: str
    text: str


@dataclass
class Table:
    title: str
    headings: Sequence[str]
    rows: List[Sequence[Any]]
    widths: Sequence[float]
    numbers: Sequence[int] = ()
    total: Optional[Sequence[Any]] = None
    note: Optional[str] = None


Block = Union[Facts, Tiles, Paragraph, Table]


@dataclass
class Report:
    title: str
    blocks: List[Block]
    start: Brand
    end: Optional[Brand] = None
    subtitle: str = ""
    period: Optional[str] = None
    filters: Optional[List[Tuple[str, str]]] = None  # None = this report has no filters to show
    signatures: Optional[List[Tuple[str, List[Tuple[str, Any]]]]] = None  # None = prepared by / approved by
    landscape: bool = False
    # filled when the report is issued
    language: str = "ar"
    number: str = ""
    created_by: str = ""
    created_at: Optional[datetime] = None

    def say(self, ar: str, en: str) -> str:
        return ar if self.language == "ar" else en

    @property
    def row_count(self) -> int:
        return sum(len(b.rows) for b in self.blocks if isinstance(b, Table))

    def meta(self) -> List[Tuple[str, Any]]:
        items: List[Tuple[str, Any]] = [
            (self.say("رقم التقرير", "Report number"), self.number), (self.say("وقت الإصدار", "Issued at"), self.created_at),
            (self.say("أصدره", "Issued by"), self.created_by)]
        if self.period:
            items.append((self.say("الفترة", "Period"), self.period))
        return items


def shown(value: Any) -> str:
    if isinstance(value, datetime):
        return short_time(value)
    if isinstance(value, date):
        return short_date(value)
    if isinstance(value, Decimal):
        return f"{value:,.2f}"
    if isinstance(value, bool):
        return "✓" if value else "—"
    if isinstance(value, int):
        return f"{value:,}"
    return clean(value)


def report_pdf(r: Report) -> bytes:
    def build(pages: Optional[int]) -> Document:
        doc = Document(language=r.language, title=r.title, subtitle=r.subtitle, number=r.number, start=r.start, end=r.end,
                       landscape=r.landscape, pages=pages)
        doc.facts([(k, shown(v)) for k, v in r.meta()])
        if r.filters is not None:
            doc.paragraph(r.say("الفلاتر المستخدمة: ", "Filters used: ") + 
                          (r.say("، ", "; ").join(f"{k}: {v}" for k, v in r.filters) or r.say("بدون", "none")),
                          9, color=(90, 104, 116))
        for block in r.blocks:
            if isinstance(block, Tiles):
                doc.tiles([(k, shown(v)) for k, v in block.items])
            elif isinstance(block, Facts):
                doc.heading(block.title)
                doc.facts([(k, shown(v)) for k, v in block.items])
            elif isinstance(block, Paragraph):
                doc.heading(block.title)
                doc.paragraph(block.text, 10)
            else:
                doc.heading(block.title)
                if not block.rows:
                    doc.empty()
                    continue
                doc.table(block.headings, [[shown(v) for v in row] for row in block.rows], block.widths, numbers=block.numbers,
                          total=None if block.total is None else ["" if v is None else shown(v) for v in block.total])
                if block.note:
                    doc.paragraph(block.note, 8.5, color=(90, 104, 116))
        signature, day = r.say("التوقيع", "Signature"), r.say("التاريخ", "Date")
        boxes = r.signatures if r.signatures is not None else [
            (r.say("أعدّه", "Prepared by"), [(r.say("الاسم", "Name"), r.created_by)]), (r.say("اعتمده", "Approved by"), [])]
        if boxes:
            doc.signatures([(heading, facts, ([] if facts else [r.say("الاسم", "Name")]) + [signature, day]) for heading, facts in boxes],
                           height=42)
        return doc
    return render(build)


def report_xlsx(r: Report) -> bytes:
    """One sheet per table (or one sheet when there is none). Text is always written as text: a value that begins with
    "=" can never become a formula."""
    book = Workbook(write_only=True)
    bold, head = Font(bold=True), PatternFill("solid", fgColor="E8F8F6")
    tables = [b for b in r.blocks if isinstance(b, Table)]
    details = [b for b in r.blocks if not isinstance(b, Table)]
    titles: set = set()

    def cell(sheet, value: Any, strong: bool = False, fill: bool = False) -> WriteOnlyCell:
        c = WriteOnlyCell(sheet)
        if isinstance(value, (int, Decimal, date, datetime)) and not isinstance(value, bool):
            c.value = value
            c.number_format = ("yyyy/mm/dd hh:mm" if isinstance(value, datetime) else "yyyy/mm/dd" if isinstance(value, date)
                               else "#,##0.00" if isinstance(value, Decimal) else "#,##0")
        elif value is not None and value != "":
            c.value = shown(value)[:32000]
            c.data_type = "s"
        if strong:
            c.font = bold
        if fill:
            c.fill = head
        c.alignment = Alignment(vertical="top", wrap_text=isinstance(value, str) and len(value) > 40)
        return c

    for index, table in enumerate(tables or [None]):
        name = "".join(ch for ch in (table.title if table else r.title) if ch not in r"[]:*?/\'")[:28].strip() or "Report"
        while name in titles:
            name = f"{name[:26]} {index + 1}"
        titles.add(name)
        sheet = book.create_sheet(name)
        sheet.sheet_view.rightToLeft = r.language == "ar"
        for i, width in enumerate(table.widths if table else [30, 60], 1):
            sheet.column_dimensions[get_column_letter(i)].width = max(14.0, min(60.0, width * 1.3))
        top: List[list] = [[cell(sheet, r.start.name, True)], [cell(sheet, r.title, True)]]
        if r.subtitle:
            top.append([cell(sheet, r.subtitle)])
        top += [[cell(sheet, k, True), cell(sheet, v)] for k, v in r.meta()]
        top += [[cell(sheet, k, True), cell(sheet, v)] for k, v in r.filters or []]
        if index == 0:
            for block in details:
                items = [(block.title, block.text)] if isinstance(block, Paragraph) else block.items
                top += [[], *([cell(sheet, k, True), cell(sheet, v)] for k, v in items)]
        top.append([])
        if table:
            sheet.freeze_panes = f"A{len(top) + 2}"
            if table.rows:
                sheet.auto_filter.ref = f"A{len(top) + 1}:{get_column_letter(len(table.headings))}{len(top) + 1 + len(table.rows)}"
        for row in top:
            sheet.append(row)
        if table:
            sheet.append([cell(sheet, h, True, True) for h in table.headings])
            for row in table.rows:
                sheet.append([cell(sheet, v) for v in row])
            if not table.rows:
                sheet.append([cell(sheet, r.say("لا توجد بيانات", "No data"))])
            if table.total is not None:
                sheet.append([cell(sheet, v, True) for v in table.total])
            if table.note:
                sheet.append([cell(sheet, table.note)])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
