"""Tests for analysis.devicelog module."""

import gzip
import re

import pandas as pd
import pytest

from fritzboxmonitoring.analysis.parsers.devicelog import DeviceLogAnalyzer, window_availability


SAMPLE_LOG_LINES = [
    "16.03.23 22:00:10 DSL antwortet nicht (Keine DSL-Synchronisierung).",
    "16.03.23 22:01:30 DSL-Synchronisierung beginnt (Training).",
    "16.03.23 22:02:45 DSL ist verfügbar (DSL-Synchronisierung besteht mit 50000/10000 kbit/s).",
    "16.03.23 22:03:00 Internetverbindung wurde erfolgreich hergestellt.",
    "17.03.23 08:15:00 Anmeldung am WLAN wurde abgewiesen.",
    "17.03.23 10:00:00 DSL antwortet nicht (Keine DSL-Synchronisierung).",
    "17.03.23 10:05:00 Internetverbindung wurde erfolgreich hergestellt.",
]


def test_parse_lines():
    analyzer = DeviceLogAnalyzer(SAMPLE_LOG_LINES)
    assert len(analyzer.entries) == 7


def test_deduplication():
    """Duplicate lines are removed."""
    lines = SAMPLE_LOG_LINES + SAMPLE_LOG_LINES  # doubled
    analyzer = DeviceLogAnalyzer(lines)
    assert len(analyzer.entries) == 7


def test_get_sync_loss_event_series():
    """Simple event series matching notebook logic."""
    analyzer = DeviceLogAnalyzer(SAMPLE_LOG_LINES)
    df = analyzer.get_sync_loss_event_series()
    assert not df.empty
    assert "event" in df.columns
    # Only "DSL antwortet nicht (Keine DSL-Synchronisierung)" matches
    assert len(df) == 2
    assert df["event"].sum() == 2


def test_get_weekday_hour_counts():
    """Weekday x Hour heatmap data."""
    analyzer = DeviceLogAnalyzer(SAMPLE_LOG_LINES)
    pivot = analyzer.get_weekday_hour_counts()
    assert not pivot.empty
    # Should have 7 columns (Mon-Sun) and hours as index
    assert pivot.shape[1] == 7
    assert pivot.sum().sum() == 2  # 2 sync loss events total


def test_get_sync_loss_intervals():
    """Duration pairing: DSL lost → internet connected."""
    analyzer = DeviceLogAnalyzer(SAMPLE_LOG_LINES)
    intervals = analyzer.get_sync_loss_intervals()
    assert not intervals.empty
    assert "duration" in intervals.columns
    # First: 22:00:10 → 22:03:00 = 170 sec
    assert intervals.iloc[0]["duration"].total_seconds() == 170.0
    # Second: 10:00:00 → 10:05:00 = 300 sec
    assert intervals.iloc[1]["duration"].total_seconds() == 300.0


def test_get_duration_per_period():
    """Weekly duration sum."""
    analyzer = DeviceLogAnalyzer(SAMPLE_LOG_LINES)
    weekly = analyzer.get_duration_per_period("1W")
    assert not weekly.empty
    total = weekly.sum().total_seconds()
    assert total == 470.0  # 170 + 300


def test_get_availability_stats():
    """Availability/SLA calculation."""
    analyzer = DeviceLogAnalyzer(SAMPLE_LOG_LINES)
    stats = analyzer.get_availability_stats()
    assert "availability_pct" in stats
    assert stats["availability_pct"] < 100.0
    assert stats["total_outage_hours"] > 0


def test_availability_span_is_full_log_span():
    """Bug: the span is first..last log entry (any message), not first..last sync-loss event."""
    lines = [
        "01.03.23 00:00:00 Anmeldung an der Benutzeroberfläche",
        "01.03.23 12:00:00 DSL antwortet nicht (Keine DSL-Synchronisierung).",
        "01.03.23 12:30:00 Internetverbindung wurde erfolgreich hergestellt.",
        "02.03.23 00:00:00 Anmeldung an der Benutzeroberfläche",
    ]
    stats = DeviceLogAnalyzer(lines).get_availability_stats()
    assert stats["timespan_hours"] == pytest.approx(24.0)
    assert stats["total_outage_hours"] == pytest.approx(0.5)
    assert stats["availability_pct"] == pytest.approx(100 * (1 - 0.5 / 24))


def test_availability_no_events_uses_log_span():
    stats = DeviceLogAnalyzer(["01.03.23 00:00:00 x", "02.03.23 00:00:00 y"]).get_availability_stats()
    assert stats["timespan_hours"] == pytest.approx(24.0)
    assert stats["availability_pct"] == 100.0


class TestAvailabilityPerPeriod:
    LINES = (
        "01.01.24 00:00:00 start",
        "31.01.24 23:30:00 DSL antwortet nicht (Keine DSL-Synchronisierung).",
        "01.02.24 00:30:00 Internetverbindung wurde erfolgreich hergestellt.",
        "15.02.24 12:00:00 DSL antwortet nicht (Keine DSL-Synchronisierung).",
        "15.02.24 13:00:00 Internetverbindung wurde erfolgreich hergestellt.",
        "01.03.24 00:00:00 end",
    )

    def test_monthly_split_proportionally(self):
        df = DeviceLogAnalyzer(self.LINES).get_availability_per_period("ME")
        assert list(df.columns) == ["observed_hours", "outage_hours", "availability_pct", "outages"]
        assert len(df) == 2
        jan, feb = df.iloc[0], df.iloc[1]
        # outage 23:30 -> 00:30 is split 0.5h / 0.5h at the border
        assert jan["outage_hours"] == pytest.approx(0.5)
        assert feb["outage_hours"] == pytest.approx(1.5)
        assert jan["outages"] == 1  # counted in the period of its begin
        assert feb["outages"] == 1
        assert jan["observed_hours"] == pytest.approx(31 * 24 - 0.0, abs=1.0)
        assert feb["availability_pct"] == pytest.approx(100 * (1 - 1.5 / feb["observed_hours"]))

    def test_yearly(self):
        df = DeviceLogAnalyzer(self.LINES).get_availability_per_period("YE")
        assert len(df) == 1
        assert df["outage_hours"].iloc[0] == pytest.approx(2.0)
        assert df["outages"].iloc[0] == 2

    def test_empty_log(self):
        df = DeviceLogAnalyzer([]).get_availability_per_period("ME")
        assert df.empty
        assert "availability_pct" in df.columns

    def test_log_span(self):
        a = DeviceLogAnalyzer(self.LINES)
        assert a.get_log_span() == (pd.Timestamp("2024-01-01"), pd.Timestamp("2024-03-01"))
        assert DeviceLogAnalyzer([]).get_log_span() is None


def test_get_daily_event_counts():
    analyzer = DeviceLogAnalyzer(SAMPLE_LOG_LINES)
    daily = analyzer.get_daily_event_counts()
    assert not daily.empty
    assert len(daily) == 2


def test_from_gzip(tmp_path):
    gz_path = tmp_path / "test.log.gz"
    with gzip.open(gz_path, "wt", encoding="utf-8") as f:
        f.write("\n".join(SAMPLE_LOG_LINES))
    analyzer = DeviceLogAnalyzer.from_gzip(gz_path)
    assert len(analyzer.entries) == 7


def test_filter_by_pattern():
    analyzer = DeviceLogAnalyzer(SAMPLE_LOG_LINES)
    pattern = re.compile(r"WLAN")
    results = analyzer.filter_by_pattern(pattern)
    assert len(results) == 1


class TestWindowAvailability:
    """Availability of an arbitrary window."""

    @staticmethod
    def _outages(*rows):
        return pd.DataFrame(
            {
                "begin": [pd.Timestamp(b) for b, _ in rows],
                "end": [pd.Timestamp(e) for _, e in rows],
            }
        )

    def test_window_availability(self):
        span = (pd.Timestamp("2026-01-01"), pd.Timestamp("2026-01-31"))
        out = self._outages(("2026-01-10 00:00", "2026-01-10 10:00"))
        res = window_availability(span, out, pd.Timestamp("2026-01-01"), pd.Timestamp("2026-01-11"))
        assert res["observed_hours"] == pytest.approx(240)
        assert res["outage_hours"] == pytest.approx(10)
        assert res["availability_pct"] == pytest.approx(100 * 230 / 240)
        assert res["outages"] == 1

    def test_window_availability_clips_to_span(self):
        span = (pd.Timestamp("2026-01-05"), pd.Timestamp("2026-01-06"))
        out = pd.DataFrame({"begin": [], "end": []})
        res = window_availability(span, out, pd.Timestamp("2026-01-01"), pd.Timestamp("2026-02-01"))
        assert res["observed_hours"] == pytest.approx(24)
        assert res["availability_pct"] == 100.0

    def test_window_availability_no_overlap(self):
        span = (pd.Timestamp("2026-01-05"), pd.Timestamp("2026-01-06"))
        start, end = pd.Timestamp("2026-03-01"), pd.Timestamp("2026-04-01")
        assert window_availability(span, pd.DataFrame(), start, end) is None
        assert window_availability(None, pd.DataFrame(), start, end) is None

    def test_count_by_overlap_vs_begin(self):
        span = (pd.Timestamp("2026-01-01"), pd.Timestamp("2026-01-31"))
        out = self._outages(("2026-01-09 20:00", "2026-01-10 02:00"))
        start, end = pd.Timestamp("2026-01-10"), pd.Timestamp("2026-01-20")
        overlap = window_availability(span, out, start, end)
        begin = window_availability(span, out, start, end, count_by="begin")
        assert overlap["outages"] == 1
        assert begin["outages"] == 0
        assert overlap["outage_hours"] == begin["outage_hours"] == pytest.approx(2)
