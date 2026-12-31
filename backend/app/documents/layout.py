"""The shared layout of every printed document, in Arabic (right to left) and English.

fpdf2 (pure Python) with uharfbuzz for joined Arabic letters and the Unicode bidirectional algorithm, so the same
code runs on Windows and in the Linux image without system packages. Cairo (SIL Open Font License, fonts/OFL.txt)
is bundled and embedded: nothing is downloaded and nothing depends on installed fonts.

- `render(build)` draws twice: the first pass only counts the pages for "page x of y".
- Every measure is given from the START side; `Document` mirrors it for Arabic.
- Direction is chosen per paragraph: a phone number or a code stays left to right inside an Arabic page.
- Dates and numbers use the digits 0-9 in both languages, so a printed figure can be compared with the screen
  or a spreadsheet without conversion.
- A picture that is missing or cannot be read never stops a document: the name is printed instead.
"""
import io
import logging
import re
from datetime import date, datetime
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple, Union

from fpdf import FPDF
from fpdf.enums import TableBordersLayout, VAlign
from fpdf.fonts import FontFace

logger = logging.getLogger(__name__)
# Font subsetting reports every table it drops: not useful in the API's log.
logging.getLogger("fontTools").setLevel(logging.WARNING)

FONTS = Path(__file__).parent / "fonts"
TEAL, NAVY, GREY, LINE, SOFT = (17, 125, 100), (23, 59, 80), (90, 104, 116), (205, 214, 219), (232, 248, 246)
AMBER_FILL, AMBER_TEXT = (255, 248, 230), (120, 70, 10)
MAX_CELL = 500  # characters of one table cell; a longer text is cut with "…" (a row must fit on a page)
MONTHS_AR = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")
MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
_ARABIC = re.compile(r"[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]")
_LATIN = re.compile(r"[A-Za-z\u00c0-\u024f]")
_UNPRINTABLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")

Text = Union[str, int, None]


def long_date(value: Optional[date], language: str) -> str:
    if value is None:
        return "—"
    return f"{value.day} {(MONTHS_AR if language == 'ar' else MONTHS_EN)[value.month - 1]} {value.year}"


def short_date(value: Optional[date]) -> str:
    """yyyy/mm/dd: slashes keep their order inside Arabic text, dashes do not."""
    return value.strftime("%Y/%m/%d") if value else "—"


def short_time(value: Optional[datetime]) -> str:
    return value.strftime("%Y/%m/%d %H:%M") if value else "—"


def clean(value: Text) -> str:
    return "—" if value is None or value == "" else _UNPRINTABLE.sub("", str(value).replace("\r\n", "\n").replace("\t", " "))


class Brand:
    """One side of the letterhead: a name and, when there is one, its logo."""

    def __init__(self, name: str, logo: Optional[bytes] = None):
        self.name, self.logo = name, logo


class Document(FPDF):
    def __init__(self, *, language: str, title: str, number: str, start: Brand, end: Optional[Brand] = None,
                 subtitle: str = "", watermark: Optional[str] = None, landscape: bool = False, pages: Optional[int] = None):
        super().__init__(orientation="L" if landscape else "P", format="A4")
        self.language, self.ar, self.pages_total = language, language == "ar", pages
        self.title_text, self.number, self.watermark = title, number, watermark
        self.set_margins(14, 14, 14)
        self.set_auto_page_break(True, margin=18)
        self.add_font("Cairo", "", FONTS / "Cairo-Regular.ttf")
        self.add_font("Cairo", "B", FONTS / "Cairo-Bold.ttf")
        self.c_margin = 0
        self.set_lang("ar" if self.ar else "en")
        self.set_title(title)
        self.set_creator("IMedora")
        self.set_text_shaping(True)
        self.font()
        self.add_page()
        self._letterhead(start, end, subtitle)

    # ---- small helpers ------------------------------------------------------------------------------------
    def say(self, ar: str, en: str) -> str:
        return ar if self.ar else en

    def font(self, size: float = 9.5, bold: bool = False, color: Tuple[int, int, int] = (30, 41, 51)) -> None:
        self.set_font("Cairo", "B" if bold else "", size)
        self.set_text_color(*color)

    @property
    def side(self) -> str:
        return "R" if self.ar else "L"

    @property
    def other(self) -> str:
        return "L" if self.ar else "R"

    def x_at(self, offset: float, width: float) -> float:
        """Left edge of a box that begins `offset` after the start side of the page."""
        return self.w - self.r_margin - offset - width if self.ar else self.l_margin + offset

    def write_box(self, text: Text, offset: float, width: float, height: float = 5.2, align: Optional[str] = None,
                  direction: Optional[str] = None, max_lines: Optional[int] = None) -> None:
        """One paragraph inside a box; the next line starts below it."""
        value = clean(text)
        if direction is None:
            direction = self.direction_of(value)
        self.set_text_shaping(True, direction=direction)
        if max_lines:
            lines = self.multi_cell(width, height, value, align=align or self.side, dry_run=True, output="LINES")
            if len(lines) > max_lines:
                value = " ".join(lines[:max_lines]).rstrip() + "…"
        self.set_x(self.x_at(offset, width))
        self.multi_cell(width, height, value, align=align or self.side, new_x="LEFT", new_y="NEXT")
        self.set_text_shaping(True)

    def direction_of(self, value: str) -> str:
        """Arabic page: right to left as soon as there is an Arabic letter. English page: decided by the first letter."""
        if self.ar:
            return "rtl" if _ARABIC.search(value) else "ltr"
        arabic, latin = _ARABIC.search(value), _LATIN.search(value)
        return "rtl" if arabic and (latin is None or arabic.start() < latin.start()) else "ltr"

    def room(self, height: float) -> None:
        """A new page unless `height` still fits."""
        if self.get_y() + height > self.page_break_trigger:
            self.add_page()

    # ---- repeated on every page -----------------------------------------------------------------------------
    def header(self) -> None:
        if self.watermark:
            self.font(92, True, (238, 241, 243))
            with self.rotation(38 if self.h > self.w else 25, self.w / 2, self.h / 2):
                # Not text(): that one does not reorder Arabic letters.
                self.set_xy(self.l_margin, self.h / 2 - 22)
                self.cell(self.epw, 44, self.watermark, align="C")
        if self.page_no() > 1:
            self.set_y(9)
            self.font(8, False, GREY)
            self.write_box(f"{self.title_text} · {self.number}", 0, self.epw, max_lines=1)
            self.set_draw_color(*LINE)
            self.line(self.l_margin, 15.5, self.w - self.r_margin, 15.5)
            self.set_y(20)
        self.font()

    def footer(self) -> None:
        self.set_y(-13)
        self.set_draw_color(*LINE)
        self.line(self.l_margin, self.h - 14, self.w - self.r_margin, self.h - 14)
        self.font(8, False, GREY)
        y = self.get_y()
        self.write_box(self.number, 0, self.epw / 2)
        self.set_y(y)
        total = self.pages_total or self.page_no()
        self.write_box(self.say(f"صفحة {self.page_no()} من {total}", f"Page {self.page_no()} of {total}"),
                       self.epw / 2, self.epw / 2, align=self.other)

    # ---- the first page ----------------------------------------------------------------------------------------
    def _brand(self, brand: Brand, offset: float, width: float, align: str) -> None:
        top, box = self.t_margin, (34.0, 17.0)
        if brand.logo:
            try:
                x = self.x_at(offset, width) + (width - box[0] if align == "R" else 0)
                info = self.image(io.BytesIO(brand.logo), x=x, y=top, w=box[0], h=box[1], keep_aspect_ratio=True)
                del info
                self.set_y(top + box[1] + 1)
                self.font(9.5, True, NAVY)
                self.write_box(brand.name, offset, width, 4.8, align, max_lines=2)
                return
            except Exception:
                logger.warning("Logo could not be drawn; the name is printed instead")
        self.set_y(top + 4)
        self.font(13, True, NAVY)
        self.write_box(brand.name, offset, width, 6.4, align, max_lines=3)

    def _letterhead(self, start: Brand, end: Optional[Brand], subtitle: str) -> None:
        width = self.epw / 2 - 6
        self._brand(start, 0, width if end else self.epw, self.side)
        bottom = self.get_y()
        if end:
            self._brand(end, self.epw - width, width, self.other)
        self.set_y(max(bottom, self.get_y(), self.t_margin + 22) + 2)
        self.set_draw_color(*TEAL)
        self.set_line_width(0.6)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.set_line_width(0.2)
        self.ln(5)
        self.font(17, True, NAVY)
        self.write_box(self.title_text, 0, self.epw, 8.5, "C")
        if subtitle:
            self.font(10.5, False, GREY)
            self.write_box(subtitle, 0, self.epw, 6, "C")
        self.ln(3)

    # ---- content --------------------------------------------------------------------------------------------------
    def heading(self, text: str, keep: float = 16) -> None:
        self.ln(2.5)
        self.room(8 + keep)
        self.font(11.5, True, TEAL)
        self.write_box(text, 0, self.epw, 7)
        self.ln(0.8)
        self.font()

    def paragraph(self, text: Text, size: float = 9.5, bold: bool = False, color=(30, 41, 51)) -> None:
        self.font(size, bold, color)
        for part in clean(text).split("\n"):
            if part.strip():
                self.write_box(part, 0, self.epw, size * 0.62)
        self.ln(1)

    def notice(self, title: str, lines: Sequence[str]) -> None:
        text = "\n".join([title, *(f"• {line}" for line in lines)])
        self.room(8 + 5.2 * (len(lines) + 1))
        self.font(9, False, AMBER_TEXT)
        self.set_text_shaping(True, direction="rtl" if self.ar else "ltr")
        self.set_x(self.l_margin)
        self.c_margin = 3
        with self.local_context(fill_color=AMBER_FILL):
            self.multi_cell(self.epw, 5.4, text, align=self.side, fill=True, padding=(2, 0), new_x="LEFT", new_y="NEXT")
        self.c_margin = 0
        self.set_text_shaping(True)
        self.ln(2)

    def facts(self, items: Sequence[Tuple[str, Text]], columns: int = 2, label_width: float = 34) -> None:
        """Label: value pairs, side by side."""
        gap = 6.0
        width = (self.epw - gap * (columns - 1)) / columns
        label_width = min(label_width, width * 0.45)
        for i in range(0, len(items), columns):
            row = items[i:i + columns]
            heights = []
            for _, value in row:
                self.font(9.5, True)
                heights.append(self.multi_cell(width - label_width, 5.4, clean(value), dry_run=True, output="HEIGHT"))
            self.room(min(max(heights), 60) + 2)
            top, bottom, page = self.get_y(), self.get_y(), self.page_no()
            for column, (label, value) in enumerate(row):
                offset = column * (width + gap)
                self.set_y(top)
                self.font(9, False, GREY)
                self.write_box(label, offset, label_width - 2, 5.4)
                after_label = self.get_y()
                self.set_y(top)
                self.font(9.5, True)
                self.write_box(value, offset + label_width, width - label_width, 5.4)
                bottom = max(bottom, after_label, self.get_y()) if self.page_no() == page else self.get_y()
            self.set_y(bottom + 1.2)
            self.set_draw_color(235, 239, 241)
            self.line(self.l_margin, self.get_y() - 0.6, self.w - self.r_margin, self.get_y() - 0.6)
        self.ln(1.5)
        self.font()

    def table(self, headings: Sequence[str], rows: Sequence[Sequence[Text]], widths: Sequence[float],  # type: ignore[override]
              total: Optional[Sequence[Text]] = None, size: float = 8.5, numbers: Sequence[int] = ()) -> None:
        """Headings are repeated on every page. `numbers`: columns lined up on the right in both languages, so decimals stand under each other."""
        order = range(len(headings))
        if self.ar:
            order = list(reversed(order))
        aligns = tuple({"R": "RIGHT", "L": "LEFT"}["R" if i in numbers else self.side] for i in order)

        def cells(row: Sequence[Text]) -> List[str]:
            out = []
            for i in order:
                value = clean(row[i])
                out.append(value if len(value) <= MAX_CELL else value[:MAX_CELL].rstrip() + "…")
            return out
        self.room(20)
        self.font(size)
        self.set_draw_color(*LINE)
        head = FontFace(family="Cairo", emphasis="BOLD", color=NAVY, fill_color=SOFT)
        self.set_x(self.l_margin)
        with super().table(width=self.epw, col_widths=tuple(widths[i] for i in order), text_align=aligns, line_height=size * 0.58,
                           borders_layout=TableBordersLayout.HORIZONTAL_LINES, headings_style=head, padding=(1.2, 1.5),
                           v_align=VAlign.T, gutter_width=0) as grid:
            grid.row(cells(headings))
            for row in rows:
                grid.row(cells(row))
            if total is not None:
                grid.row(cells(total), style=FontFace(emphasis="BOLD", fill_color=(244, 247, 248)))
        self.ln(3)
        self.font()

    def empty(self) -> None:
        self.font(10.5, True, GREY)
        self.ln(4)
        self.write_box(self.say("لا توجد بيانات", "No data"), 0, self.epw, 8, "C")
        self.ln(3)
        self.font()

    def tiles(self, items: Sequence[Tuple[str, Text]]) -> None:
        """Key figures in a row."""
        gap, height = 4.0, 17.0
        for start in range(0, len(items), 4):
            row = items[start:start + 4]
            columns = min(4, len(items))  # a shorter second row keeps the same width
            width = (self.epw - gap * (columns - 1)) / columns
            self.room(height + 3)
            top = self.get_y()
            for i, (label, value) in enumerate(row):
                offset = i * (width + gap)
                self.set_draw_color(*LINE)
                self.rect(self.x_at(offset, width), top, width, height, round_corners=True, corner_radius=2)
                self.set_y(top + 1.8)
                self.font(8, False, GREY)
                self.write_box(label, offset + 3, width - 6, 4.6, max_lines=1)
                self.font(13 if len(clean(value)) < 16 else 10.5, True, NAVY)
                self.write_box(value, offset + 3, width - 6, 7.5, max_lines=1)
            self.set_y(top + height + 3)
        self.font()

    def signatures(self, boxes: Sequence[Tuple[str, Sequence[Tuple[str, Text]], Sequence[str]]], height: float = 58) -> None:
        """Boxes side by side: (heading, known facts, lines to fill in by hand). Never split over two pages."""
        self.room(height + 4)
        gap = 8.0
        width = (self.epw - gap * (len(boxes) - 1)) / len(boxes)
        top = self.get_y() + 1
        for i, (heading, facts, blanks) in enumerate(boxes):
            offset = i * (width + gap)
            self.set_draw_color(*LINE)
            self.rect(self.x_at(offset, width), top, width, height, round_corners=True, corner_radius=2)
            self.set_y(top + 3)
            self.font(10.5, True, NAVY)
            self.write_box(heading, offset + 4, width - 8, 6, max_lines=2)
            for label, value in facts:
                self.font(9)
                self.write_box(f"{label}: {clean(value)}", offset + 4, width - 8, 5.2, max_lines=2)
            for label in blanks:
                self.ln(3.5)
                y = self.get_y()
                self.font(9, False, GREY)
                self.write_box(f"{label}:", offset + 4, width - 8, 5.2)
                start = self.get_string_width(label) + 7
                line = width - 8 - start
                x = self.x_at(offset + 4 + start, line)
                self.line(x, y + 4.6, x + line, y + 4.6)
        self.set_y(top + height + 3)
        self.font()


def render(build: Callable[[Optional[int]], Document]) -> bytes:
    """`build(pages)` draws the whole document; called once to count the pages, once for the result."""
    return bytes(build(build(None).page_no()).output())
