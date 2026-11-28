"""Domain model for a workbook under audit."""

from __future__ import annotations

from enum import Enum
from typing import Any, Iterator

from pydantic import BaseModel, ConfigDict, Field

from .formula import Parsed, index_to_column


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class Cell(Base):
    """One cell, with its formula kept separate from its cached value."""

    sheet: str
    col: int
    row: int
    #: The formula as written, including the leading ``=``.
    formula: str | None = None
    #: The value Excel last calculated, where the file carries one.
    value: Any = None
    parsed: Parsed | None = None
    row_hidden: bool = False
    col_hidden: bool = False

    @property
    def a1(self) -> str:
        return f"{index_to_column(self.col)}{self.row}"

    @property
    def ref(self) -> str:
        return f"{self.sheet}!{self.a1}"

    @property
    def is_formula(self) -> bool:
        return self.formula is not None

    @property
    def is_blank(self) -> bool:
        return self.formula is None and (
            self.value is None or (isinstance(self.value, str) and not self.value.strip())
        )

    @property
    def is_number(self) -> bool:
        return isinstance(self.value, (int, float)) and not isinstance(self.value, bool)

    @property
    def shape(self) -> str:
        return self.parsed.shape if self.parsed else ""


class Sheet(Base):
    name: str
    cells: dict[tuple[int, int], Cell] = Field(default_factory=dict)
    max_col: int = 0
    max_row: int = 0
    hidden: bool = False

    def at(self, col: int, row: int) -> Cell | None:
        return self.cells.get((col, row))

    def column(self, col: int) -> list[Cell]:
        return [self.cells[(col, r)] for r in range(1, self.max_row + 1)
                if (col, r) in self.cells]

    def row_cells(self, row: int) -> list[Cell]:
        return [self.cells[(c, row)] for c in range(1, self.max_col + 1)
                if (c, row) in self.cells]

    def formulas(self) -> Iterator[Cell]:
        for cell in self.cells.values():
            if cell.is_formula:
                yield cell


class Book(Base):
    path: str
    sheets: list[Sheet] = Field(default_factory=list)

    def sheet(self, name: str) -> Sheet | None:
        return next((s for s in self.sheets if s.name == name), None)

    def all_cells(self) -> Iterator[Cell]:
        for s in self.sheets:
            yield from s.cells.values()

    def all_formulas(self) -> Iterator[Cell]:
        for s in self.sheets:
            yield from s.formulas()

    @property
    def formula_count(self) -> int:
        return sum(1 for _ in self.all_formulas())

    @property
    def cell_count(self) -> int:
        return sum(len(s.cells) for s in self.sheets)


class Severity(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"

    @property
    def rank(self) -> int:
        return ["high", "medium", "low"].index(self.value)


class Finding(Base):
    check: str
    title: str
    severity: Severity
    explanation: str
    fix: str = ""
    sheet: str
    cells: list[str] = Field(default_factory=list)
    #: How sure the check is. Spreadsheets are full of legitimate exceptions,
    #: so anything inferred from layout rather than stated is marked down.
    confidence: float = 1.0
    evidence: dict[str, Any] = Field(default_factory=dict)

    @property
    def where(self) -> str:
        if not self.cells:
            return self.sheet
        shown = ", ".join(self.cells[:4])
        more = f" +{len(self.cells) - 4}" if len(self.cells) > 4 else ""
        return f"{self.sheet}!{shown}{more}"

    def sort_key(self) -> tuple[int, float, str]:
        return (self.severity.rank, -self.confidence, self.sheet)


class Report(Base):
    path: str
    sheets_examined: int = 0
    cells_examined: int = 0
    formulas_examined: int = 0
    checks_run: list[str] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)

    def sorted_findings(self) -> list[Finding]:
        return sorted(self.findings, key=lambda f: f.sort_key())

    def of_severity(self, s: Severity) -> list[Finding]:
        return [f for f in self.findings if f.severity is s]

    @property
    def high(self) -> int:
        return len(self.of_severity(Severity.HIGH))

    @property
    def clean(self) -> bool:
        return not self.findings
