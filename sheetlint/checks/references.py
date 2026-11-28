"""Checks about what formulas point at."""

from __future__ import annotations

from typing import Iterator

from ..formula import index_to_column
from ..models import Finding, Severity
from .base import Check, Context, register

#: Functions whose first argument is a range being aggregated. A range that
#: stops short in one of these is the classic "forgot the last row" error.
AGGREGATES = {"SUM", "AVERAGE", "COUNT", "COUNTA", "MAX", "MIN", "MEDIAN",
              "PRODUCT", "STDEV", "STDEVP", "VAR", "SUBTOTAL", "SUMPRODUCT"}


@register
class BrokenReference(Check):
    """``#REF!`` inside a formula — a row or column it needed was deleted."""

    id = "broken_reference"
    title = "A formula points at something that no longer exists"

    def run(self, ctx: Context) -> Iterator[Finding]:
        for cell in ctx.book.all_formulas():
            if "#REF!" not in (cell.formula or "").upper():
                continue
            yield ctx.finding(
                check=self.id,
                title=f"{cell.a1} contains #REF!",
                severity=Severity.HIGH,
                explanation=(
                    f"{cell.a1} reads {cell.formula}. Excel writes #REF! into a "
                    f"formula when the cells it referred to are deleted, so this "
                    f"calculation has been broken since whenever that happened — "
                    f"and anything downstream of it is wrong too."
                ),
                fix="Work out what the formula was meant to reference and repoint "
                    "it. Check what depends on this cell before trusting any "
                    "total that includes it.",
                sheet=cell.sheet,
                cells=[cell.a1],
                evidence={"formula": cell.formula},
            )


@register
class RangeShortfall(Check):
    """An aggregate range that stops just short of the data below it."""

    id = "range_shortfall"
    title = "A total leaves out the row next to it"

    def run(self, ctx: Context) -> Iterator[Finding]:
        for sheet in ctx.book.sheets:
            for cell in sheet.formulas():
                p = cell.parsed
                if not p or not p.ranges:
                    continue
                if not any(f.upper() in AGGREGATES for f in p.functions):
                    continue
                for start, end in p.ranges:
                    if start.sheet or end.sheet or start.col != end.col:
                        continue  # only straightforward single-column ranges
                    missed = self._missed_below(sheet, cell, start, end)
                    if missed is None:
                        continue
                    rng = (f"{index_to_column(start.col)}{start.row}:"
                           f"{index_to_column(end.col)}{end.row}")
                    yield ctx.finding(
                        check=self.id,
                        title=f"{cell.a1} sums {rng} but {missed.a1} holds data too",
                        severity=Severity.HIGH,
                        explanation=(
                            f"{cell.a1} reads {cell.formula}. The range ends at "
                            f"row {end.row}, yet {missed.a1} immediately below it "
                            f"contains {missed.value!r}. A row added under an "
                            f"existing total is not picked up unless the range is "
                            f"extended, and the total keeps looking plausible."
                        ),
                        fix=f"Extend the range to row {missed.row}, or convert the "
                            f"block to a table so ranges grow with it.",
                        sheet=sheet.name,
                        cells=[cell.a1, missed.a1],
                        confidence=0.8,
                        evidence={
                            "formula": cell.formula,
                            "range": rng,
                            "first_excluded": missed.a1,
                            "excluded_value": missed.value,
                        },
                    )

    @staticmethod
    def _missed_below(sheet, formula_cell, start, end):
        """The cell just past the range, when it looks like it belongs."""
        below = sheet.at(end.col, end.row + 1)
        if below is None or below.is_blank:
            return None
        if below is formula_cell:
            return None
        # A calculated row below the range is still a data row. Only an
        # aggregate down there means "this is the real total, I am not data".
        if below.is_formula:
            funcs = {f.upper() for f in (below.parsed.functions if below.parsed else [])}
            if funcs & AGGREGATES:
                return None
        elif not below.is_number:
            return None        # a label, not another data row
        inside = [sheet.at(end.col, r) for r in range(start.row, end.row + 1)]
        if not any(c and (c.is_number or c.is_formula) for c in inside):
            return None        # the range was not numeric to begin with
        return below


@register
class ExternalLink(Check):
    """A formula reaching into another workbook."""

    id = "external_link"
    title = "A formula depends on another file"

    def run(self, ctx: Context) -> Iterator[Finding]:
        for cell in ctx.book.all_formulas():
            if not (cell.parsed and cell.parsed.external):
                continue
            yield ctx.finding(
                check=self.id,
                title=f"{cell.a1} reads from another workbook",
                severity=Severity.MEDIUM,
                explanation=(
                    f"{cell.a1} reads {cell.formula}. The value depends on a file "
                    f"outside this one, so it goes stale when that file moves, is "
                    f"renamed, or is edited by someone who does not know this "
                    f"workbook exists. Anyone who receives a copy of this file "
                    f"gets the last cached value with no sign that it is frozen."
                ),
                fix="Bring the data into this workbook, or document the "
                    "dependency somewhere the next person will see it.",
                sheet=cell.sheet,
                cells=[cell.a1],
                evidence={"formula": cell.formula},
            )


@register
class EmptyReference(Check):
    """A formula that reads a cell nobody filled in."""

    id = "empty_reference"
    title = "A formula reads an empty cell"

    def run(self, ctx: Context) -> Iterator[Finding]:
        for sheet in ctx.book.sheets:
            for cell in sheet.formulas():
                p = cell.parsed
                if not p:
                    continue
                in_range = {(r.col, r.row) for pair in p.ranges for r in pair}
                blanks = []
                for ref in p.references:
                    if ref.sheet or (ref.col, ref.row) in in_range:
                        continue  # ranges are meant to span blanks
                    target = sheet.at(ref.col, ref.row)
                    if target is None or target.is_blank:
                        blanks.append(ref.a1())
                if not blanks:
                    continue
                yield ctx.finding(
                    check=self.id,
                    title=f"{cell.a1} reads {', '.join(blanks[:3])}, which is empty",
                    severity=Severity.MEDIUM,
                    explanation=(
                        f"{cell.a1} reads {cell.formula}, but "
                        f"{', '.join(blanks)} has nothing in it. Excel treats an "
                        f"empty cell as zero, so the calculation produces an "
                        f"answer rather than complaining — which is why this kind "
                        f"of gap survives for months."
                    ),
                    fix=f"Either fill {blanks[0]} in, or point the formula "
                        f"somewhere else.",
                    sheet=sheet.name,
                    cells=[cell.a1] + blanks[:3],
                    confidence=0.7,
                    evidence={"formula": cell.formula, "empty": blanks},
                )
