"""Reading Excel formulas well enough to compare them with their neighbours.

The single most valuable thing a spreadsheet auditor can do is notice that one
cell in a column of two hundred does something different from the other
hundred and ninety-nine. Doing that requires comparing formulas by *shape*
rather than by text, because ``=A2*B2`` and ``=A3*B3`` are the same formula
copied down, while ``=A4*B5`` is a mistake that looks almost identical.

So every formula is normalised to relative R1C1 form, measured from the cell it
sits in:

    C2: =A2*B2   ->   =R[0]C[-2]*R[0]C[-1]
    C3: =A3*B3   ->   =R[0]C[-2]*R[0]C[-1]      same shape, fine
    C4: =A4*B5   ->   =R[0]C[-2]*R[1]C[-1]      different shape, flagged

Absolute references keep their absolute form, since ``$B$1`` genuinely means
the same cell everywhere and should not be relativised away.

This is a tokeniser, not a full Excel grammar. It finds references, ranges,
function names, literals and external links, which is what the checks need. It
does not evaluate anything, and it does not try to understand array formulas or
LAMBDA. Where it cannot be confident it reports nothing rather than guessing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

#: A1-style reference, optionally sheet-qualified and optionally absolute.
#: The lookarounds stop ``LOG10(`` being read as column LOG row 10, and stop a
#: reference being found inside a longer identifier.
_REF = re.compile(
    r"(?<![A-Za-z0-9_$])"
    r"(?:(?P<sheet>'[^']+'|[A-Za-z0-9_.\u00c0-\uffff]+)!)?"
    r"(?P<cabs>\$?)(?P<col>[A-Za-z]{1,3})"
    r"(?P<rabs>\$?)(?P<row>[1-9][0-9]{0,6})"
    r"(?![A-Za-z0-9_(])"
)

_FUNC = re.compile(r"(?<![A-Za-z0-9_.])([A-Za-z][A-Za-z0-9_.]*)\s*\(")

#: Numeric literal not glued to a reference.
_NUMBER = re.compile(r"(?<![A-Za-z0-9_$.\]])(\d+\.?\d*)(?![A-Za-z0-9_(])")

_STRING = re.compile(r'"[^"]*"')

#: ``[1]Sheet1!A1`` or ``'C:\dir\[book.xlsx]Sheet'!A1`` — a link to another file.
_EXTERNAL = re.compile(r"\[[^\]]+\]")

#: Functions whose value can change without any input changing, which makes a
#: workbook impossible to reconcile against a saved copy.
VOLATILE = {
    "NOW", "TODAY", "RAND", "RANDBETWEEN", "RANDARRAY",
    "OFFSET", "INDIRECT", "CELL", "INFO",
}

#: Error literals Excel caches in a cell.
ERRORS = {"#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NULL!", "#NUM!",
          "#SPILL!", "#CALC!", "#GETTING_DATA"}


def column_to_index(col: str) -> int:
    """``A`` -> 1, ``Z`` -> 26, ``AA`` -> 27."""
    n = 0
    for ch in col.upper():
        n = n * 26 + (ord(ch) - 64)
    return n


def index_to_column(idx: int) -> str:
    out = ""
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        out = chr(65 + rem) + out
    return out


@dataclass(frozen=True)
class Reference:
    """One cell reference inside a formula."""

    sheet: str | None
    col: int
    row: int
    col_absolute: bool
    row_absolute: bool
    text: str

    def a1(self) -> str:
        return f"{index_to_column(self.col)}{self.row}"


@dataclass
class Parsed:
    """What a formula is made of."""

    formula: str
    shape: str
    references: list[Reference] = field(default_factory=list)
    ranges: list[tuple[Reference, Reference]] = field(default_factory=list)
    functions: list[str] = field(default_factory=list)
    numbers: list[str] = field(default_factory=list)
    external: bool = False

    @property
    def volatile(self) -> list[str]:
        return sorted({f for f in self.functions if f.upper() in VOLATILE})

    def refers_to_other_sheet(self) -> bool:
        return any(r.sheet for r in self.references)


def parse(formula: str, *, at_col: int, at_row: int) -> Parsed:
    """Tokenise ``formula`` as it appears in the cell at (``at_col``, ``at_row``)."""
    if not isinstance(formula, str) or not formula.startswith("="):
        return Parsed(formula=str(formula), shape="")

    # Strings must not be scanned for references: "A1" is text, not a cell.
    masked = _STRING.sub(lambda m: "\x00" * len(m.group(0)), formula)

    refs: list[Reference] = []
    pieces: list[str] = []
    last = 0
    for m in _REF.finditer(masked):
        pieces.append(masked[last:m.start()])
        ref = Reference(
            sheet=(m.group("sheet") or None),
            col=column_to_index(m.group("col")),
            row=int(m.group("row")),
            col_absolute=m.group("cabs") == "$",
            row_absolute=m.group("rabs") == "$",
            text=m.group(0),
        )
        refs.append(ref)
        pieces.append(_relative(ref, at_col, at_row))
        last = m.end()
    pieces.append(masked[last:])

    shape = "".join(pieces)
    # Literal numbers differ between copies of the same formula only when one
    # has been hand-edited, so they stay in the shape.
    return Parsed(
        formula=formula,
        shape=shape,
        references=refs,
        ranges=_ranges(masked, refs),
        functions=[m.group(1) for m in _FUNC.finditer(masked)],
        numbers=[m.group(1) for m in _NUMBER.finditer(masked)],
        external=bool(_EXTERNAL.search(formula)),
    )


def _relative(ref: Reference, at_col: int, at_row: int) -> str:
    """Render a reference relative to the cell holding the formula."""
    sheet = f"{ref.sheet}!" if ref.sheet else ""
    col = (f"C{ref.col}" if ref.col_absolute
           else f"C[{ref.col - at_col}]")
    row = (f"R{ref.row}" if ref.row_absolute
           else f"R[{ref.row - at_row}]")
    return f"{sheet}{row}{col}"


def _ranges(masked: str, refs: list[Reference]) -> list[tuple[Reference, Reference]]:
    """Pair up references that a colon joins into a range."""
    out: list[tuple[Reference, Reference]] = []
    spans = [(m.start(), m.end()) for m in _REF.finditer(masked)]
    for i in range(len(spans) - 1):
        between = masked[spans[i][1]:spans[i + 1][0]]
        if between.strip() == ":":
            out.append((refs[i], refs[i + 1]))
    return out


def is_error(value) -> str | None:
    """The error literal in a cached value, if it is one."""
    if isinstance(value, str) and value.strip().upper() in ERRORS:
        return value.strip().upper()
    return None
