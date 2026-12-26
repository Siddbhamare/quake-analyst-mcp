"""Do two results hold the same rows? Column names and row order do not matter, and neither does 75.80001."""

import datetime
import decimal


def normal(value):
    if isinstance(value, bool):
        return str(value)  # otherwise True would equal 1
    if isinstance(value, int | float | decimal.Decimal):
        return round(float(value), 2)
    if isinstance(value, datetime.date):  # a datetime is a kind of date
        return value.isoformat()
    if isinstance(value, str):
        return value.removesuffix("T00:00:00")  # date_trunc() returns a day as its midnight
    return value


def same_rows(actual, expected, extra_columns=False) -> bool:
    """With extra_columns, a returned row may hold more values than the expected one."""
    left = [[normal(value) for value in row] for row in actual]
    for row in expected:
        wanted = [normal(value) for value in row]
        match = next(
            (r for r in left if (extra_columns or len(r) == len(wanted)) and all(v in r for v in wanted)),
            None,
        )
        if match is None:
            return False
        left.remove(match)
    return not left
