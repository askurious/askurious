"""The column letters of the small Excel writer (app/xlsx.py). Code quality follow-up 2026-12-04, F3: a negative
column number used to loop forever (-2 and below); it is refused now."""
import pytest

from app import xlsx


@pytest.mark.parametrize(("n", "letters"), [(0, "A"), (1, "B"), (25, "Z"), (26, "AA"), (27, "AB"), (51, "AZ"),
                                             (52, "BA"), (701, "ZZ"), (702, "AAA"), (16383, "XFD")])
def test_column_letters(n, letters):
    assert xlsx.column(n) == letters


@pytest.mark.parametrize("n", [-1, -2, -27, -10**6])
def test_negative_column_is_refused_instead_of_looping(n):
    with pytest.raises(ValueError, match="no column"):
        xlsx.column(n)
