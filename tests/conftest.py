"""Fixtures.

Checks are tested against Books built in memory rather than files on disk:
a test should say what the sheet contains, not hide it inside a binary.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook

from sheetlint.formula import column_to_index, parse
from sheetlint.models import Book, Cell, Sheet


def cell(ref: str, content, *, sheet: str = "Sheet1",
         row_hidden: bool = False) -> Cell:
    """Build one cell from an A1 reference and a value or formula."""
    letters = "".join(ch for ch in ref if ch.isalpha())
    row = int("".join(ch for ch in ref if ch.isdigit()))
    col = column_to_index(letters)
    is_formula = isinstance(content, str) and content.startswith("=")
    return Cell(
        sheet=sheet, col=col, row=row,
        formula=content if is_formula else None,
        value=None if is_formula else content,
        parsed=parse(content, at_col=col, at_row=row) if is_formula else None,
        row_hidden=row_hidden,
    )


def sheet(name: str = "Sheet1", **cells) -> Sheet:
    """``sheet(A1=1, A2="=A1*2")`` — keyword names are A1 references."""
    s = Sheet(name=name)
    for ref, content in cells.items():
        c = cell(ref, content, sheet=name)
        s.cells[(c.col, c.row)] = c
    s.max_col = max((c.col for c in s.cells.values()), default=0)
    s.max_row = max((c.row for c in s.cells.values()), default=0)
    return s


def column(name: str, letter: str, values: list, start: int = 1) -> Sheet:
    """A single column of values or formulas, starting at ``start``."""
    return sheet(name, **{f"{letter}{start + i}": v for i, v in enumerate(values)})


def book(*sheets: Sheet) -> Book:
    return Book(path="test.xlsx", sheets=list(sheets))


def hide_rows(s: Sheet, *rows: int) -> Sheet:
    for (col, row), c in s.cells.items():
        if row in rows:
            s.cells[(col, row)] = c.model_copy(update={"row_hidden": True})
    return s


@pytest.fixture
def sample_path() -> Path:
    return Path(__file__).resolve().parent.parent / "samples" / "quarterly-margin.xlsx"


@pytest.fixture
def tmp_xlsx(tmp_path):
    """Write a workbook to disk. ``build(**{"A1": 1})`` or pass sheets."""
    def build(sheets: dict[str, dict] | None = None, **cells):
        wb = Workbook()
        data = sheets or {"Sheet1": cells}
        first = True
        for name, content in data.items():
            ws = wb.active if first else wb.create_sheet(name)
            ws.title = name
            first = False
            for ref, value in content.items():
                ws[ref] = value
        path = tmp_path / "book.xlsx"
        wb.save(path)
        return path
    return build
