"""Tests for analysis.traffic module."""

from datetime import datetime

import pandas as pd
import pytest

from fritzboxmonitoring.analysis.domains.devices import device_churn, extract_devices
from fritzboxmonitoring.analysis.domains.traffic import (
    _combine_bytes,
    daily_traffic,
    extract_traffic,
    monthly_traffic,
)


def test_combine_bytes():
    entry = {"BytesReceivedHigh": "1", "BytesReceivedLow": "0"}
    result = _combine_bytes(entry, "BytesReceived")
    assert result == 2**32


def _inet(**periods) -> dict:
    """Build an inetstat.result dict; values are (rx_gib, tx_gib) tuples."""
    result: dict = {"TimeStamp": "1704110400", "timeknown": "1"}
    for name, (rx, tx) in periods.items():
        rx_b, tx_b = int(rx * 1024**3), int(tx * 1024**3)
        result[name] = [
            {
                "BytesReceivedHigh": str(rx_b >> 32),
                "BytesReceivedLow": str(rx_b & 0xFFFFFFFF),
                "BytesSentHigh": str(tx_b >> 32),
                "BytesSentLow": str(tx_b & 0xFFFFFFFF),
                "PhyConnTimeOutgoing": "10",
                "OutgoingCalls": "2",
            }
        ]
    return result


def _snap(ts: datetime, **periods) -> pd.DataFrame:
    return extract_traffic({"generic.json": {"inetstat": {"result": _inet(**periods)}}}, ts)


class TestTrafficExtraction:
    def test_all_periods_present(self):
        df = _snap(
            datetime(2024, 3, 10, 12),
            Today=(1, 2),
            Yesterday=(3, 4),
            ThisMonth=(5, 6),
            LastMonth=(7, 8),
            Total=(100, 50),
        )
        row = df.iloc[0]
        assert row["today_rx_gib"] == pytest.approx(1)
        assert row["yesterday_tx_gib"] == pytest.approx(4)
        assert row["this_month_rx_gib"] == pytest.approx(5)
        assert row["last_month_tx_gib"] == pytest.approx(8)
        assert row["total_rx_gib"] == pytest.approx(100)
        assert df.index[0] == pd.Timestamp("2024-03-10 12:00")

    def test_missing_inetstat(self):
        assert extract_traffic({}, datetime(2024, 1, 1)) is None
        assert extract_traffic({"generic.json": {}}, datetime(2024, 1, 1)) is None

    def test_partial_periods_are_nan(self):
        df = _snap(datetime(2024, 3, 10), ThisMonth=(5, 6))
        assert pd.isna(df["last_month_rx_gib"].iloc[0])


class TestMonthlyTraffic:
    def test_max_of_this_month_per_month(self):
        df = pd.concat(
            [
                _snap(datetime(2024, 3, 5), ThisMonth=(10, 1)),
                _snap(datetime(2024, 3, 20), ThisMonth=(50, 5)),
                _snap(datetime(2024, 3, 25), ThisMonth=(40, 4)),
            ]
        )
        m = monthly_traffic(df)
        assert len(m) == 1
        assert m.index[0] == pd.Timestamp("2024-03-01")
        assert m["rx_gib"].iloc[0] == pytest.approx(50)

    def test_last_month_fills_unknown_month_and_is_assigned_to_previous(self):
        df = pd.concat(
            [
                _snap(datetime(2024, 3, 20), ThisMonth=(50, 5), LastMonth=(30, 3)),
                _snap(datetime(2024, 5, 2), ThisMonth=(1, 1), LastMonth=(70, 7)),
            ]
        )
        m = monthly_traffic(df)
        assert m.loc["2024-02-01", "rx_gib"] == pytest.approx(30)  # known only via LastMonth
        assert m.loc["2024-03-01", "rx_gib"] == pytest.approx(50)  # this_month wins
        assert m.loc["2024-04-01", "rx_gib"] == pytest.approx(70)  # LastMonth of a May snapshot
        assert m.loc["2024-05-01", "rx_gib"] == pytest.approx(1)
        assert m.loc["2024-02-01", "source"] == "last_month"
        assert m.loc["2024-03-01", "source"] == "this_month"

    def test_empty(self):
        assert monthly_traffic(pd.DataFrame()).empty


class TestDailyTraffic:
    def test_yesterday_assigned_to_previous_day_and_deduplicated(self):
        df = pd.concat(
            [
                _snap(datetime(2024, 3, 10, 8), Yesterday=(3, 1)),
                _snap(datetime(2024, 3, 10, 20), Yesterday=(3, 1)),
                _snap(datetime(2024, 3, 12, 8), Yesterday=(9, 2)),
            ]
        )
        d = daily_traffic(df)
        assert list(d.index) == [pd.Timestamp("2024-03-09"), pd.Timestamp("2024-03-11")]
        assert d["rx_gib"].tolist() == pytest.approx([3, 9])
        assert d["tx_gib"].tolist() == pytest.approx([1, 2])

    def test_empty(self):
        assert daily_traffic(pd.DataFrame()).empty


class TestDevices:
    @pytest.fixture
    def entries(self):
        return {
            "generic.json": {
                "landevice": {
                    "result": {
                        "landevice": [
                            {
                                "mac": "AA:BB",
                                "name": "phone",
                                "ip": "192.168.1.5",
                                "active": "1",
                                "online": "1",
                                "wlan_UIDs": "w1",
                                "ethernetport": "",
                                "speed": "300",
                                "lastused": "1704110400",
                                "vendorname": "ACME",
                                "manu_name": "0",
                                "device_class": "Handset",
                            },
                            {
                                "mac": "",
                                "UID": "landevice1",
                                "name": "nas",
                                "ip": "192.168.1.6",
                                "active": "0",
                                "online": "0",
                                "wlan_UIDs": "",
                                "ethernetport": "LAN1",
                                "speed": "0",
                                "lastused": "0",
                                "vendorname": "",
                                "manu_name": "Foo",
                                "device_class": "Generic",
                            },
                        ]
                    }
                }
            }
        }

    def test_extract_devices(self, entries):
        df = extract_devices(entries, datetime(2024, 1, 1, 13))
        assert len(df) == 2
        phone = df[df["name"] == "phone"].iloc[0]
        assert phone["active"]
        assert phone["connection"] == "wlan"
        assert phone["vendor"] == "ACME"
        assert phone["lastused"] == pd.Timestamp("2024-01-01 13:00")  # 12:00 UTC = 13:00 local (Berlin)
        nas = df[df["name"] == "nas"].iloc[0]
        assert not nas["active"]
        assert nas["connection"] == "lan"
        assert nas["vendor"] == "Foo"
        assert pd.isna(nas["lastused"])
        assert nas["key"] == "landevice1"  # falls back to UID when the MAC is empty

    def test_device_churn(self):
        def frame(ts, items):
            return pd.DataFrame(
                [{"key": k, "mac": k, "name": k, "active": a, "online": a} for k, a in items],
                index=pd.DatetimeIndex([ts] * len(items), name="datetime"),
            )

        hist = pd.concat(
            [
                frame("2024-01-05", [("a", True)]),
                frame("2024-02-05", [("a", True), ("b", True)]),
                frame("2024-03-05", [("b", True), ("c", True)]),
            ]
        )
        churn = device_churn(hist, freq="MS", gone_after=pd.Timedelta(days=1))
        assert churn.loc["2024-01-01", "new"] == 1
        assert churn.loc["2024-02-01", "new"] == 1
        assert churn.loc["2024-03-01", "new"] == 1
        assert churn.loc["2024-02-01", "disappeared"] == 1  # "a" last seen in February
        assert churn["disappeared"].sum() == 1  # "b", "c" are still present
