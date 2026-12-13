"""Pure helper functions for key figures (no Streamlit)."""

import numpy as np
import pandas as pd


def value_ago(series: pd.Series, ref: pd.Timestamp, days: int) -> float | None:
    """Return the last valid value at or before ``ref - days``.

    :param series: Time-indexed values.
    :param ref: Reference time.
    :param days: Days to go back.
    :return: Value or None.
    """
    if series is None or series.empty:
        return None
    s = series.dropna()
    s = s[s.index <= ref - pd.Timedelta(days=days)]
    return None if s.empty else float(s.iloc[-1])


def latest(series: pd.Series) -> float | None:
    """Return the last valid value of a series.

    :param series: Values.
    :return: Value or None.
    """
    if series is None:
        return None
    s = series.dropna()
    return None if s.empty else s.iloc[-1]


def gaps(index: pd.DatetimeIndex, min_gap: pd.Timedelta) -> pd.DataFrame:
    """Find gaps between consecutive timestamps.

    :param index: Timestamps (any order).
    :param min_gap: Minimum gap length.
    :return: DataFrame with German columns ``Von``, ``Bis``, ``Dauer``.
    """
    idx = pd.DatetimeIndex(np.sort(index.to_numpy()))
    if len(idx) < 2:
        return pd.DataFrame(columns=["Von", "Bis", "Dauer"])
    diff = pd.Series(idx[1:] - idx[:-1])
    mask = (diff > min_gap).to_numpy()
    return pd.DataFrame({"Von": idx[:-1][mask], "Bis": idx[1:][mask], "Dauer": diff[mask].to_numpy()})
