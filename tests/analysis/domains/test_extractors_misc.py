"""Tests for the miscellaneous snapshot extractors (metadata, firmware, smarthome, DECT, calls, WLAN timer)."""

from datetime import datetime

import pandas as pd
import pytest

from fritzboxmonitoring.analysis.domains.events import extract_eventlog
from fritzboxmonitoring.analysis.domains.metadata import extract_firmware, extract_metadata
from fritzboxmonitoring.analysis.domains.smarthome import extract_dect, extract_smarthome
from fritzboxmonitoring.analysis.domains.telephony import CALL_TYPE_LABELS, extract_calls
from fritzboxmonitoring.analysis.domains.wlan import WlanTimer, extract_wlan_timer


TS = datetime(2024, 5, 1, 12, 0)


class TestMetadataFirmware:
    def test_metadata(self):
        entries = {
            "metadata.json": {
                "timestamp": 1704110400.5,
                "failed_endpoints": ["a", "b"],
                "program": {"version": "2.0.0"},
                "fritzbox": {"version": "08.51"},
            }
        }
        df = extract_metadata(entries, TS)
        assert df["epoch"].iloc[0] == 1704110400.5
        assert df["failed_endpoints"].iloc[0] == 2
        assert df["program_version"].iloc[0] == "2.0.0"

    def test_metadata_without_failed_endpoints(self):
        df = extract_metadata({"metadata.json": {"timestamp": 1.0}}, TS)
        assert df["failed_endpoints"].iloc[0] == 0

    def test_firmware_with_and_without_nspver(self):
        entries = {
            "metadata.json": {"timestamp": 1.0, "fritzbox": {"version": "08.51"}},
            "data.json": {"data": {"fritzos": {"nspver": "8.51"}}},
        }
        row = extract_firmware(entries, TS).iloc[0]
        assert row["version"] == "08.51" and row["nspver"] == "8.51"  # noqa: PT018
        row = extract_firmware({"metadata.json": {"timestamp": 1.0, "fritzbox": {"version": "07.50"}}}, TS).iloc[0]
        assert row["version"] == "07.50" and row["nspver"] == ""  # noqa: PT018

    def test_firmware_missing(self):
        assert extract_firmware({}, TS) is None


class TestSmarthome:
    def test_overview(self):
        entries = {
            "smarthome_overview.json": {
                "devices": [
                    {
                        "UID": "d1",
                        "name": "Thermo",
                        "productCategory": "thermostat",
                        "isConnected": True,
                        "batteryValue": 80,
                    },
                    {
                        "UID": "d2",
                        "name": "Plug",
                        "productCategory": "switch",
                        "isConnected": False,
                        "batteryValue": None,
                    },
                ],
                "units": [
                    {
                        "parentUid": "d1",
                        "interfaces": {
                            "temperatureInterface": {"celsius": 21},
                            "thermostatInterface": {"setPointTemperature": {"celsius": 16, "mode": "temperature"}},
                        },
                    }
                ],
            }
        }
        df = extract_smarthome(entries, TS)
        d1 = df[df["uid"] == "d1"].iloc[0]
        assert d1["temperature"] == 21 and d1["target_temperature"] == 16 and d1["battery_pct"] == 80  # noqa: PT018
        assert d1["connected"]
        d2 = df[df["uid"] == "d2"].iloc[0]
        assert pd.isna(d2["temperature"]) and not d2["connected"]  # noqa: PT018

    def test_legacy_sh_dev(self):
        entries = {
            "sh_dev.json": {
                "data": {
                    "devices": [
                        {
                            "uid": "x",
                            "displayName": "Thermo",
                            "category": "THERMOSTAT",
                            "masterConnectionState": "CONNECTED",
                            "units": [
                                {
                                    "skills": [
                                        {"type": "SmartHomeThermostat", "targetTemp": 18},
                                        {"type": "SmartHomeTemperatureSensor", "currentInCelsius": 20},
                                    ]
                                }
                            ],
                        }
                    ]
                }
            }
        }
        row = extract_smarthome(entries, TS).iloc[0]
        assert row["temperature"] == 20 and row["target_temperature"] == 18  # noqa: PT018
        assert row["connected"] and pd.isna(row["battery_pct"])  # noqa: PT018

    def test_missing(self):
        assert extract_smarthome({}, TS) is None


class TestDect:
    def test_dect_moni(self):
        entries = {
            "dectMoni.json": {
                "data": {
                    "dectFBox": {"channel": "10", "interference": "0,2,4,0"},
                    "devices": [{"isConnected": True}, {"isConnected": False}],
                }
            }
        }
        row = extract_dect(entries, TS).iloc[0]
        assert row["channel"] == 10
        assert row["interference_mean"] == 1.5 and row["interference_max"] == 4  # noqa: PT018
        assert row["handsets_connected"] == 1 and row["handsets_total"] == 2  # noqa: PT018

    def test_missing(self):
        assert extract_dect({}, TS) is None


class TestCalls:
    @pytest.fixture
    def entries(self):
        def call(i, t, date="07.12.26 14:36", dur="0:02"):
            return {
                "id": i,
                "call_type": t,
                "date": date,
                "duration": dur,
                "port_name": "Handset",
                "number": "0123456789",
                "name": "Secret Name",
                "msn": "555",
                "area": "Berlin",
            }

        return {"dino_phonecalls.json": {"enabled": True, "calls": [call(1, 1), call(2, 4, dur="1:05"), call(3, 3)]}}

    def test_columns_privacy(self, entries):
        df = extract_calls(entries, TS)
        assert list(df.columns) == ["id", "duration", "call_type", "call_type_label", "port_name"]
        assert "0123456789" not in df.to_csv()
        assert "Secret Name" not in df.to_csv()

    def test_values(self, entries):
        df = extract_calls(entries, TS).sort_values("id")
        assert df.index[0] == pd.Timestamp("2026-12-07 14:36")
        assert df["duration"].tolist() == [
            pd.Timedelta(minutes=2),
            pd.Timedelta(hours=1, minutes=5),
            pd.Timedelta(minutes=2),
        ]  # H:MM
        assert df["call_type_label"].tolist() == ["eingehend", "ausgehend", "abgewiesen"]
        assert CALL_TYPE_LABELS[2] == "verpasst"

    def test_legacy_entry_name_and_bad_rows(self):
        entries = {"phonecalls.json": {"calls": [{"id": 1, "call_type": 2, "date": "bad", "duration": "0:00"}]}}
        assert extract_calls(entries, TS) is None

    def test_missing(self):
        assert extract_calls({}, TS) is None


class TestWlanTimer:
    ENTRY = (
        {"daily": [{"onOff": False, "time": 5}, {"onOff": True, "time": 365}], "timerMode": "daily", "weekly": []},
    )

    def test_extract(self):
        df = extract_wlan_timer({"dino_timermix_WLANTimer.json": list(self.ENTRY)}, TS)
        assert df["minute"].tolist() == [5, 365]
        assert df["on"].tolist() == [False, True]
        assert set(df["mode"]) == {"daily"}
        assert extract_wlan_timer({"timermix_WLANTimer.json": list(self.ENTRY)}, TS) is not None
        assert extract_wlan_timer({}, TS) is None

    def test_is_off_daily(self):
        timer = WlanTimer.from_frame(extract_wlan_timer({"dino_timermix_WLANTimer.json": list(self.ENTRY)}, TS))
        assert timer.is_off(datetime(2024, 5, 1, 3, 0))
        assert timer.is_off(datetime(2024, 5, 1, 0, 5))
        assert not timer.is_off(datetime(2024, 5, 1, 6, 5))
        assert not timer.is_off(datetime(2024, 5, 1, 12, 0))
        assert not timer.is_off(datetime(2024, 5, 1, 0, 4))  # still on before the first switch point
        ser = timer.is_off(pd.DatetimeIndex(["2024-05-01 03:00", "2024-05-01 12:00"]))
        assert list(ser) == [True, False]

    def test_weekly(self):
        entry = [
            {
                "daily": [],
                "timerMode": "weekly",
                "weekly": [{"onOff": False, "time": 1445}, {"onOff": True, "time": 1805}],
            }
        ]
        timer = WlanTimer.from_frame(extract_wlan_timer({"timermix_WLANTimer.json": entry}, TS))
        assert timer.is_off(datetime(2024, 4, 30, 1, 0))  # Tuesday 01:00 -> minute 1500 of the week
        assert not timer.is_off(datetime(2024, 4, 30, 12, 0))

    def test_no_timer_is_always_on(self):
        assert not WlanTimer.from_frame(None).is_off(datetime(2024, 1, 1, 3, 0))


class TestEventlog:
    def test_dino_eventlog(self):
        entries = {
            "dino_eventlog.json": [
                {"date": "09.12.26", "time": "12:00:00", "group": "net", "id": 1, "msg": "DSL ist verfügbar"},
                {"date": "09.12.26", "time": "11:00:00", "group": "net", "id": 2, "msg": "DSL antwortet nicht"},
                {"date": "bad", "time": "00:00:00", "msg": "ignored"},
                "not a dict",
            ]
        }
        df = extract_eventlog(entries, TS)
        assert list(df.columns) == ["message"]
        assert df.index.tolist() == [pd.Timestamp("2026-12-09 11:00:00"), pd.Timestamp("2026-12-09 12:00:00")]
        assert df["message"].tolist() == ["DSL antwortet nicht", "DSL ist verfügbar"]

    def test_tr064_fallback(self):
        entries = {
            "tr064.json": {
                "DeviceInfo1": {
                    "GetInfo": {
                        "NewDeviceLog": (
                            "09.12.26 12:00:00 Internetverbindung wurde erfolgreich hergestellt.\n"
                            "09.12.26 11:30:00 DSL antwortet nicht (Keine DSL-Synchronisierung)."
                        )
                    }
                }
            }
        }
        df = extract_eventlog(entries, TS)
        assert len(df) == 2
        assert df.index[0] == pd.Timestamp("2026-12-09 11:30:00")

    def test_tr064_removed_placeholder_ignored(self):
        entries = {"tr064.json": {"DeviceInfo1": {"GetInfo": {"NewDeviceLog": "<REMOVED>"}}}}
        assert extract_eventlog(entries, TS) is None

    def test_dino_eventlog_preferred_over_tr064(self):
        entries = {
            "dino_eventlog.json": [{"date": "09.12.26", "time": "12:00:00", "msg": "from dino"}],
            "tr064.json": {"DeviceInfo1": {"GetInfo": {"NewDeviceLog": "09.12.26 12:00:00 from tr064"}}},
        }
        df = extract_eventlog(entries, TS)
        assert df["message"].tolist() == ["from dino"]

    def test_missing(self):
        assert extract_eventlog({}, TS) is None
