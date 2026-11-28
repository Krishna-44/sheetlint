"""Orchestration, file loading, renderers, the CLI, and the bundled sample."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sheetlint.checks import Check, Context
from sheetlint.cli import main
from sheetlint.engine import CheckFailure, audit, audit_book
from sheetlint.grid import LoadError, load
from sheetlint.models import Severity
from sheetlint.report import (
    render_console,
    render_html,
    render_json,
    render_markdown,
)
from tests.conftest import book, column, sheet


class TestLoading:
    def test_a_real_file_round_trips(self, tmp_xlsx):
        path = tmp_xlsx({"Data": {"A1": 10, "A2": 20, "A3": "=SUM(A1:A2)"}})
        b, _ = load(path)
        s = b.sheet("Data")
        assert s.at(1, 3).formula == "=SUM(A1:A2)"
        assert s.at(1, 1).value == 10

    def test_formulas_are_parsed_on_load(self, tmp_xlsx):
        b, _ = load(tmp_xlsx({"S": {"C2": "=A2*B2"}}))
        assert b.sheet("S").at(3, 2).shape == "=R[0]C[-2]*R[0]C[-1]"

    def test_a_script_written_file_has_no_calculated_values(self, tmp_xlsx):
        # openpyxl writes formulas but never results.
        _, has_values = load(tmp_xlsx({"S": {"A1": 1, "A2": "=A1*2"}}))
        assert has_values is False

    def test_several_sheets(self, tmp_xlsx):
        b, _ = load(tmp_xlsx({"One": {"A1": 1}, "Two": {"A1": 2}}))
        assert [s.name for s in b.sheets] == ["One", "Two"]

    def test_a_missing_file_says_so(self):
        with pytest.raises(LoadError, match="not found"):
            load("/nope/book.xlsx")

    def test_the_old_xls_format_is_refused_with_a_reason(self, tmp_path):
        old = tmp_path / "legacy.xls"
        old.write_bytes(b"not really xls")
        with pytest.raises(LoadError, match="re-save it as .xlsx"):
            load(old)

    def test_a_corrupt_file_names_itself(self, tmp_path):
        bad = tmp_path / "broken.xlsx"
        bad.write_bytes(b"this is not a zip")
        with pytest.raises(LoadError, match="broken.xlsx"):
            load(bad)


class TestEngine:
    class Exploding(Check):
        id = "exploding"

        def run(self, ctx: Context):
            raise RuntimeError("deliberate")
            yield  # pragma: no cover

    class Fine(Check):
        id = "fine"

        def run(self, ctx: Context):
            yield ctx.finding(check=self.id, title="found", explanation="e",
                              severity=Severity.LOW, sheet="S")

    def test_a_broken_check_does_not_void_the_audit(self):
        r = audit_book(book(sheet("S", A1=1)),
                       checks=[self.Exploding(), self.Fine()])
        assert len(r.findings) == 1
        assert "fine" in r.checks_run

    def test_the_failure_is_recorded_not_hidden(self):
        r = audit_book(book(sheet("S", A1=1)),
                       checks=[self.Exploding(), self.Fine()])
        assert any("exploding" in s and "RuntimeError" in s for s in r.skipped)

    def test_strict_mode_surfaces_it(self):
        with pytest.raises(CheckFailure):
            audit_book(book(sheet("S", A1=1)), checks=[self.Exploding()],
                       strict=True)

    def test_findings_sort_by_severity_then_confidence(self):
        r = audit_book(book(column("S", "B", ["=A1*2", "=A2*2", "=A3*2",
                                              "=A4*2", 9100, "=A6*1.18"])))
        ranks = [f.severity.rank for f in r.sorted_findings()]
        assert ranks == sorted(ranks)

    def test_counts_are_reported(self):
        r = audit_book(book(sheet("S", A1=1, A2="=A1*2")))
        assert r.cells_examined == 2
        assert r.formulas_examined == 1
        assert r.sheets_examined == 1

    def test_determinism(self):
        b = book(column("S", "B", ["=A1*2", "=A2*2", "=A3*2", "=A4*3"]))
        a = audit_book(b)
        c = audit_book(b)
        assert [f.model_dump() for f in a.findings] == \
               [f.model_dump() for f in c.findings]


class TestRenderers:
    @pytest.fixture
    def report(self):
        return audit_book(book(column("S", "B",
                                      ["=A1*2", "=A2*2", "=A3*2", "=A4*5"])))

    def test_console_names_the_cell(self, report):
        assert "B4" in render_console(report)

    def test_console_reports_what_was_not_checked(self, report):
        assert "Not checked" in render_console(report)

    def test_markdown_has_a_table_and_the_fixes(self, report):
        md = render_markdown(report)
        assert "| Where | Severity |" in md
        assert "**Fix:**" in md

    def test_html_is_self_contained(self, report):
        h = render_html(report)
        assert h.startswith("<!doctype html>")
        assert "http://" not in h and "https://" not in h

    def test_html_has_a_dark_mode(self, report):
        assert "prefers-color-scheme:dark" in render_html(report)

    def test_html_escapes_sheet_names(self):
        r = audit_book(book(column("<script>", "B",
                                   ["=A1*2", "=A2*2", "=A3*2", "=A4*5"])))
        h = render_html(r)
        assert "<script>" not in h.split("<style>")[1]
        assert "&lt;script&gt;" in h

    def test_json_parses_with_totals(self, report):
        d = json.loads(render_json(report))
        assert d["totals"]["findings"] == len(report.findings)

    def test_a_clean_report_says_so(self):
        r = audit_book(book(sheet("S", A1=1, B1=2)))
        assert "No problems found" in render_console(r)


SAMPLE = Path(__file__).resolve().parent.parent / "samples" / "quarterly-margin.xlsx"
needs_sample = pytest.mark.skipif(not SAMPLE.exists(), reason="sample absent")


@pytest.fixture(scope="module")
def sample_report():
    return audit(SAMPLE)


@needs_sample
class TestSample:
    """The bundled workbook, pinned. Every error in it is planted on purpose."""

    @pytest.fixture
    def report(self, sample_report):
        return sample_report

    def test_scope(self, report):
        assert report.sheets_examined == 3
        assert report.formulas_examined == 52

    def test_the_headline_count_is_pinned(self, report):
        assert len(report.findings) == 11
        assert report.high == 5

    @pytest.mark.parametrize("check_id,cell", [
        ("inconsistent_formula", "E5"),    # =B5*D6, should be D5
        ("overwritten_formula",  "G8"),    # typed 9100 over the formula
        ("range_shortfall",      "E10"),   # SUM(E2:E8) with data in E9
        ("broken_reference",     "D10"),   # =D8-#REF!
        ("circular_reference",   "B2"),    # B2 <-> B3
        ("hidden_row_in_range",  "D8"),    # covers hidden row 5
        ("volatile_function",    "B12"),   # =TODAY()
        ("empty_reference",      "C13"),   # reads empty B14
        ("mixed_types",          "B7"),    # "TBC" among headcounts
    ])
    def test_each_planted_error_is_found(self, report, check_id, cell):
        found = [f for f in report.findings if f.check == check_id]
        assert found, f"{check_id} did not fire"
        assert any(cell in f.cells for f in found), f"{check_id} missed {cell}"

    def test_the_repeated_tax_rate_is_one_finding(self, report):
        hc = [f for f in report.findings
              if f.check == "hardcoded_constant"
              and f.evidence.get("constant") == "1.18"]
        assert len(hc) == 1
        assert hc[0].evidence["occurrences"] == 8

    def test_the_correct_total_is_not_flagged(self, report):
        # F10 sums F2:F9 properly; only E10 is wrong.
        short = [f for f in report.findings if f.check == "range_shortfall"]
        assert all("F10" not in f.cells for f in short)

    def test_cached_error_is_skipped_not_passed(self, report):
        assert "cached_error" not in report.checks_run
        assert any("cached_error" in s for s in report.skipped)

    def test_every_finding_names_a_cell_and_a_fix(self, report):
        for f in report.findings:
            assert f.cells, f.check
            assert f.explanation
            assert f.fix


@needs_sample
class TestCli:
    def test_demo_runs(self, capsys):
        assert main(["demo"]) == 0
        assert "SheetLint" in capsys.readouterr().out

    @pytest.mark.parametrize("fmt", ["console", "markdown", "html", "json"])
    def test_every_format(self, capsys, fmt):
        assert main(["demo", "--format", fmt]) == 0
        assert capsys.readouterr().out.strip()

    def test_check_takes_a_path(self, capsys):
        assert main(["check", str(SAMPLE)]) == 0
        assert "quarterly-margin.xlsx" in capsys.readouterr().out

    def test_fail_on_high_exits_two(self, capsys):
        assert main(["demo", "--fail-on", "high"]) == 2
        assert "FAIL" in capsys.readouterr().err

    def test_min_confidence_filters(self, capsys):
        main(["demo", "--min-confidence", "0.95", "--format", "json"])
        d = json.loads(capsys.readouterr().out)
        assert all(f["confidence"] >= 0.95 for f in d["findings"])

    def test_writes_to_a_file(self, tmp_path, capsys):
        out = tmp_path / "r.html"
        assert main(["demo", "--format", "html", "--out", str(out)]) == 0
        assert out.read_text().startswith("<!doctype html>")

    def test_checks_lists_from_the_code(self, capsys):
        assert main(["checks"]) == 0
        out = capsys.readouterr().out
        assert "12 checks" in out
        assert "inconsistent_formula" in out

    def test_a_missing_file_fails_clearly(self):
        with pytest.raises(SystemExit, match="not found"):
            main(["check", "/nope.xlsx"])
