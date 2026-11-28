"""Loading an .xlsx file into the model.

The workbook is read twice: once keeping formulas as written, once for the
values Excel last calculated. Both matter. A formula tells you what was
*meant*; a cached value tells you what Excel actually got, which is the only
way to see an error that has already happened.

A file produced by a script rather than by Excel carries no cached values. That
is not an error, but it does mean the value-based checks have nothing to look
at, so they are reported as skipped rather than passing.
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string

from .formula import parse
from .models import Book, Cell, Sheet


class LoadError(ValueError):
    """A workbook that could not be read, with the reason."""


def load(path: str | Path) -> tuple[Book, bool]:
    """Read a workbook. Returns the book and whether cached values were found."""
    path = Path(path)
    if not path.exists():
        raise LoadError(f"not found: {path}")
    if path.suffix.lower() not in (".xlsx", ".xlsm"):
        raise LoadError(
            f"{path.name}: only .xlsx and .xlsm can be read. The older .xls "
            f"format stores formulas differently; re-save it as .xlsx first."
        )

    try:
        wb_f = load_workbook(path, data_only=False)
        wb_v = load_workbook(path, data_only=True)
    except Exception as exc:
        raise LoadError(f"{path.name}: could not be opened — {exc}") from exc

    book = Book(path=str(path))
    saw_value = False

    for ws in wb_f.worksheets:
        vs = wb_v[ws.title]
        sheet = Sheet(
            name=ws.title,
            max_col=ws.max_column or 0,
            max_row=ws.max_row or 0,
            hidden=ws.sheet_state != "visible",
        )
        hidden_rows = {r for r, d in ws.row_dimensions.items() if d.hidden}
        hidden_cols = {
            column_index_from_string(c)
            for c, d in ws.column_dimensions.items() if d.hidden
        }

        for row in ws.iter_rows():
            for c in row:
                raw = c.value
                cached = vs.cell(row=c.row, column=c.column).value
                is_formula = isinstance(raw, str) and raw.startswith("=")
                if raw is None and cached is None:
                    continue
                # Only a *formula* carrying a cached result tells us Excel has
                # calculated this file. Typed values are always there.
                if is_formula and cached is not None:
                    saw_value = True

                cell = Cell(
                    sheet=ws.title, col=c.column, row=c.row,
                    formula=raw if is_formula else None,
                    value=cached if is_formula else raw,
                    parsed=parse(raw, at_col=c.column, at_row=c.row)
                    if is_formula else None,
                    row_hidden=c.row in hidden_rows,
                    col_hidden=c.column in hidden_cols,
                )
                sheet.cells[(c.column, c.row)] = cell

        book.sheets.append(sheet)

    if not book.sheets:
        raise LoadError(f"{path.name}: no worksheets found")
    return book, saw_value
