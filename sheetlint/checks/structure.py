"""Checks about the workbook's shape rather than any single formula."""

from __future__ import annotations

from typing import Iterator

from ..formula import index_to_column, is_error
from ..models import Finding, Severity
from .base import Check, Context, register, vertical_runs

#: Literals that are almost always structural rather than a business rule —
#: indexes, signs, percentages-of-one-hundred, rounding places.
BENIGN = {"0", "1", "2", "-1", "100", "0.0", "1.0"}

#: Functions whose numeric arguments are positional, not business constants.
POSITIONAL = {"ROUND", "ROUNDUP", "ROUNDDOWN", "VLOOKUP", "HLOOKUP", "INDEX",
              "MATCH", "LARGE", "SMALL", "OFFSET", "MID", "LEFT", "RIGHT",
              "SUBTOTAL", "WEEKDAY", "TEXT"}


@register
class CircularReference(Check):
    """A formula that depends, however indirectly, on itself."""

    id = "circular_reference"
    title = "A formula depends on itself"

    def run(self, ctx: Context) -> Iterator[Finding]:
        graph: dict[tuple[str, int, int], set] = {}
        for sheet in ctx.book.sheets:
            for cell in sheet.formulas():
                node = (cell.sheet, cell.col, cell.row)
                deps = set()
                p = cell.parsed
                if p:
                    for ref in p.references:
                        deps.add((ref.sheet.strip("'") if ref.sheet else cell.sheet,
                                  ref.col, ref.row))
                    for start, end in p.ranges:
                        if start.col == end.col:
                            for r in range(min(start.row, end.row),
                                           max(start.row, end.row) + 1):
                                deps.add((cell.sheet, start.col, r))
                graph[node] = deps

        for cycle in _cycles(graph):
            names = [f"{s}!{index_to_column(c)}{r}" for s, c, r in cycle]
            first = cycle[0]
            yield ctx.finding(
                check=self.id,
                title=f"{index_to_column(first[1])}{first[2]} is part of a circular reference",
                severity=Severity.HIGH,
                explanation=(
                    "These cells depend on each other in a loop: "
                    + " → ".join(names + [names[0]])
                    + ". Excel cannot settle on an answer, so it either shows "
                      "zero or iterates to whatever its settings allow. Either "
                      "way the number is not the one anybody intended."
                ),
                fix="Break the loop: one of these cells has to be an input "
                    "rather than a calculation.",
                sheet=first[0],
                cells=[f"{index_to_column(c)}{r}" for s, c, r in cycle],
                evidence={"cycle": names},
            )


def _cycles(graph) -> Iterator[list]:
    """Find cycles with an iterative depth-first search.

    Iterative rather than recursive on purpose: a dependency chain in a real
    workbook can be thousands of cells long and would blow the stack.
    """
    WHITE, GREY, BLACK = 0, 1, 2
    colour = {n: WHITE for n in graph}
    seen: set[tuple] = set()

    for root in list(graph):
        if colour[root] != WHITE:
            continue
        stack = [(root, iter(graph.get(root, ())))]
        path = [root]
        colour[root] = GREY
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                colour[node] = BLACK
                stack.pop()
                path.pop()
                continue
            if nxt not in graph:
                continue
            if colour.get(nxt) == GREY:
                cycle = path[path.index(nxt):]
                key = tuple(sorted(cycle))
                if key not in seen:
                    seen.add(key)
                    yield cycle
                continue
            if colour.get(nxt) == WHITE:
                colour[nxt] = GREY
                path.append(nxt)
                stack.append((nxt, iter(graph.get(nxt, ()))))


@register
class HiddenRowInRange(Check):
    """A total that quietly includes rows nobody can see."""

    id = "hidden_row_in_range"
    title = "A total covers hidden rows"

    def run(self, ctx: Context) -> Iterator[Finding]:
        for sheet in ctx.book.sheets:
            for cell in sheet.formulas():
                p = cell.parsed
                if not p or not p.ranges:
                    continue
                hidden = []
                for start, end in p.ranges:
                    if start.sheet or start.col != end.col:
                        continue
                    for r in range(min(start.row, end.row), max(start.row, end.row) + 1):
                        target = sheet.at(start.col, r)
                        if target and target.row_hidden and not target.is_blank:
                            hidden.append(target.a1)
                if not hidden:
                    continue
                yield ctx.finding(
                    check=self.id,
                    title=f"{cell.a1} includes {len(hidden)} hidden row(s)",
                    severity=Severity.MEDIUM,
                    explanation=(
                        f"{cell.a1} reads {cell.formula}, and its range covers "
                        f"{', '.join(hidden[:5])}, which are hidden. The figures "
                        f"are in the total but not on the screen, so the total "
                        f"cannot be checked by adding up what you can see. People "
                        f"also hide rows believing that removes them from a sum; "
                        f"with SUM it does not."
                    ),
                    fix="Unhide the rows, or use SUBTOTAL(109,…), which does skip "
                        "hidden rows, if excluding them is the intention.",
                    sheet=sheet.name,
                    cells=[cell.a1] + hidden[:4],
                    confidence=0.85,
                    evidence={"formula": cell.formula, "hidden_cells": hidden},
                )


@register
class VolatileFunction(Check):
    """A workbook that cannot reproduce its own numbers."""

    id = "volatile_function"
    title = "A formula changes on its own"

    def run(self, ctx: Context) -> Iterator[Finding]:
        for cell in ctx.book.all_formulas():
            vol = cell.parsed.volatile if cell.parsed else []
            if not vol:
                continue
            yield ctx.finding(
                check=self.id,
                title=f"{cell.a1} uses {', '.join(vol)}",
                severity=Severity.MEDIUM if "NOW" in vol or "TODAY" in vol
                else Severity.LOW,
                explanation=(
                    f"{cell.a1} reads {cell.formula}. "
                    + ("TODAY and NOW change every time the file is opened"
                       if {"NOW", "TODAY"} & set(vol)
                       else f"{', '.join(vol)} recalculates on any change")
                    + ", so the workbook will not reproduce the same figures "
                      "tomorrow. Anything printed, emailed or reconciled from it "
                      "cannot be tied back to the file."
                ),
                fix="For a report that must stay fixed, paste the date or value "
                    "in once rather than calculating it.",
                sheet=cell.sheet,
                cells=[cell.a1],
                confidence=0.9,
                evidence={"formula": cell.formula, "functions": vol},
            )


@register
class HardcodedConstant(Check):
    """A business rule buried inside a formula.

    Grouped by column: a tax rate copied down three hundred rows is one
    problem with three hundred symptoms, and listing it three hundred times
    buries everything else in the report.
    """

    id = "hardcoded_constant"
    title = "A rate is typed into a formula"

    def run(self, ctx: Context) -> Iterator[Finding]:
        for sheet in ctx.book.sheets:
            groups: dict[tuple[int, str], list] = {}
            for cell in sheet.formulas():
                p = cell.parsed
                if not p or not p.numbers:
                    continue
                if any(f.upper() in POSITIONAL for f in p.functions):
                    continue
                for n in p.numbers:
                    if n in BENIGN:
                        continue
                    groups.setdefault((cell.col, n), []).append(cell)

            for (col, number), cells in sorted(groups.items()):
                cells.sort(key=lambda c: c.row)
                first = cells[0]
                where = (f"{first.a1}"
                         if len(cells) == 1
                         else f"{first.a1}:{cells[-1].a1} ({len(cells)} cells)")
                yield ctx.finding(
                    check=self.id,
                    title=f"{number} is written into {where}",
                    severity=Severity.LOW,
                    explanation=(
                        f"{first.a1} reads {first.formula}"
                        + (f", and {len(cells) - 1} more cell(s) in column "
                           f"{index_to_column(col)} carry the same {number}."
                           if len(cells) > 1 else ".")
                        + f" The value {number} is part of the formula rather than "
                          f"a cell of its own, so when it changes somebody has to "
                          f"find every formula containing it"
                        + (" — all " + str(len(cells)) + " of them."
                           if len(cells) > 1 else " — and will miss one.")
                    ),
                    fix=f"Put {number} in its own labelled cell and reference it, "
                        f"so there is one place to change it.",
                    sheet=sheet.name,
                    cells=[c.a1 for c in cells[:5]],
                    confidence=0.6,
                    evidence={
                        "constant": number,
                        "formula": first.formula,
                        "occurrences": len(cells),
                        "column": index_to_column(col),
                    },
                )


@register
class CachedError(Check):
    """An error Excel has already calculated and stored."""

    id = "cached_error"
    title = "A cell already evaluates to an error"
    needs_values = True

    def run(self, ctx: Context) -> Iterator[Finding]:
        for cell in ctx.book.all_cells():
            err = is_error(cell.value)
            if not err:
                continue
            yield ctx.finding(
                check=self.id,
                title=f"{cell.a1} evaluates to {err}",
                severity=Severity.HIGH,
                explanation=(
                    f"{cell.a1} currently holds {err}"
                    + (f" from {cell.formula}" if cell.formula else "")
                    + ". Any total that includes this cell is also an error, so "
                      "the damage spreads to every figure downstream."
                ),
                fix="Fix this cell before reading anything that depends on it.",
                sheet=cell.sheet,
                cells=[cell.a1],
                evidence={"error": err, "formula": cell.formula},
            )


@register
class MixedTypes(Check):
    """Text sitting in a column of numbers."""

    id = "mixed_types"
    title = "Text in a column of numbers"

    def run(self, ctx: Context) -> Iterator[Finding]:
        for sheet in ctx.book.sheets:
            for col, run in vertical_runs(sheet, min_length=5):
                values = [c for c in run if not c.is_formula]
                numbers = [c for c in values if c.is_number]
                # The first cell of a column is its heading, so it is dropped
                # before the ratio is taken — otherwise every labelled column
                # looks mixed.
                text = [c for c in values
                        if isinstance(c.value, str) and c.value.strip()
                        and not is_error(c.value) and c is not run[0]]
                if len(numbers) < 4 or not text or len(text) > len(numbers) * 0.3:
                    continue
                yield ctx.finding(
                    check=self.id,
                    title=f"Column {index_to_column(col)} mixes text into "
                          f"{len(numbers)} numbers",
                    severity=Severity.MEDIUM,
                    explanation=(
                        f"{', '.join(c.a1 for c in text[:4])} hold text such as "
                        f"{text[0].value!r} in a column that is otherwise numeric. "
                        f"SUM and AVERAGE skip text silently, so the total is "
                        f"computed over fewer rows than it appears to cover."
                    ),
                    fix="Replace the text with a number, or move the note to a "
                        "separate column.",
                    sheet=sheet.name,
                    cells=[c.a1 for c in text[:5]],
                    confidence=0.7,
                    evidence={
                        "numeric_cells": len(numbers),
                        "text_cells": [f"{c.a1}={c.value!r}" for c in text[:5]],
                    },
                )
