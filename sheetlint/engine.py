"""Running the checks over a workbook.

A broken check is recorded in the report rather than voiding the audit: a
workbook that trips one check still deserves the other eleven. Findings are
sorted by severity and then by confidence, so the things worth opening the file
for come first.
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from .checks import Check, Context, all_checks
from .grid import LoadError, load
from .models import Book, Report


class CheckFailure(Exception):
    """A check raised. Recorded unless ``strict``."""


def audit(
    path: str | Path,
    *,
    checks: Sequence[Check] | None = None,
    strict: bool = False,
) -> Report:
    """Read a workbook and run every applicable check."""
    book, has_values = load(path)
    return audit_book(book, has_cached_values=has_values, checks=checks,
                      strict=strict)


def audit_book(
    book: Book,
    *,
    has_cached_values: bool = False,
    checks: Sequence[Check] | None = None,
    strict: bool = False,
) -> Report:
    ctx = Context(book, has_cached_values=has_cached_values)
    suite = list(checks) if checks is not None else all_checks()

    report = Report(
        path=book.path,
        sheets_examined=len(book.sheets),
        cells_examined=book.cell_count,
        formulas_examined=book.formula_count,
    )

    for check in suite:
        if not check.applicable(ctx):
            report.skipped.append(check.skip_reason(ctx))
            continue
        try:
            found = list(check.run(ctx))
        except Exception as exc:
            if strict:
                raise CheckFailure(f"{check.id} failed: {exc}") from exc
            report.skipped.append(
                f"{check.id}: errored ({exc.__class__.__name__}: {exc})")
            continue
        report.checks_run.append(check.id)
        report.findings.extend(found)

    report.findings = report.sorted_findings()
    return report


__all__ = ["audit", "audit_book", "CheckFailure", "LoadError"]
