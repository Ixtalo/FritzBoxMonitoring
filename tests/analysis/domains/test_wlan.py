"""Tests for analysis.wlan module.

Fixtures use the REAL data structure: {"data": {"24ghz": {...}, "scanlist": [...]}}
NOT the wrong {"pid_chan": {"data": {...}}} structure.
"""

from datetime import datetime

from fritzboxmonitoring.analysis.domains.wlan import (
    extract_airtime,
    extract_channels,
    extract_neighbor_count,
    extract_neighbors,
    parse_airtime_csv,
)


def _make_airtime_csv(timestamp: int, interval: int, count: int) -> str:
    """Create a synthetic airtime CSV string for testing."""
    # Format: "timestamp,interval,count,rx:tx,rx:tx,..."
    pairs = [f"{10 + j}:{5 + j}" for j in range(count)]
    return f"{timestamp},{interval},{count},{','.join(pairs)}"


class TestAirtime:
    """Tests for airtime parsing."""

    def test_parse_airtime_csv_valid(self):
        """Valid CSV string is parsed correctly."""
        csv = "1704110400,60,3,10:5,20:10,30:15"
        series = parse_airtime_csv(csv)
        assert series is not None
        assert len(series) == 3
        # FritzBox lists the NEWEST value first; the series is returned in ascending time order.
        # (10+5)/2=7.5→8, (20+10)/2=15, (30+15)/2=22.5→22
        assert series.iloc[-1] == 8  # round((10+5)/2), newest
        assert series.iloc[1] == 15
        assert series.iloc[0] == 22  # round((30+15)/2), oldest
        assert series.index.is_monotonic_increasing

    def test_parse_airtime_csv_too_short(self):
        """CSV with less than 4 parts returns None."""
        assert parse_airtime_csv("1,2,3") is None

    def test_parse_airtime_csv_empty(self):
        """Empty string returns None."""
        assert parse_airtime_csv("") is None


class TestExtractors:
    """Pure extractor functions."""

    def test_extract_channels_both_formats(self):
        entries = {
            "chan_environment.json": {
                "data": {
                    "channelSelectMode": "auto",
                    "24ghz": {"usedChannels": {"0": 1}},
                    "5ghz": {"usedChannel": 36},
                }
            }
        }
        df = extract_channels(entries, datetime(2024, 1, 1))
        assert dict(zip(df["band"], df["channel"], strict=True)) == {"2.4 GHz": 1, "5 GHz": 36}
        assert set(df["mode"]) == {"auto"}

    def test_extract_neighbors(self):
        entries = {
            "chan_environment.json": {
                "data": {
                    "scanlist": [
                        {"mac": "AA", "nrssi": 5, "channel": 4, "ssid": "n1", "bandId": "24ghz"},
                        {"mac": "BB", "nrssi": 2, "channel": 44, "ssid": "n2"},
                    ]
                }
            }
        }
        df = extract_neighbors(entries, datetime(2024, 1, 1))
        assert list(df.columns) == ["ssid", "mac", "channel", "band", "rssi"]
        assert df["band"].tolist() == ["2.4 GHz", "5 GHz"]
        assert df["rssi"].tolist() == [5, 2]

    def test_extract_airtime_unknown_band_is_none(self):
        assert extract_airtime({"chan_environment.json": {"data": {}}}, datetime(2024, 1, 1), "5ghz") is None

    def test_extract_everything_empty(self):
        ts = datetime(2024, 1, 1)
        assert extract_channels({}, ts) is None
        assert extract_neighbors({}, ts) is None
        assert extract_neighbor_count({}, ts) is None
