"""Tests for analysis.dataset.Dataset using a tiny synthetic data root (never the real output/)."""

import gzip
import json
from pathlib import Path
import zipfile

import pandas as pd
import pytest

from fritzboxmonitoring.analysis.dataset import FRAME_NAMES, Dataset, _sort_by_time
from fritzboxmonitoring.analysis.domains.traffic import daily_traffic, monthly_traffic
from fritzboxmonitoring.analysis.storage import snapshot
from fritzboxmonitoring.analysis.storage.cache import SnapshotCache
from fritzboxmonitoring.core.settings import AnalysisConfig


T1 = 1704110400.0  # 2024-01-01 12:00 UTC = 13:00 Berlin
DAY = 86400.0


def _inet(this_rx: float, last_rx: float, yest_rx: float) -> dict:
    def entry(gib: float) -> list[dict]:
        b = int(gib * 1024**3)
        return [
            {
                "BytesReceivedHigh": str(b >> 32),
                "BytesReceivedLow": str(b & 0xFFFFFFFF),
                "BytesSentHigh": "0",
                "BytesSentLow": "0",
                "PhyConnTimeOutgoing": "5",
            }
        ]

    return {"result": {"ThisMonth": entry(this_rx), "LastMonth": entry(last_rx), "Yesterday": entry(yest_rx)}}


def _write_zip(path: Path, ts: float, extra: dict | None = None, calls: list[int] | None = None, rx: float = 10.0):
    entries = {
        "metadata.json": {"timestamp": ts, "failed_endpoints": [], "fritzbox": {"version": "08.51"}},
        "dslOv.json": {
            "data": {"connectionData": {"dsRate": "250,00 Mbit/s", "usRate": "40,00 Mbit/s", "lineLength": 260}}
        },
        "generic.json": {
            "inetstat": _inet(rx, rx - 5, 1.5),
            "landevice": {
                "result": {
                    "landevice": [
                        {
                            "mac": "AA",
                            "name": "phone",
                            "active": "1",
                            "online": "1",
                            "wlan_UIDs": "w",
                            "ethernetport": "",
                        },
                        {
                            "mac": "BB",
                            "name": "nas",
                            "active": "0",
                            "online": "0",
                            "wlan_UIDs": "",
                            "ethernetport": "1",
                        },
                    ]
                }
            },
            "power": {"result": {"rate_sumcum": "30"}},
        },
        "cpu.json": {"StatCPU": "5,6,7", "StatTemperature": "60,0,0"},
        "chan_environment.json": {
            "data": {
                "channelSelectMode": "auto",
                "24ghz": {"usedChannel": 4, "airtimedata": f"{int(ts)},60,2,10:10,20:20"},
                "5ghz": {"usedChannel": 44, "airtimedata": f"{int(ts)},60,2,1:1,2:2"},
                "scanlist": [{"ssid": "n", "mac": "CC", "nrssi": 3, "channel": 6, "bandId": "24ghz"}],
            }
        },
        "dino_timermix_WLANTimer.json": [
            {"daily": [{"onOff": False, "time": 5}, {"onOff": True, "time": 365}], "timerMode": "daily", "weekly": []}
        ],
        "dino_phonecalls.json": {
            "calls": [
                {
                    "id": i,
                    "call_type": 1,
                    "date": "01.01.24 10:00",
                    "duration": "0:01",
                    "port_name": "H",
                    "number": "0123",
                }
                for i in (calls or [])
            ]
        },
    }
    entries.update(extra or {})
    with zipfile.ZipFile(path, "w") as zf:
        for name, content in entries.items():
            zf.writestr(name, json.dumps(content))


@pytest.fixture
def config(tmp_path, monkeypatch) -> AnalysisConfig:
    root = tmp_path / "pages"
    root.mkdir()
    _write_zip(root / "2024-01-01_130000_fritzbox-data.zip", T1, calls=[1, 2], rx=10)
    _write_zip(root / "2024-01-02_130000_fritzbox-data.zip", T1 + DAY, calls=[2, 3], rx=20)
    # stray file name: sorts AFTER the others by name but is the OLDEST snapshot by timestamp
    _write_zip(root / "2026-12-{}_083254_fritzbox-data.zip", T1 - DAY, calls=[0], rx=6)
    legacy = root / "2023-12-31_120000"
    legacy.mkdir()
    (legacy / "2023-12-31_120000_dslinfo_info.html").write_text("<html/>")
    monkeypatch.setattr(
        "fritzboxmonitoring.analysis.domains.dsl.parse_dsl_info_html",
        lambda fp: {"dsRate_mbit": 100.0, "usRate_mbit": 20.0, "lineLength_m": 300},
    )

    log = tmp_path / "logs.gz"
    with gzip.open(log, "wt", encoding="utf-8") as fh:
        fh.write(
            "\n".join(
                [
                    "01.01.24 00:00:00 Anmeldung an der Benutzeroberfläche",
                    "01.01.24 12:00:00 DSL antwortet nicht (Keine DSL-Synchronisierung).",
                    "01.01.24 12:30:00 Internetverbindung wurde erfolgreich hergestellt.",
                    "01.01.24 12:31:00 DSL ist verfügbar (DSL-Synchronisierung besteht mit 1000/200 kbit/s).",
                    "02.01.24 00:00:00 Anmeldung an der Benutzeroberfläche",
                ]
            )
        )
    out = tmp_path / "out"
    out.mkdir()
    with gzip.open(out / "myip.log.gz", "wt", encoding="utf-8") as fh:
        fh.write('{"external_ip": "1.1.1.1", "external_ipv6": "a"}\n{"external_ip": "2.2.2.2", "external_ipv6": "a"}\n')
    return AnalysisConfig(pages_root_dir=root, log_file=log, output_dir=out)


@pytest.fixture
def ds(config, tmp_path) -> Dataset:
    return Dataset.load(config, cache_dir=tmp_path / "cache", workers=1)


class TestLoading:
    def test_sorted_by_timestamp_not_file_name(self, ds):
        idx = ds.metadata.index
        assert idx.is_monotonic_increasing
        assert len(idx) == 4  # 3 ZIPs + 1 legacy dir
        assert idx[0] == pd.Timestamp("2023-12-31 12:00")
        assert ds.metadata["epoch"].iloc[1] == T1 - DAY  # the stray file is the oldest ZIP

    def test_html_and_zip_merged(self, ds):
        df = ds.dsl_connection
        assert df["ds_mbit"].iloc[0] == 100.0  # legacy
        assert df["ds_mbit"].iloc[-1] == 250.0
        assert list(df.columns) == ["ds_mbit", "us_mbit", "line_length_m"]
        assert df.index.is_unique

    def test_warm_load_does_not_extract(self, config, tmp_path, monkeypatch):
        Dataset.load(config, cache_dir=tmp_path / "c2", workers=1)
        calls = []
        monkeypatch.setattr(snapshot, "extract_source", lambda p: calls.append(p) or {})
        ds2 = Dataset.load(config, cache_dir=tmp_path / "c2", workers=1)
        assert calls == []
        assert len(ds2.dsl_connection) == 4

    def test_warm_start_uses_merged_blob(self, config, tmp_path, monkeypatch):
        Dataset.load(config, cache_dir=tmp_path / "c3", workers=1)

        def boom(*args, **kwargs):
            raise AssertionError("per-source cache must not be touched on a warm start")

        monkeypatch.setattr(SnapshotCache, "load_sources", boom)
        ds2 = Dataset.load(config, cache_dir=tmp_path / "c3", workers=1)
        assert len(ds2.traffic) == 3

    def test_new_source_invalidates_merged_blob(self, config, tmp_path):
        Dataset.load(config, cache_dir=tmp_path / "c4", workers=1)
        _write_zip(config.pages_root_dir / "2024-02-01_130000_fritzbox-data.zip", T1 + 31 * DAY, calls=[9])
        ds2 = Dataset.load(config, cache_dir=tmp_path / "c4", workers=1)
        assert len(ds2.traffic) == 4
        assert 9 in ds2.calls["id"].tolist()

    def test_empty_when_no_sources(self, tmp_path):
        cfg = AnalysisConfig(pages_root_dir=tmp_path / "missing", log_file=None, output_dir=tmp_path)
        empty = Dataset.load(cfg, cache_dir=tmp_path / "c")
        for name in FRAME_NAMES:
            df = getattr(empty, name)
            assert df.empty, name
            assert len(df.columns) > 0, name
        assert empty.airtime("5ghz").empty
        assert empty.dsl_spectrum_latest().empty
        assert empty.devices_latest().empty
        assert empty.neighbors_latest().empty
        assert not empty.wlan_timer().is_off(pd.Timestamp("2024-01-01 03:00"))
        assert empty.log_span is None
        assert empty.availability("YE").empty
        assert empty.resync_rates().empty


class TestFrames:
    def test_traffic_and_helpers(self, ds):
        assert ds.traffic["this_month_rx_gib"].iloc[-1] == pytest.approx(20)
        monthly = monthly_traffic(ds.traffic)
        assert monthly.loc["2024-01-01", "rx_gib"] == pytest.approx(20)
        assert monthly.loc["2023-12-01", "rx_gib"] == pytest.approx(6)  # this_month of the Dec 31 snapshot
        assert monthly.loc["2023-11-01", "rx_gib"] == pytest.approx(1)  # only known via last_month
        assert len(daily_traffic(ds.traffic)) == 3

    def test_devices(self, ds):
        assert ds.devices_count["wlan"].iloc[-1] == 1
        latest = ds.devices_latest()
        assert sorted(latest["name"]) == ["nas", "phone"]
        hist = ds.devices_history
        assert list(hist.columns) == ["key", "mac", "name", "active", "online"]
        assert len(hist) == 6

    def test_wlan(self, ds):
        a24, a5 = ds.airtime("24ghz"), ds.airtime("5ghz")
        assert a24["airtime_pct"].tolist() != a5["airtime_pct"].tolist()
        with pytest.raises(ValueError):
            ds.airtime("6ghz")
        ch = ds.channels
        assert set(ch["band"]) == {"2.4 GHz", "5 GHz"}
        assert len(ch) == 6  # 3 ZIP snapshots x 2 bands, nothing collapsed across time
        assert ds.neighbors_latest()["ssid"].tolist() == ["n"]
        assert ds.neighbors_count["networks_2ghz"].iloc[-1] == 1
        timer = ds.wlan_timer()
        assert timer.is_off(pd.Timestamp("2024-05-01 03:00"))
        assert not timer.is_off(pd.Timestamp("2024-05-01 12:00"))

    def test_system_nan_and_order(self, ds):
        sys = ds.system
        assert sys.index.is_monotonic_increasing
        assert sys["cpu_usage"].iloc[-1] == 5  # first array value = newest
        assert sys["cpu_temperature"].isna().sum() >= 2

    def test_calls_deduplicated_and_private(self, ds):
        calls = ds.calls
        assert sorted(calls["id"]) == [0, 1, 2, 3]
        assert "0123" not in calls.to_csv()

    def test_firmware_and_metadata(self, ds):
        assert ds.firmware["version"].iloc[-1] == "08.51"
        assert (ds.metadata["failed_endpoints"] == 0).all()

    def test_energy(self, ds):
        assert ds.energy["Gesamtsystem"].iloc[-1] == 30


class TestLogAndIp:
    def test_events_outages_span(self, ds):
        assert set(ds.events["category"]) >= {"DSL-Sync verloren", "Internet verbunden", "DSL verfügbar"}
        assert len(ds.outages) == 1
        assert ds.outages["duration"].iloc[0] == pd.Timedelta(minutes=30)
        assert ds.log_span == (pd.Timestamp("2024-01-01 00:00"), pd.Timestamp("2024-01-02 00:00"))
        assert ds.resync_rates()["ds_kbit"].iloc[0] == 1000

    def test_availability(self, ds):
        yearly = ds.availability("YE")
        assert yearly["outage_hours"].iloc[0] == pytest.approx(0.5)
        assert yearly["availability_pct"].iloc[0] == pytest.approx(100 * (1 - 0.5 / 24))

    def test_ip_history(self, ds):
        assert ds.ip_history["external_ip"].tolist() == ["1.1.1.1", "2.2.2.2"]

    def test_describe(self, ds):
        d = ds.describe()
        assert "dsl_connection" in d.index
        assert d.loc["dsl_connection", "rows"] == 4

    def test_zip_eventlog_only_without_legacy_file(self, tmp_path):
        root = tmp_path / "pages"
        root.mkdir()
        ev1 = [
            {"date": "01.01.24", "time": "00:00:00", "msg": "Anmeldung an der Benutzeroberfläche"},
            {"date": "01.01.24", "time": "12:00:00", "msg": "DSL antwortet nicht (Keine DSL-Synchronisierung)."},
        ]
        ev2 = [
            # overlapping entry + newer entries
            {"date": "01.01.24", "time": "12:00:00", "msg": "DSL antwortet nicht (Keine DSL-Synchronisierung)."},
            {"date": "01.01.24", "time": "12:30:00", "msg": "Internetverbindung wurde erfolgreich hergestellt."},
            {
                "date": "01.01.24",
                "time": "12:31:00",
                "msg": "DSL ist verfügbar (DSL-Synchronisierung besteht mit 1000/200 kbit/s).",
            },
            {"date": "02.01.24", "time": "00:00:00", "msg": "Anmeldung an der Benutzeroberfläche"},
        ]
        _write_zip(root / "2024-01-01_130000_fritzbox-data.zip", T1, extra={"dino_eventlog.json": ev1})
        _write_zip(root / "2024-01-02_130000_fritzbox-data.zip", T1 + DAY, extra={"dino_eventlog.json": ev2})
        cfg = AnalysisConfig(pages_root_dir=root, log_file=None, output_dir=tmp_path)
        ds = Dataset.load(cfg, cache_dir=tmp_path / "c", workers=1)
        assert len(ds.events) == 5  # overlap deduplicated
        assert len(ds.outages) == 1
        assert ds.outages["duration"].iloc[0] == pd.Timedelta(minutes=30)
        assert ds.log_span == (pd.Timestamp("2024-01-01 00:00"), pd.Timestamp("2024-01-02 00:00"))
        assert ds.resync_rates()["ds_kbit"].iloc[0] == 1000

    def test_merges_legacy_log_and_zip_eventlog_with_tr064_fallback(self, tmp_path):
        root = tmp_path / "pages"
        root.mkdir()
        log = tmp_path / "fritzbox_logs.gz"
        with gzip.open(log, "wt", encoding="utf-8") as fh:
            fh.write(
                "01.01.24 00:00:00 Anmeldung an der Benutzeroberfläche\n"
                "01.01.24 12:00:00 DSL antwortet nicht (Keine DSL-Synchronisierung).\n"
            )
        # ZIP 1 overlaps with legacy and adds recovery
        _write_zip(
            root / "2024-01-02_130000_fritzbox-data.zip",
            T1 + DAY,
            extra={
                "dino_eventlog.json": [
                    {
                        "date": "01.01.24",
                        "time": "12:00:00",
                        "msg": "DSL antwortet nicht (Keine DSL-Synchronisierung).",
                    },
                    {
                        "date": "01.01.24",
                        "time": "12:15:00",
                        "msg": "Internetverbindung wurde erfolgreich hergestellt.",
                    },
                ]
            },
        )
        # ZIP 2 is a TR-064-only fallback dump
        with zipfile.ZipFile(root / "2024-01-03_130000_fritzbox-data.zip", "w") as zf:
            zf.writestr(
                "tr064.json",
                json.dumps(
                    {
                        "DeviceInfo1": {
                            "GetInfo": {"NewDeviceLog": "03.01.24 00:00:00 Anmeldung an der Benutzeroberfläche"}
                        }
                    }
                ),
            )
            zf.writestr("metadata.json", json.dumps({"timestamp": T1 + 2 * DAY, "failed_endpoints": []}))

        cfg = AnalysisConfig(pages_root_dir=root, log_file=log, output_dir=tmp_path)
        ds = Dataset.load(cfg, cache_dir=tmp_path / "c", workers=1)
        assert len(ds.events) == 4
        assert len(ds.outages) == 1
        assert ds.outages["duration"].iloc[0] == pd.Timedelta(minutes=15)
        assert ds.log_span == (pd.Timestamp("2024-01-01 00:00"), pd.Timestamp("2024-01-03 00:00"))


class TestSortByTime:
    """Robust time sorting of merged frames."""

    def test_sorts_stable_and_tz_aware(self):
        idx = pd.DatetimeIndex(["2024-01-02", "2024-01-01", "2024-01-02"], tz="UTC", name="datetime")
        df = pd.DataFrame({"v": [1, 2, 3]}, index=idx)
        out = _sort_by_time(df, "x")
        assert out["v"].tolist() == [2, 1, 3]
        assert out.index.tz is not None
