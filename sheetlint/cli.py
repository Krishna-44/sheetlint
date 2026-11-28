"""Command line interface.

``--fail-on`` exits non-zero, so a spreadsheet that something depends on can be
checked in CI the same way code is. A model that drives pricing or a board pack
deserves at least the scrutiny a Python file gets.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .engine import audit
from .grid import LoadError
from .models import Severity
from .report import render_console, render_html, render_json, render_markdown

HERE = Path(__file__).resolve().parent
SAMPLE = HERE.parent / "samples" / "quarterly-margin.xlsx"

RENDERERS = {"console": render_console, "markdown": render_markdown,
             "html": render_html, "json": render_json}


def _run(path: str, args: argparse.Namespace) -> int:
    try:
        report = audit(path)
    except LoadError as exc:
        raise SystemExit(str(exc)) from exc

    if args.min_confidence:
        report.findings = [f for f in report.findings
                           if f.confidence >= args.min_confidence]

    output = RENDERERS[args.format](report)
    if args.out:
        Path(args.out).write_text(output)
        print(f"wrote {args.format} report to {args.out}", file=sys.stderr)
        print(f"{len(report.findings)} finding(s): {report.high} high",
              file=sys.stderr)
    else:
        print(output)

    if args.fail_on:
        threshold = Severity(args.fail_on).rank
        hits = [f for f in report.findings if f.severity.rank <= threshold]
        if hits:
            print(f"FAIL: {len(hits)} finding(s) at {args.fail_on} or above",
                  file=sys.stderr)
            return 2
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    worst = 0
    for i, path in enumerate(args.files):
        if len(args.files) > 1 and args.format == "console":
            print(f"\n{'=' * 8} {path} {'=' * 8}" if i else f"{'=' * 8} {path} {'=' * 8}")
        worst = max(worst, _run(path, args))
    return worst


def cmd_demo(args: argparse.Namespace) -> int:
    if not SAMPLE.exists():
        raise SystemExit(
            "sample workbook not found — run from a source checkout, or use "
            "`sheetlint check <file.xlsx>`")
    return _run(str(SAMPLE), args)


def cmd_checks(args: argparse.Namespace) -> int:
    from .checks import all_checks

    checks = all_checks()
    if args.format == "json":
        import json
        print(json.dumps([{"id": c.id, "title": c.title,
                           "needs_calculated_values": c.needs_values,
                           "doc": (c.__doc__ or "").strip().split("\n")[0]}
                          for c in checks], indent=2))
        return 0
    print(f"{len(checks)} checks\n")
    for c in checks:
        note = "  (needs a file Excel has calculated)" if c.needs_values else ""
        print(f"  {c.id:22} {c.title}{note}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sheetlint",
        description=(
            "A linter for the spreadsheet your business runs on. Finds formulas "
            "that do not match their neighbours, totals that miss a row, "
            "constants typed over formulas, broken references and circular "
            "dependencies. Reads only — nothing is evaluated or changed."))
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp):
        sp.add_argument("--format", choices=list(RENDERERS), default="console")
        sp.add_argument("--out", default=None)
        sp.add_argument("--fail-on", choices=["high", "medium", "low"],
                        default=None, dest="fail_on",
                        help="exit 2 if anything at this severity or above is found")
        sp.add_argument("--min-confidence", type=float, default=None,
                        dest="min_confidence",
                        help="hide findings below this confidence (0–1)")

    c = sub.add_parser("check", help="check one or more workbooks")
    c.add_argument("files", nargs="+")
    common(c)
    c.set_defaults(func=cmd_check)

    d = sub.add_parser("demo", help="check the bundled sample workbook")
    common(d)
    d.set_defaults(func=cmd_demo)

    l = sub.add_parser("checks", help="list what this tool looks for")
    l.add_argument("--format", choices=["console", "json"], default="console")
    l.set_defaults(func=cmd_checks)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
