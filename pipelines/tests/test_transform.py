"""Unit tests for the Silver layer."""

import pandas as pd

from silver.transform import _parse_times


def test_whole_second_times_are_kept():
    """Regression: a time without decimals was lost when other rows had them."""
    times = _parse_times(pd.Series(["2026-01-08T21:36:58.123456+00:00", "2026-01-08T21:36:58+00:00"]))
    assert times.notna().all()


def test_missing_and_invalid_times_become_empty():
    assert _parse_times(pd.Series([None, "not a date"])).isna().all()
