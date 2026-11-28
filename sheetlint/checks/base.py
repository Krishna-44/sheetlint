"""Check framework.

A check is a pure function from a workbook to findings. Nothing evaluates a
formula and nothing touches the network, so the same file always produces the
same report.

Spreadsheets are full of legitimate exceptions — a total row that sums
differently, a hand-entered opening balance — so a check that fires on every
irregularity is a check nobody reads. Every check here either requires a clear
majority before calling something an outlier, or reports at reduced confidence
and says why.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Iterator

from ..models import Book, Cell, Finding, Severity

_REGISTRY: list[type["Check"]] = []


def register(cls: type["Check"]) -> type["Check"]:
    _REGISTRY.append(cls)
    return cls


def all_checks() -> list["Check"]:
    return [c() for c in _REGISTRY]


class Context:
    """Everything a check may see."""

    def __init__(self, book: Book, *, has_cached_values: bool = False) -> None:
        self.book = book
        self.has_cached_values = has_cached_values

    def finding(self, *, check: str, title: str, explanation: str,
                severity: Severity, sheet: str, **kw: Any) -> Finding:
        return Finding(check=check, title=title, explanation=explanation,
                       severity=severity, sheet=sheet, **kw)


class Check(ABC):
    id: str = "check"
    title: str = ""
    #: True when the check reads values Excel calculated, which a
    #: script-generated file will not have.
    needs_values: bool = False

    def applicable(self, ctx: Context) -> bool:
        if self.needs_values and not ctx.has_cached_values:
            return False
        return bool(ctx.book.sheets)

    def skip_reason(self, ctx: Context) -> str:
        if self.needs_values and not ctx.has_cached_values:
            return (f"{self.id}: the file carries no calculated values, so there "
                    f"is nothing to inspect. Open and save it in Excel first.")
        return f"{self.id}: nothing to check"

    @abstractmethod
    def run(self, ctx: Context) -> Iterator[Finding]:
        ...


# --------------------------------------------------------------------------- #
# finding runs of related cells
# --------------------------------------------------------------------------- #

def vertical_runs(sheet, min_length: int = 4) -> Iterator[tuple[int, list[Cell]]]:
    """Yield (column, cells) for unbroken vertical stretches of filled cells.

    A run is the unit of comparison: formulas copied down a column should all
    say the same thing, and a break in the run usually means a new block with
    its own rules.
    """
    for col in range(1, sheet.max_col + 1):
        run: list[Cell] = []
        for row in range(1, sheet.max_row + 1):
            cell = sheet.at(col, row)
            if cell is None or cell.is_blank:
                if len(run) >= min_length:
                    yield col, run
                run = []
            else:
                run.append(cell)
        if len(run) >= min_length:
            yield col, run


def horizontal_runs(sheet, min_length: int = 4) -> Iterator[tuple[int, list[Cell]]]:
    for row in range(1, sheet.max_row + 1):
        run: list[Cell] = []
        for col in range(1, sheet.max_col + 1):
            cell = sheet.at(col, row)
            if cell is None or cell.is_blank:
                if len(run) >= min_length:
                    yield row, run
                run = []
            else:
                run.append(cell)
        if len(run) >= min_length:
            yield row, run


def dominant_shape(cells: list[Cell]) -> tuple[str, int, int] | None:
    """The most common formula shape in a run, with its count and the total.

    Returns ``None`` unless formulas are the clear majority — a run that is
    mostly typed-in data has no expected shape to deviate from.
    """
    shapes: dict[str, int] = {}
    formulas = [c for c in cells if c.is_formula]
    if len(formulas) < 3 or len(formulas) * 2 < len(cells):
        return None
    for c in formulas:
        shapes[c.shape] = shapes.get(c.shape, 0) + 1
    shape, count = max(shapes.items(), key=lambda kv: kv[1])
    return shape, count, len(formulas)
