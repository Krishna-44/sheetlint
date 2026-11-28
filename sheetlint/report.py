"""Rendering a report.

Ordered by severity then confidence, because the point of a linter is to be
read top-down and stopped when it stops being worth it. Every finding names the
cell, quotes the formula, and says what to do — a finding you have to go and
investigate before you can judge it is a finding that gets skipped.
"""

from __future__ import annotations

import html
import json

from .models import Finding, Report, Severity

_MARK = {Severity.HIGH: "!!", Severity.MEDIUM: " !", Severity.LOW: " ·"}


def render_console(report: Report, *, width: int = 96) -> str:
    bar = "─" * width
    name = report.path.rsplit("/", 1)[-1]
    out = [bar, f"SheetLint — {name}",
           f"{report.sheets_examined} sheet(s) · {report.cells_examined} cells · "
           f"{report.formulas_examined} formulas · "
           f"{len(report.checks_run)} check(s) run", bar]

    if report.clean:
        out.append("No problems found in the checks that ran.")
    for f in report.sorted_findings():
        out.append(f"{_MARK[f.severity]} {f.where:26} {f.title}")
        out.append(f"      {f.check} · confidence {f.confidence:.2f}")

    if report.skipped:
        out += ["", f"Not checked ({len(report.skipped)})"]
        out += [f"  · {s}" for s in report.skipped]

    counts = {s: len(report.of_severity(s)) for s in Severity}
    out += [bar,
            f"{counts[Severity.HIGH]} high · {counts[Severity.MEDIUM]} medium · "
            f"{counts[Severity.LOW]} low",
            bar]
    return "\n".join(out)


def render_markdown(report: Report) -> str:
    name = report.path.rsplit("/", 1)[-1]
    out = [f"# SheetLint — {name}", "",
           f"{report.sheets_examined} sheets · {report.cells_examined} cells · "
           f"{report.formulas_examined} formulas · "
           f"{len(report.checks_run)} checks run", ""]
    if report.clean:
        out += ["No problems found in the checks that ran.", ""]
    else:
        out += ["| Where | Severity | Problem | Confidence |", "|---|---|---|---|"]
        for f in report.sorted_findings():
            out.append(f"| `{f.where}` | {f.severity.value} | {f.title} "
                       f"| {f.confidence:.2f} |")
        out.append("")
        for f in report.sorted_findings():
            out += [f"### `{f.where}` — {f.title}", "", f.explanation, ""]
            if f.fix:
                out += [f"**Fix:** {f.fix}", ""]
    if report.skipped:
        out += ["## Not checked", "",
                "A check that could not run is not a check that passed.", ""]
        out += [f"- {s}" for s in report.skipped] + [""]
    return "\n".join(out)


_CSS = """
:root{--bg:#fbfbfa;--panel:#fff;--fg:#1b1b19;--muted:#6b6b66;--line:#e3e2dd;
--high:#b3261e;--med:#9a6700;--low:#55606e;--accent:#1b4965;--code:#f4f4f1}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
--bg:#1a1a18;--panel:#222220;--fg:#eceae4;--muted:#9a978f;--line:#33322e;
--high:#f2998f;--med:#e3b341;--low:#9aa7b4;--accent:#7fb3d3;--code:#1f1f1d}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.55 ui-sans-serif,-apple-system,"Segoe UI",Roboto,sans-serif}
.wrap{max-width:900px;margin:0 auto;padding:40px 20px 80px}
h1{font-size:24px;margin:0 0 4px;letter-spacing:-.01em}
.sub{color:var(--muted);font-size:13px;margin-bottom:22px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));
gap:12px;margin-bottom:22px}
.tile{background:var(--panel);border:1px solid var(--line);border-radius:10px;
padding:12px 14px}
.tile .k{font-size:10.5px;text-transform:uppercase;letter-spacing:.07em;color:var(--muted)}
.tile .v{font-size:22px;font-weight:650;margin-top:3px;font-variant-numeric:tabular-nums}
.f{background:var(--panel);border:1px solid var(--line);border-left-width:3px;
border-radius:9px;padding:14px 16px;margin-bottom:11px}
.f.high{border-left-color:var(--high)}.f.medium{border-left-color:var(--med)}
.f.low{border-left-color:var(--low)}
.f .top{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}
.cellref{font-family:ui-monospace,Menlo,monospace;font-size:12.5px;
background:var(--code);border:1px solid var(--line);padding:1px 6px;border-radius:4px}
.f .ttl{font-weight:650;flex:1;min-width:200px}
.meta{font-size:11.5px;color:var(--muted);margin-top:6px}
.meta span+span:before{content:"·";margin:0 7px}
.f p{margin:9px 0 0;font-size:13.5px}
.fix{margin-top:8px;padding:8px 12px;border-left:2px solid var(--accent);
background:var(--code);border-radius:0 6px 6px 0;font-size:13px}
details{margin-top:8px;font-size:12px}summary{cursor:pointer;color:var(--muted)}
pre{background:var(--code);border:1px solid var(--line);border-radius:6px;
padding:9px 11px;overflow:auto;font-size:11.5px;margin:6px 0 0}
.note{font-size:13px;color:var(--muted)}
h2{font-size:15px;margin:34px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line)}
footer{margin-top:44px;padding-top:16px;border-top:1px solid var(--line);
font-size:12px;color:var(--muted)}
@media print{body{background:#fff}.f,.tile{break-inside:avoid}}
"""


def render_html(report: Report) -> str:
    e = html.escape
    name = e(report.path.rsplit("/", 1)[-1])
    counts = {s: len(report.of_severity(s)) for s in Severity}

    p = ["<!doctype html><html lang='en'><head><meta charset='utf-8'>",
         "<meta name='viewport' content='width=device-width,initial-scale=1'>",
         f"<title>SheetLint — {name}</title><style>{_CSS}</style></head>",
         "<body><div class='wrap'>",
         f"<h1>SheetLint — {name}</h1>",
         f"<div class='sub'>{report.sheets_examined} sheet(s) · "
         f"{report.cells_examined} cells · {report.formulas_examined} formulas · "
         f"{len(report.checks_run)} check(s) run</div>",
         "<div class='tiles'>"]
    for label, key in (("High", Severity.HIGH), ("Medium", Severity.MEDIUM),
                       ("Low", Severity.LOW)):
        p.append(f"<div class='tile'><div class='k'>{label}</div>"
                 f"<div class='v'>{counts[key]}</div></div>")
    p.append(f"<div class='tile'><div class='k'>Not checked</div>"
             f"<div class='v'>{len(report.skipped)}</div></div></div>")

    if report.clean:
        p.append("<p>No problems found in the checks that ran.</p>")
    for f in report.sorted_findings():
        p.append(_card(f))

    if report.skipped:
        p.append(f"<h2>Not checked ({len(report.skipped)})</h2>")
        p.append("<p class='note'>A check that could not run is not a check that "
                 "passed.</p><ul class='note'>")
        p += [f"<li>{e(s)}</li>" for s in report.skipped]
        p.append("</ul>")

    p.append("<footer>Generated by SheetLint. Nothing is evaluated and nothing "
             "is changed — the workbook is only read.</footer></div></body></html>")
    return "".join(p)


def _card(f: Finding) -> str:
    e = html.escape
    out = [f"<div class='f {f.severity.value}'>", "<div class='top'>",
           f"<span class='cellref'>{e(f.where)}</span>",
           f"<span class='ttl'>{e(f.title)}</span></div>",
           f"<div class='meta'><span>{e(f.check)}</span>"
           f"<span>confidence {f.confidence:.2f}</span></div>",
           f"<p>{e(f.explanation)}</p>"]
    if f.fix:
        out.append(f"<div class='fix'><strong>Fix:</strong> {e(f.fix)}</div>")
    if f.evidence:
        out.append("<details><summary>Detail</summary><pre>"
                   + e(json.dumps(f.evidence, indent=2, default=str))
                   + "</pre></details>")
    out.append("</div>")
    return "".join(out)


def render_json(report: Report) -> str:
    payload = json.loads(report.model_dump_json())
    payload["totals"] = {
        "high": len(report.of_severity(Severity.HIGH)),
        "medium": len(report.of_severity(Severity.MEDIUM)),
        "low": len(report.of_severity(Severity.LOW)),
        "findings": len(report.findings),
        "checks_run": len(report.checks_run),
        "skipped": len(report.skipped),
    }
    return json.dumps(payload, indent=2, default=str)
