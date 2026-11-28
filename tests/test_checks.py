"""Every check, both ways: it fires on the mistake, and stays quiet otherwise.

The second half matters more here than anywhere. Spreadsheets are full of
legitimate irregularities — a total row, an opening balance, a label — and a
linter that flags those is a linter nobody runs twice.
"""

from __future__ import annotations

import pytest

from sheetlint.engine import audit_book
from sheetlint.models import Severity
from tests.conftest import book, column, hide_rows, sheet


def run(*sheets, **kw):
    return audit_book(book(*sheets), **kw)


def of(report, check_id):
    return [f for f in report.findings if f.check == check_id]


# --------------------------------------------------------------------------- #

class TestInconsistentFormula:
    CLEAN = ["=A1*2", "=A2*2", "=A3*2", "=A4*2", "=A5*2"]

    def test_a_slipped_reference_is_caught(self):
        col = list(self.CLEAN)
        col[3] = "=A5*2"                      # should have been A4
        r = run(column("S", "B", col))
        found = of(r, "inconsistent_formula")
        assert len(found) == 1
        assert found[0].cells == ["B4"]
        assert found[0].severity is Severity.HIGH

    def test_a_consistent_column_is_silent(self):
        assert of(run(column("S", "B", self.CLEAN)), "inconsistent_formula") == []

    def test_a_total_at_the_foot_is_not_an_error(self):
        # Every spreadsheet has one; flagging it trains people to ignore this.
        col = self.CLEAN + ["=SUM(B1:B5)"]
        assert of(run(column("S", "B", col)), "inconsistent_formula") == []

    def test_a_non_aggregate_outlier_at_the_foot_is_reported_but_softened(self):
        col = self.CLEAN + ["=A6*3"]
        found = of(run(column("S", "B", col)), "inconsistent_formula")
        assert found and found[0].severity is Severity.MEDIUM
        assert found[0].confidence < 0.8

    def test_too_many_outliers_means_there_is_no_pattern(self):
        # Half and half is two groups, not a majority and a mistake.
        r = run(column("S", "B", ["=A1*2", "=A2*3", "=A3*2", "=A4*3",
                                  "=A5*2", "=A6*3"]))
        assert of(r, "inconsistent_formula") == []

    def test_a_column_of_typed_numbers_has_no_expected_shape(self):
        assert of(run(column("S", "B", [1, 2, 3, 4, 5])),
                  "inconsistent_formula") == []

    def test_it_works_across_a_row_too(self):
        s = sheet("S", B1="=B2*2", C1="=C2*2", D1="=D2*2", E1="=E3*2",
                  B2=1, C2=2, D2=3, E2=4, F2=5)
        found = of(run(s), "inconsistent_formula")
        assert any(f.cells == ["E1"] for f in found)


class TestOverwrittenFormula:
    CLEAN = ["=A1*2", "=A2*2", "=A3*2", "=A4*2", "=A5*2"]

    def test_a_typed_number_among_formulas_is_caught(self):
        col = list(self.CLEAN)
        col[2] = 9100
        found = of(run(column("S", "B", col)), "overwritten_formula")
        assert len(found) == 1
        assert found[0].cells == ["B3"]
        assert found[0].severity is Severity.HIGH

    def test_a_constant_at_the_edge_is_softened(self):
        # An opening balance at the top of a run is often deliberate.
        found = of(run(column("S", "B", [100] + self.CLEAN)),
                   "overwritten_formula")
        assert found and found[0].severity is Severity.MEDIUM
        assert found[0].confidence < 0.7

    def test_an_all_formula_column_is_silent(self):
        assert of(run(column("S", "B", self.CLEAN)), "overwritten_formula") == []

    def test_a_mostly_typed_column_is_not_judged(self):
        r = run(column("S", "B", [1, 2, 3, 4, "=A5*2"]))
        assert of(r, "overwritten_formula") == []

    def test_the_fix_names_the_neighbour_to_copy(self):
        col = list(self.CLEAN)
        col[2] = 9100
        found = of(run(column("S", "B", col)), "overwritten_formula")
        assert "B1" in found[0].fix or "copy" in found[0].fix.lower()


class TestRangeShortfall:
    def test_a_total_that_misses_the_row_below_is_caught(self):
        s = sheet("S", B1="=A1*2", B2="=A2*2", B3="=A3*2", B4="=A4*2",
                  B5="=SUM(B1:B3)")
        found = of(run(s), "range_shortfall")
        assert found and "B4" in found[0].evidence["first_excluded"]

    def test_a_complete_range_is_silent(self):
        s = sheet("S", B1="=A1*2", B2="=A2*2", B3="=A3*2", B4="=A4*2",
                  B5="=SUM(B1:B4)")
        assert of(run(s), "range_shortfall") == []

    def test_a_calculated_row_below_still_counts_as_data(self):
        # The row under a total is usually itself a formula; excluding
        # formulas would make this check never fire.
        s = sheet("S", B1="=A1*2", B2="=A2*2", B3="=A3*2",
                  B4="=A4*2", B5="=SUM(B1:B3)")
        assert of(run(s), "range_shortfall")

    def test_an_aggregate_below_is_the_real_total_not_data(self):
        s = sheet("S", B1=1, B2=2, B3=3, B4="=SUM(B1:B2)", B5="=SUM(B1:B3)")
        found = of(run(s), "range_shortfall")
        assert not any(f.evidence.get("first_excluded") == "B4" for f in found)

    def test_a_label_below_is_not_data(self):
        s = sheet("S", B1=1, B2=2, B3=3, B4="Notes", B5="=SUM(B1:B3)")
        assert of(run(s), "range_shortfall") == []


class TestBrokenReference:
    def test_ref_error_in_a_formula(self):
        found = of(run(sheet("S", A1="=B1-#REF!")), "broken_reference")
        assert found and found[0].severity is Severity.HIGH

    def test_a_sound_formula_is_silent(self):
        assert of(run(sheet("S", A1="=B1-C1")), "broken_reference") == []


class TestCircularReference:
    def test_a_two_cell_loop_is_caught(self):
        found = of(run(sheet("S", B2="=B3*0.1", B3="=B1-B2", B1=100)),
                   "circular_reference")
        assert len(found) == 1
        assert set(found[0].cells) == {"B2", "B3"}

    def test_a_longer_loop_is_caught(self):
        found = of(run(sheet("S", A1="=B1", B1="=C1", C1="=A1")),
                   "circular_reference")
        assert found

    def test_a_plain_chain_is_not_a_loop(self):
        r = run(sheet("S", A1=1, B1="=A1", C1="=B1", D1="=C1"))
        assert of(r, "circular_reference") == []

    def test_a_cycle_is_reported_once_not_once_per_cell(self):
        found = of(run(sheet("S", A1="=B1", B1="=C1", C1="=A1")),
                   "circular_reference")
        assert len(found) == 1

    def test_a_deep_chain_does_not_blow_the_stack(self):
        # Real workbooks have chains thousands of cells long.
        cells = {"A1": 1}
        for i in range(2, 1200):
            cells[f"A{i}"] = f"=A{i-1}+1"
        r = run(sheet("S", **cells))
        assert of(r, "circular_reference") == []


class TestHiddenRowInRange:
    def test_a_hidden_row_inside_a_total_is_caught(self):
        s = hide_rows(sheet("S", D1=1, D2=2, D3=3, D4=4, D5="=SUM(D1:D4)"), 3)
        found = of(run(s), "hidden_row_in_range")
        assert found and "D3" in found[0].evidence["hidden_cells"]

    def test_nothing_hidden_is_silent(self):
        s = sheet("S", D1=1, D2=2, D3=3, D4=4, D5="=SUM(D1:D4)")
        assert of(run(s), "hidden_row_in_range") == []

    def test_the_fix_mentions_subtotal(self):
        s = hide_rows(sheet("S", D1=1, D2=2, D3=3, D4=4, D5="=SUM(D1:D4)"), 3)
        assert "SUBTOTAL" in of(run(s), "hidden_row_in_range")[0].fix


class TestVolatileFunction:
    def test_today_is_flagged(self):
        found = of(run(sheet("S", A1="=TODAY()")), "volatile_function")
        assert found and found[0].severity is Severity.MEDIUM

    def test_offset_is_flagged_more_gently(self):
        found = of(run(sheet("S", A1="=OFFSET(B1,1,1)")), "volatile_function")
        assert found and found[0].severity is Severity.LOW

    def test_a_stable_formula_is_silent(self):
        assert of(run(sheet("S", A1="=SUM(B1:B5)")), "volatile_function") == []


class TestHardcodedConstant:
    def test_a_rate_in_a_formula_is_flagged(self):
        found = of(run(sheet("S", C1="=B1*1.18")), "hardcoded_constant")
        assert found and found[0].evidence["constant"] == "1.18"

    def test_a_repeated_rate_is_one_finding_not_many(self):
        # 300 symptoms of one problem should not bury the rest of the report.
        s = column("S", "C", [f"=B{i}*1.18" for i in range(1, 9)])
        found = of(run(s), "hardcoded_constant")
        assert len(found) == 1
        assert found[0].evidence["occurrences"] == 8

    def test_structural_numbers_are_ignored(self):
        assert of(run(sheet("S", A1="=B1*2", A2="=B2+1", A3="=B3*100")),
                  "hardcoded_constant") == []

    def test_positional_arguments_are_ignored(self):
        # ROUND(x, 2) — the 2 is places, not a business rule.
        assert of(run(sheet("S", A1="=ROUND(B1,2)")),
                  "hardcoded_constant") == []


class TestEmptyReference:
    def test_pointing_at_a_blank_cell_is_flagged(self):
        found = of(run(sheet("S", A1="=B1*2")), "empty_reference")
        assert found and "B1" in found[0].evidence["empty"]

    def test_a_filled_reference_is_silent(self):
        assert of(run(sheet("S", A1="=B1*2", B1=5)), "empty_reference") == []

    def test_blanks_inside_a_range_are_expected(self):
        # A SUM over a range is meant to tolerate gaps.
        assert of(run(sheet("S", A1="=SUM(B1:B9)", B1=1, B2=2)),
                  "empty_reference") == []


class TestMixedTypes:
    def test_text_among_numbers_is_flagged(self):
        s = column("S", "B", ["Headcount", 14, 9, 6, 7, "TBC"])
        found = of(run(s), "mixed_types")
        assert found and "B6" in found[0].cells

    def test_the_heading_alone_is_not_a_mix(self):
        s = column("S", "B", ["Headcount", 14, 9, 6, 7, 5])
        assert of(run(s), "mixed_types") == []

    def test_a_text_column_is_not_judged(self):
        s = column("S", "B", ["a", "b", "c", "d", "e", "f"])
        assert of(run(s), "mixed_types") == []


class TestExternalLink:
    def test_a_link_to_another_workbook_is_flagged(self):
        found = of(run(sheet("S", A1="=[1]Other!B2")), "external_link")
        assert found and found[0].severity is Severity.MEDIUM

    def test_a_local_reference_is_silent(self):
        assert of(run(sheet("S", A1="=B2")), "external_link") == []


class TestCachedError:
    def test_it_is_skipped_without_calculated_values(self):
        # Silence must not read as "clean".
        r = run(sheet("S", A1=1), has_cached_values=False)
        assert "cached_error" not in r.checks_run
        assert any("cached_error" in s for s in r.skipped)
        assert any("Excel" in s for s in r.skipped)

    def test_it_runs_when_values_are_present(self):
        r = run(sheet("S", A1="#DIV/0!"), has_cached_values=True)
        found = of(r, "cached_error")
        assert found and found[0].evidence["error"] == "#DIV/0!"


class TestEveryCheckIsExercised:
    def test_all_registered_checks_appear_here(self):
        import re
        from pathlib import Path

        from sheetlint.checks import all_checks

        quoted = set(re.findall(r'"([a-z_]+)"', Path(__file__).read_text()))
        missing = [c.id for c in all_checks() if c.id not in quoted]
        assert not missing, f"checks with no assertions: {missing}"
