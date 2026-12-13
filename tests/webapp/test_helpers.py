"""Unit tests of the pure helpers of the web app (state, metrics, formatting)."""

import pandas as pd
import pytest

from fritzboxmonitoring.webapp import metrics, state, ui


TS = pd.Timestamp


class TestPresets:
    def test_default_is_90_days(self):
        assert state.DEFAULT_PRESET == "90 Tage"
        assert state.PRESETS == ["7 Tage", "30 Tage", "90 Tage", "1 Jahr", "Alles", "Benutzerdefiniert"]

    @pytest.mark.parametrize(("preset", "days"), [("7 Tage", 7), ("30 Tage", 30), ("90 Tage", 90), ("1 Jahr", 365)])
    def test_relative_presets(self, preset, days):
        first, last = TS("2020-01-01"), TS("2026-06-30 12:00")
        start, end = state.preset_range(preset, first, last)
        assert start == TS("2026-06-30") - pd.Timedelta(days=days - 1)
        assert end == TS("2026-06-30 23:59:59.999999999")

    def test_all(self):
        first, last = TS("2023-07-02 10:12"), TS("2026-06-30 12:00")
        assert state.preset_range("Alles", first, last)[0] == TS("2023-07-02")

    def test_custom(self):
        start, end = state.preset_range(
            "Benutzerdefiniert",
            TS("2020-01-01"),
            TS("2026-06-30"),
            custom=(pd.Timestamp("2026-03-01"), TS("2026-03-31")),
        )
        assert start == TS("2026-03-01")
        assert end == TS("2026-03-31 23:59:59.999999999")

    def test_custom_without_value_falls_back(self):
        start, _ = state.preset_range("Benutzerdefiniert", TS("2020-01-01"), TS("2026-06-30"), custom=None)
        assert start == TS("2026-06-30") - pd.Timedelta(days=89)

    def test_unknown_preset_falls_back_to_default(self):
        start, _ = state.preset_range("???", TS("2020-01-01"), TS("2026-06-30"))
        assert start == TS("2026-06-30") - pd.Timedelta(days=89)


class TestFilterDf:
    def _df(self):
        idx = pd.date_range("2026-01-01", periods=10, freq="1D")
        return pd.DataFrame({"a": range(10)}, index=idx)

    def test_inclusive_whole_end_day(self):
        out = state.filter_df(self._df(), (TS("2026-01-03"), TS("2026-01-05 23:59:59.999999999")))
        assert list(out["a"]) == [2, 3, 4]

    def test_series(self):
        out = state.filter_df(self._df()["a"], (TS("2026-01-09"), TS("2026-01-31")))
        assert list(out) == [8, 9]

    def test_unsorted_index(self):
        df = self._df().iloc[::-1]
        assert len(state.filter_df(df, (TS("2026-01-01"), TS("2026-01-02 23:59")))) == 2

    def test_empty_and_non_datetime(self):
        empty = pd.DataFrame(columns=["a"])
        assert state.filter_df(empty, (TS("2026-01-01"), TS("2026-01-02"))).empty
        flat = pd.DataFrame({"a": [1, 2]})
        assert state.filter_df(flat, (TS("2026-01-01"), TS("2026-01-02"))).equals(flat)

    def test_none_range_returns_input(self, monkeypatch):
        monkeypatch.setattr(state, "get_range", lambda: None)
        df = self._df()
        assert state.filter_df(df) is df

    def test_uses_session_range(self, monkeypatch):
        monkeypatch.setattr(state, "get_range", lambda: (TS("2026-01-10"), TS("2026-01-11")))
        assert len(state.filter_df(self._df())) == 1


class TestResolveFreq:
    @pytest.mark.parametrize(("choice", "expected"), [("Roh", "1h"), ("1 h", "1h"), ("6 h", "6h"), ("1 Tag", "1D")])
    def test_fixed(self, choice, expected):
        assert state.resolve_freq(choice, TS("2026-01-01"), TS("2026-06-01")) == expected

    @pytest.mark.parametrize(("days", "expected"), [(7, "1h"), (60, "6h"), (400, "1D")])
    def test_auto(self, days, expected):
        start = TS("2026-01-01")
        assert state.resolve_freq("Automatisch", start, start + pd.Timedelta(days=days)) == expected


class TestBounds:
    def test_bounds_from_metadata(self):
        class Fake:
            metadata = pd.DataFrame({"epoch": [1, 2]}, index=pd.DatetimeIndex(["2026-01-01 10:00", "2026-02-01 11:00"]))
            dsl_connection = pd.DataFrame()

        assert state.data_bounds(Fake()) == (TS("2026-01-01 10:00"), TS("2026-02-01 11:00"))

    def test_bounds_without_data(self):
        class Fake:
            metadata = pd.DataFrame()
            dsl_connection = pd.DataFrame()

        first, last = state.data_bounds(Fake())
        assert first <= last


class TestMetrics:
    def test_value_ago(self):
        s = pd.Series([1.0, 2.0, 3.0], index=pd.to_datetime(["2026-01-01", "2026-01-20", "2026-02-01"]))
        assert metrics.value_ago(s, TS("2026-02-01"), 30) == 1.0
        assert metrics.value_ago(s, TS("2026-02-01"), 5) == 2.0
        assert metrics.value_ago(s, TS("2026-02-01"), 100) is None
        assert metrics.value_ago(pd.Series(dtype=float), TS("2026-02-01"), 5) is None

    def test_latest(self):
        assert metrics.latest(pd.Series([1.0, None])) == 1.0
        assert metrics.latest(pd.Series(dtype=float)) is None

    def test_gaps(self):
        idx = pd.to_datetime(["2026-01-01 00:00", "2026-01-01 12:00", "2026-01-05 00:00", "2026-01-05 01:00"])
        g = metrics.gaps(idx, pd.Timedelta("1D"))
        assert len(g) == 1
        assert g.iloc[0]["Von"] == TS("2026-01-01 12:00")
        assert g.iloc[0]["Bis"] == TS("2026-01-05")
        assert metrics.gaps(pd.DatetimeIndex([]), pd.Timedelta("1D")).empty


class TestFormatting:
    @pytest.mark.parametrize(
        ("value", "digits", "expected"),
        [(1234.567, 1, "1.234,6"), (0.5, 2, "0,50"), (3, 0, "3"), (None, 1, "\u2013"), (float("nan"), 1, "\u2013")],
    )
    def test_de(self, value, digits, expected):
        assert ui.de(value, digits) == expected

    def test_de_unit(self):
        assert ui.de(97.5, 1, "%") == "97,5 %"

    def test_duration(self):
        assert ui.fmt_duration(pd.Timedelta(hours=26, minutes=5)) == "1 d 2 h 5 min"
        assert ui.fmt_duration(pd.Timedelta(minutes=3, seconds=4)) == "3 min 4 s"
        assert ui.fmt_duration(None) == "\u2013"
