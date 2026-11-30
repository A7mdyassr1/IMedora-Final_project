"""Downloadable import templates (B12): the columns of each import type, ready to fill in.

.xlsx: the first sheet ("Import") has the column names in row 1 - the import reads only that sheet -
and a second sheet ("Columns") explains every column with an example. CSV: the column names only,
UTF-8 with a byte-order mark so Excel shows non-Latin text (e.g. Arabic names) correctly.
"""
import csv
import io

from app.services.imports import IMPORTERS, ImportKind

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def template(kind: ImportKind, fmt: str) -> tuple:
    """(content, media type, file name)."""
    importer = IMPORTERS[ImportKind(kind)]
    headers = [c.header for c in importer.columns]
    name = f"imedora-{importer.kind.replace('_', '-')}-template"
    if fmt == "csv":
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="\r\n").writerow(headers)
        return ("﻿" + buffer.getvalue()).encode("utf-8"), "text/csv; charset=utf-8", f"{name}.csv"

    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    sheet = wb.active
    sheet.title = "Import"
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"
    for i, column in enumerate(importer.columns, start=1):
        sheet.column_dimensions[cell_letter(i)].width = max(14, len(column.header) + 4)
        # Codes and text stay text in Excel (no "0012" -> 12, no dates from "3-4").
        if column.key not in ("installation_date", "warranty_expiry", "performed_at"):
            for row in range(2, 1002):
                sheet.cell(row=row, column=i).number_format = "@"

    help_sheet = wb.create_sheet("Columns")
    help_sheet.append(["Column", "Required column", "Description", "Example"])
    for cell in help_sheet[1]:
        cell.font = Font(bold=True)
    for column in importer.columns:
        help_sheet.append([column.header, "yes" if column.required else "no", column.description, column.example])
    help_sheet.column_dimensions["A"].width = 20
    help_sheet.column_dimensions["C"].width = 90
    help_sheet.column_dimensions["D"].width = 30
    help_sheet.append([])
    help_sheet.append(["Only the first sheet is imported. Empty cells never clear existing values. "
                       "Type values, not formulas."])

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), XLSX_MEDIA_TYPE, f"{name}.xlsx"


def cell_letter(index: int) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(index)
