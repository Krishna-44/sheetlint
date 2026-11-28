"""Build the sample workbook.

Every error below is planted deliberately and commented with the check it
should trigger. The rest of the sheet is arithmetically consistent, so anything
the tool reports that is not listed here is a false positive worth fixing.

    python samples/generate.py
"""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent
OUT = HERE / "quarterly-margin.xlsx"

wb = Workbook()

# --------------------------------------------------------------------------- #
# Sheet 1 — a product margin model, the shape every small business has
# --------------------------------------------------------------------------- #
ws = wb.active
ws.title = "Margin"

ws.append(["Product", "Units", "Unit cost", "Unit price", "Revenue",
           "Cost", "Gross margin", "Margin %"])

products = [
    ("Widget A",  1200, 12.50, 19.99),
    ("Widget B",   840, 23.00, 34.50),
    ("Widget C",  2310,  4.75,  8.25),
    ("Widget D",   415, 56.00, 79.00),
    ("Widget E",  1875,  9.20, 14.75),
    ("Widget F",   620, 31.40, 48.00),
    ("Widget G",  1140, 17.80, 26.90),
    ("Widget H",   990, 11.25, 18.40),
]
for i, (name, units, cost, price) in enumerate(products, start=2):
    ws.cell(i, 1, name)
    ws.cell(i, 2, units)
    ws.cell(i, 3, cost)
    ws.cell(i, 4, price)
    ws.cell(i, 5, f"=B{i}*D{i}")          # revenue
    ws.cell(i, 6, f"=B{i}*C{i}")          # cost
    ws.cell(i, 7, f"=E{i}-F{i}")          # gross margin
    ws.cell(i, 8, f"=G{i}/E{i}")          # margin %

# PLANTED — inconsistent_formula: row 5 multiplies by the wrong row's price.
ws["E5"] = "=B5*D6"
# PLANTED — overwritten_formula: someone typed over the margin before a meeting.
ws["G8"] = 9100
# PLANTED — hardcoded_constant: a tax rate written into the formula.
ws["I1"] = "Revenue incl. tax"
for i in range(2, 10):
    ws.cell(i, 9, f"=E{i}*1.18")
# PLANTED — range_shortfall: the total stops at row 8, but row 9 has data.
ws["A10"] = "Total"
ws["E10"] = "=SUM(E2:E8)"
ws["F10"] = "=SUM(F2:F9)"                 # this one is correct
# PLANTED — volatile_function
ws["A12"] = "Report generated"
ws["B12"] = "=TODAY()"
# PLANTED — empty_reference: B14 was never filled in.
ws["A13"] = "Target margin"
ws["C13"] = "=E10*B14"

# --------------------------------------------------------------------------- #
# Sheet 2 — a headcount tab with hidden rows and a broken reference
# --------------------------------------------------------------------------- #
hc = wb.create_sheet("Headcount")
hc.append(["Team", "Headcount", "Cost per head", "Total"])
teams = [("Engineering", 14, 95000), ("Sales", 9, 72000),
         ("Support", 6, 48000), ("Contractors", 4, 61000),
         ("Operations", 7, 55000)]
for i, (team, heads, cost) in enumerate(teams, start=2):
    hc.cell(i, 1, team)
    hc.cell(i, 2, heads)
    hc.cell(i, 3, cost)
    hc.cell(i, 4, f"=B{i}*C{i}")
# PLANTED — hidden_row_in_range: contractors hidden but still in the total.
hc.row_dimensions[5].hidden = True
hc["A8"] = "Total"
hc["D8"] = "=SUM(D2:D6)"
# PLANTED — broken_reference: a column was deleted out from under this.
hc["A10"] = "Last year"
hc["D10"] = "=D8-#REF!"
# PLANTED — mixed_types: a note typed into a numeric column.
hc["B7"] = "TBC"
hc["A7"] = "Interns"

# --------------------------------------------------------------------------- #
# Sheet 3 — a small circular reference
# --------------------------------------------------------------------------- #
cz = wb.create_sheet("Bonus")
cz["A1"] = "Profit before bonus"
cz["B1"] = 250000
cz["A2"] = "Bonus pool"
cz["A3"] = "Profit after bonus"
# PLANTED — circular_reference: B2 and B3 each need the other.
cz["B2"] = "=B3*0.1"
cz["B3"] = "=B1-B2"

wb.save(OUT)
print(f"wrote {OUT.name}")
print(f"  sheets: {', '.join(s.title for s in wb.worksheets)}")
