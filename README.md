# SheetLint

**A linter for the spreadsheet your business runs on.** Finds the formula that
does not match its neighbours, the total that misses a row, the number someone
typed over a formula — the mistakes that look identical to correct cells on
screen.

[![tests](https://github.com/Krishna-44/sheetlint/actions/workflows/ci.yml/badge.svg)](https://github.com/Krishna-44/sheetlint/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.11%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)

```
$ sheetlint demo
────────────────────────────────────────────────────────────────────────────────
SheetLint — quarterly-margin.xlsx
3 sheet(s) · 124 cells · 52 formulas · 11 check(s) run
────────────────────────────────────────────────────────────────────────────────
!! Bonus!B2, B3               B2 is part of a circular reference
      circular_reference · confidence 1.00
!! Headcount!D10              D10 contains #REF!
      broken_reference · confidence 1.00
!! Margin!E5                  E5 does not match the other formulas in its column
      inconsistent_formula · confidence 0.90
!! Margin!G8                  G8 holds a typed number where its column holds formulas
      overwritten_formula · confidence 0.85
!! Margin!E10, E9             E10 sums E2:E8 but E9 holds data too
      range_shortfall · confidence 0.80
 ! Margin!B12                 B12 uses TODAY
      volatile_function · confidence 0.90
 ! Headcount!D8, D5           D8 includes 1 hidden row(s)
      hidden_row_in_range · confidence 0.85
 ! Headcount!B7               Column B mixes text into 5 numbers
      mixed_types · confidence 0.70
 ! Margin!C13, B14            C13 reads B14, which is empty
      empty_reference · confidence 0.70
 · Margin!I2, I3, I4, I5 +1   1.18 is written into I2:I9 (8 cells)
      hardcoded_constant · confidence 0.60
 ...

Not checked (1)
  · cached_error: the file carries no calculated values, so there is nothing
    to inspect. Open and save it in Excel first.
────────────────────────────────────────────────────────────────────────────────
5 high · 4 medium · 2 low
────────────────────────────────────────────────────────────────────────────────
```

---

## Why this is hard to catch by eye

A column of numbers looks like a column of numbers. It looks the same whether
every cell is calculated or one of them was typed over by somebody fixing a
figure the night before a board meeting. There is nothing on screen to see,
which is why these errors survive every review and get found a year later by
accident.

The core trick is to compare formulas by **shape** rather than by text. Every
formula is normalised to relative R1C1 form, measured from the cell it sits in:

```
C2:  =A2*B2   →   =R[0]C[-2]*R[0]C[-1]
C3:  =A3*B3   →   =R[0]C[-2]*R[0]C[-1]     same shape — copied correctly
C4:  =A4*B5   →   =R[0]C[-2]*R[1]C[-1]     different — a reference slipped
```

`=A2*B2` and `=A3*B3` are the *same formula* copied down. `=A4*B5` is a mistake
that looks almost identical. Absolute references keep their absolute form,
because `$B$1` genuinely does mean the same cell everywhere.

---

## Quickstart

```bash
pip install -e ".[dev]"
```

```bash
sheetlint demo
```

On your own file:

```bash
sheetlint check model.xlsx
```

As a report you can send:

```bash
sheetlint check model.xlsx --format html --out audit.html
```

In CI, so a spreadsheet that drives pricing gets the scrutiny a Python file does:

```bash
sheetlint check pricing/*.xlsx --fail-on high
```

---

## The 12 checks

| Check | Finds |
|---|---|
| `inconsistent_formula` | One formula in a run that differs from the rest |
| `overwritten_formula` | A typed number sitting where a formula should be |
| `range_shortfall` | A total that stops one row short of the data |
| `broken_reference` | `#REF!` left behind by a deleted row or column |
| `circular_reference` | Cells that depend on each other in a loop |
| `hidden_row_in_range` | A total quietly covering rows nobody can see |
| `empty_reference` | A formula reading a cell nobody filled in |
| `external_link` | A value that depends on another file |
| `volatile_function` | `TODAY`, `RAND`, `OFFSET` — numbers that change on their own |
| `hardcoded_constant` | A tax rate or multiplier buried inside a formula |
| `mixed_types` | Text in a numeric column, which `SUM` skips silently |
| `cached_error` | A cell that already evaluates to an error |

`sheetlint checks` prints this list from the code itself.

---

## Design decisions that matter

**It refuses to cry wolf.** Spreadsheets are full of legitimate irregularities,
and a linter that flags all of them gets switched off in a week. So:

- A `SUM` at the foot of a column is a **total, not an outlier** — never flagged.
- A constant at the *edge* of a run is often a deliberate opening balance, so it
  is reported at lower confidence and said to be such.
- A column with no clear majority pattern has no "expected" shape, so nothing in
  it is an outlier.
- A tax rate copied down 300 rows is **one finding**, not 300.

**Confidence is carried, not hidden.** Anything inferred from layout rather than
stated outright is marked down, and `--min-confidence` filters on it.

**A check that could not run is not a check that passed.** `cached_error` needs
a file Excel has actually calculated. If the workbook was written by a script
there is nothing to look at, so the check is listed under *Not checked* with the
reason — never silently skipped.

**Nothing is evaluated and nothing is written.** The workbook is opened
read-only, no formula is executed, and no file is modified.

**Cycle detection is iterative, not recursive.** A dependency chain in a real
workbook runs to thousands of cells and would blow Python's stack.

---

## Honest limits

- **`.xlsx` and `.xlsm` only.** The old `.xls` format stores formulas
  differently; re-save first. The tool says so rather than failing oddly.
- **The formula reader is a tokeniser, not a full Excel grammar.** It finds
  references, ranges, functions, literals and external links — which is what the
  checks need. It does not understand array formulas or `LAMBDA`, and where it
  cannot be confident it reports nothing rather than guessing.
- **Ranges are analysed in single columns.** A rectangular `SUM(A1:D10)` is read
  for hidden rows but not for shortfall.
- **A finding is a question, not a verdict.** Every one names the cell, quotes
  the formula and says what to do, precisely so a human can judge it in seconds.
- The bundled sample is **synthetic**, and every error in it is planted on
  purpose and commented in `samples/generate.py`.

---

## Library use

```python
from sheetlint import audit, render_markdown

report = audit("model.xlsx")

print(report.high)                      # how many need opening the file for
for f in report.sorted_findings():
    print(f.where, f.title, f.fix)

open("audit.md", "w").write(render_markdown(report))
```

Adding a check touches one file:

```python
from sheetlint import Check, Context, Severity, register

@register
class NoMergedTotals(Check):
    id = "no_merged_totals"
    title = "..."

    def run(self, ctx: Context):
        for cell in ctx.book.all_formulas():
            ...
            yield ctx.finding(check=self.id, title=..., severity=Severity.HIGH,
                              explanation=..., fix=..., sheet=cell.sheet,
                              cells=[cell.a1])
```

---

## Tests

```bash
pytest
```

125 tests. Every check has assertions both ways — that it fires on the mistake,
**and that it stays quiet on the legitimate thing that resembles it**. The
second half is most of the work: a total row, an opening balance, a column
heading, a `ROUND(x, 2)`.

The sample workbook is generated, not committed by hand — `samples/generate.py`
plants each error with a comment naming the check it should trigger. CI
regenerates it and re-runs the pinned tests, because an `.xlsx` is a zip whose
bytes change on every save while its contents do not.

---

## Licence

MIT
