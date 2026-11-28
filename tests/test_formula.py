"""The tokeniser and the R1C1 shape, which every consistency check rests on."""

from __future__ import annotations

import pytest

from sheetlint.formula import (
    column_to_index,
    index_to_column,
    is_error,
    parse,
)


def shape(formula: str, at: str) -> str:
    letters = "".join(c for c in at if c.isalpha())
    row = int("".join(c for c in at if c.isdigit()))
    return parse(formula, at_col=column_to_index(letters), at_row=row).shape


class TestColumnMaths:
    @pytest.mark.parametrize("letters,index", [
        ("A", 1), ("Z", 26), ("AA", 27), ("AZ", 52), ("BA", 53), ("ZZ", 702),
    ])
    def test_round_trip(self, letters, index):
        assert column_to_index(letters) == index
        assert index_to_column(index) == letters

    def test_case_insensitive(self):
        assert column_to_index("ab") == column_to_index("AB")


class TestShape:
    def test_a_formula_copied_down_keeps_its_shape(self):
        # This is the whole basis of the consistency checks.
        assert shape("=A2*B2", "C2") == shape("=A3*B3", "C3")

    def test_a_slipped_reference_changes_the_shape(self):
        assert shape("=A4*B5", "C4") != shape("=A2*B2", "C2")

    def test_a_formula_copied_across_keeps_its_shape(self):
        assert shape("=B1*2", "C1") == shape("=C1*2", "D1")

    def test_absolute_references_stay_absolute(self):
        # $F$1 means the same cell everywhere, so it must not be relativised.
        s2 = shape("=A2*$F$1", "C2")
        s3 = shape("=A3*$F$1", "C3")
        assert s2 == s3
        assert "R1C6" in s2

    def test_a_mixed_reference_relativises_only_the_loose_half(self):
        s = shape("=A$1", "C3")
        assert "R1" in s and "C[-2]" in s

    def test_literals_stay_in_the_shape(self):
        # Two formulas differing only by a hand-edited number are not the same.
        assert shape("=A2*1.18", "C2") != shape("=A3*1.21", "C3")

    def test_a_non_formula_has_no_shape(self):
        assert parse(42, at_col=1, at_row=1).shape == ""
        assert parse("plain text", at_col=1, at_row=1).shape == ""


class TestReferenceDetection:
    def test_function_names_are_not_read_as_cells(self):
        # LOG10( would otherwise parse as column LOG, row 10.
        p = parse("=LOG10(A9)", at_col=5, at_row=9)
        assert [r.a1() for r in p.references] == ["A9"]
        assert p.functions == ["LOG10"]

    def test_text_inside_quotes_is_not_a_reference(self):
        p = parse('=IF(A1="B2","yes","no")', at_col=3, at_row=1)
        assert [r.a1() for r in p.references] == ["A1"]

    def test_ranges_are_paired(self):
        p = parse("=SUM(A1:A10)", at_col=2, at_row=1)
        assert len(p.ranges) == 1
        start, end = p.ranges[0]
        assert (start.a1(), end.a1()) == ("A1", "A10")

    def test_sheet_qualified_references(self):
        p = parse("=Other!B7", at_col=1, at_row=1)
        assert p.references[0].sheet == "Other"
        assert p.refers_to_other_sheet()

    def test_quoted_sheet_names(self):
        p = parse("='My Sheet'!B7", at_col=1, at_row=1)
        assert p.references[0].sheet == "'My Sheet'"

    def test_external_workbook_links_are_flagged(self):
        assert parse("=[1]Sheet1!A1", at_col=1, at_row=1).external
        assert not parse("=A1", at_col=2, at_row=1).external


class TestNumbersAndFunctions:
    def test_literals_are_collected(self):
        assert parse("=A1*1.18+5", at_col=2, at_row=1).numbers == ["1.18", "5"]

    def test_row_numbers_are_not_literals(self):
        # A1's "1" belongs to the reference, not to the arithmetic.
        assert parse("=A1+B2", at_col=3, at_row=1).numbers == []

    def test_volatile_functions_are_named(self):
        assert parse("=TODAY()", at_col=1, at_row=1).volatile == ["TODAY"]
        assert parse("=OFFSET(A1,1,1)", at_col=3, at_row=1).volatile == ["OFFSET"]

    def test_ordinary_functions_are_not_volatile(self):
        assert parse("=SUM(A1:A5)", at_col=2, at_row=1).volatile == []


class TestErrorLiterals:
    @pytest.mark.parametrize("value", ["#REF!", "#DIV/0!", "#N/A", "#value!"])
    def test_recognised(self, value):
        assert is_error(value) == value.strip().upper()

    @pytest.mark.parametrize("value", ["fine", 42, None, "", "#hashtag"])
    def test_not_recognised(self, value):
        assert is_error(value) is None
