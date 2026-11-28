"""The two mistakes that cause real spreadsheet disasters.

Both are invisible on screen. A column of numbers looks like a column of
numbers whether every cell is calculated or one of them was typed over by
someone fixing a figure before a meeting, and the error survives every visual
review because there is nothing to see.
"""

from __future__ import annotations

from typing import Iterator

from ..models import Finding, Severity

#: Aggregates that mark a cell as a total rather than another data row.
AGGREGATES = {"SUM", "AVERAGE", "COUNT", "COUNTA", "MAX", "MIN",
              "MEDIAN", "PRODUCT", "SUBTOTAL", "SUMPRODUCT"}


def _is_aggregate(cell) -> bool:
    funcs = {f.upper() for f in (cell.parsed.functions if cell.parsed else [])}
    return bool(funcs & AGGREGATES)
from .base import (
    Check,
    Context,
    dominant_shape,
    horizontal_runs,
    register,
    vertical_runs,
)


@register
class InconsistentFormula(Check):
    """One formula in a run that does something different from the rest."""

    id = "inconsistent_formula"
    title = "A formula differs from the ones around it"

    #: The odd ones out must be a small minority before the majority counts as
    #: "the pattern" at all.
    MAX_OUTLIER_SHARE = 0.25

    def run(self, ctx: Context) -> Iterator[Finding]:
        for sheet in ctx.book.sheets:
            for col, run in vertical_runs(sheet):
                yield from self._scan(ctx, sheet, run, "column")
            for row, run in horizontal_runs(sheet):
                yield from self._scan(ctx, sheet, run, "row")

    def _scan(self, ctx, sheet, run, axis) -> Iterator[Finding]:
        found = dominant_shape(run)
        if not found:
            return
        shape, count, total = found
        outliers = [c for c in run if c.is_formula and c.shape != shape]
        if not outliers or len(outliers) > total * self.MAX_OUTLIER_SHARE:
            return

        expected = next(c for c in run if c.is_formula and c.shape == shape)
        for cell in outliers:
            # A SUM at the foot of a column is the total, not a mistake. Every
            # spreadsheet has one, and reporting it trains people to ignore
            # this check.
            if cell is run[-1] and _is_aggregate(cell):
                continue
            # A different formula in the last cell of a run is usually a total,
            # which is legitimate. Report it, but say so.
            last = cell is run[-1]
            yield ctx.finding(
                check=self.id,
                title=f"{cell.a1} does not match the other formulas in its {axis}",
                severity=Severity.MEDIUM if last else Severity.HIGH,
                explanation=(
                    f"{count} of the {total} formulas in this {axis} follow one "
                    f"pattern, for example {expected.a1}: {expected.formula}. "
                    f"{cell.a1} instead reads {cell.formula}. Copied formulas "
                    f"should keep the same shape as they move, so a single "
                    f"difference is usually a reference that slipped."
                    + (" This is the last cell in the run, so it may legitimately "
                       "be a total." if last else "")
                ),
                fix=(f"Compare {cell.a1} with {expected.a1}. If it should match, "
                     f"copy {expected.a1} over it."),
                sheet=sheet.name,
                cells=[cell.a1],
                confidence=0.6 if last else 0.9,
                evidence={
                    "axis": axis,
                    "this_formula": cell.formula,
                    "expected_like": expected.formula,
                    "expected_at": expected.a1,
                    "matching": count,
                    "total_formulas": total,
                },
            )


@register
class OverwrittenFormula(Check):
    """A typed-in number sitting in a run of formulas.

    Someone corrected a figure by typing over the formula. The number is right
    today and wrong the moment any input changes, and nothing on screen
    distinguishes it from its calculated neighbours.
    """

    id = "overwritten_formula"
    title = "A constant has replaced a formula"

    def run(self, ctx: Context) -> Iterator[Finding]:
        for sheet in ctx.book.sheets:
            for col, run in vertical_runs(sheet):
                yield from self._scan(ctx, sheet, run, "column")
            for row, run in horizontal_runs(sheet):
                yield from self._scan(ctx, sheet, run, "row")

    def _scan(self, ctx, sheet, run, axis) -> Iterator[Finding]:
        found = dominant_shape(run)
        if not found:
            return
        shape, count, total = found
        constants = [c for c in run if not c.is_formula and c.is_number]
        if not constants or len(constants) > total * 0.5:
            return

        example = next(c for c in run if c.is_formula and c.shape == shape)
        for cell in constants:
            # A constant at either end of a run is often a deliberate opening
            # figure; one in the middle is almost always an overwrite.
            edge = cell is run[0] or cell is run[-1]
            yield ctx.finding(
                check=self.id,
                title=f"{cell.a1} holds a typed number where its {axis} holds formulas",
                severity=Severity.MEDIUM if edge else Severity.HIGH,
                explanation=(
                    f"{count} cells in this {axis} are calculated, such as "
                    f"{example.a1}: {example.formula}. {cell.a1} contains the "
                    f"typed value {cell.value!r}. It will not update when its "
                    f"inputs change, and it looks identical to its neighbours on "
                    f"screen."
                    + (" It sits at the edge of the run, so it may be a "
                       "deliberate opening figure." if edge else "")
                ),
                fix=(f"If {cell.a1} should be calculated, copy {example.a1} over "
                     f"it. If the typed value is deliberate, move it to a clearly "
                     f"labelled input cell outside the calculated block."),
                sheet=sheet.name,
                cells=[cell.a1],
                confidence=0.55 if edge else 0.85,
                evidence={
                    "axis": axis,
                    "typed_value": cell.value,
                    "neighbours_calculate": example.formula,
                    "neighbour_at": example.a1,
                    "formulas_in_run": count,
                },
            )
