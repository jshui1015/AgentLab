"""Deterministic checks for explicit percentage totals in Markdown reports."""
from decimal import Decimal
import re


_SEPARATOR = re.compile(r":?-{3,}:?")
_PERCENT = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*[%％]")
_TOTAL = re.compile(r"(?:grand\s+total|total|合计|总计)", re.IGNORECASE)


def _tables(content):
    table = []
    for line in content.splitlines():
        line = line.strip()
        if line.startswith("|") and line.endswith("|"):
            table.append([cell.strip().strip("*_`").strip() for cell in line[1:-1].split("|")])
        elif table:
            yield table
            table = []
    if table:
        yield table


def allocation_defects(path, content):
    """Check additive share columns with one explicit 100% total per table."""
    defects = []
    for table in _tables(content):
        if len(table) < 4 or not all(_SEPARATOR.fullmatch(cell) for cell in table[1]):
            continue
        rows = table[2:]
        if any(len(row) != len(table[0]) for row in rows):
            continue
        total_rows = [row for row in rows if any(_TOTAL.fullmatch(cell) for cell in row)]
        if len(total_rows) != 1:
            continue
        total = total_rows[0]
        for index, cell in enumerate(total):
            match = _PERCENT.fullmatch(cell)
            if not match or Decimal(match[1]) != 100:
                continue
            weights = [_PERCENT.fullmatch(row[index]) for row in rows if row is not total]
            if not all(weights):
                continue
            values = [Decimal(weight[1]) for weight in weights]
            actual = sum(values)
            rounding = sum(Decimal("0.5").scaleb(value.as_tuple().exponent) for value in values)
            if abs(actual - 100) > min(rounding, Decimal("1")):
                column = table[0][index]
                defects.append({"command": f"Recalculate {column} in the final Markdown table",
                                "expected": "Listed percentages sum to the declared total of 100%",
                                "actual": f"{column} adds up to {actual}% (declared 100%)",
                                "files": [path]})
    return defects
