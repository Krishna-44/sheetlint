"""SheetLint — a linter for the spreadsheet your business runs on.

Code that matters gets reviewed, tested and linted. The spreadsheet that sets
prices, forecasts cash or reports to the board usually gets none of that, and
the errors it accumulates are invisible: a column of numbers looks identical
whether every cell is calculated or one was typed over before a meeting.

This reads an .xlsx file and reports what is wrong with it — formulas that do
not match their neighbours, totals that miss the row beneath them, constants
sitting where formulas should be, broken references, circular dependencies.
Nothing is evaluated and nothing is written; the workbook is only read.
"""

from .checks import Check, Context, all_checks, register
from .engine import CheckFailure, audit, audit_book
from .formula import Parsed, Reference, parse
from .grid import LoadError, load
from .models import Book, Cell, Finding, Report, Severity, Sheet
from .report import render_console, render_html, render_json, render_markdown

__version__ = "0.1.0"

__all__ = [
    "audit", "audit_book", "load", "parse",
    "render_console", "render_markdown", "render_html", "render_json",
    "Book", "Sheet", "Cell", "Finding", "Report", "Severity",
    "Check", "Context", "all_checks", "register",
    "Parsed", "Reference", "LoadError", "CheckFailure", "__version__",
]
