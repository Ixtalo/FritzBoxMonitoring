"""Synthetic Dataset-like object for chart and web app tests (never uses real data)."""

import numpy as np
import pandas as pd

from fritzboxmonitoring.analysis.domains.events import CATEGORIES
from fritzboxmonitoring.analysis.domains.wlan import WlanTimer
from fritzboxmonitoring.analysis.parsers.devicelog import availability_per_period


END = pd.Timestamp("2026-06-30 12:00:00")


def _idx(days: int, freq: str, end: pd.Timestamp = END) -> pd.DatetimeIndex:
    return pd.date_range(
        end=end, periods=int(days * pd.Timedelta("1D") / pd.Timedelta(freq)), freq=freq, name="datetime"
    )


class FakeDataset:
    """Offers all documented attributes/methods of ``Dataset`` with small synthetic data."""

    def __init__(self, seed: int = 1):  # noqa: PLR0915
        rng = np.random.default_rng(seed)
        self.n_sources = 480
        snap = _idx(120, "6h")
        n = len(snap)
        self.dsl_connection = pd.DataFrame(
            {"ds_mbit": 250 - rng.random(n) * 5, "us_mbit": 42 - rng.random(n), "line_length_m": 267.0}, index=snap
        )
        neg = {}
        for base, ds, us in [("dslam_max", 250000, 42464), ("capacity", 269000, 45800), ("rate", 249000, 42400)]:
            neg[f"{base}_ds_kbit"] = ds + rng.random(n) * 100
            neg[f"{base}_us_kbit"] = us + rng.random(n) * 10
        neg["snr_margin_ds_db"] = 8 + rng.random(n)
        neg["snr_margin_us_db"] = 8 + rng.random(n)
        neg["attenuation_ds_db"] = 17 + rng.random(n)
        neg["attenuation_us_db"] = 12 + rng.random(n)
        neg["line_length_m"] = 267.0
        self.dsl_negotiated = pd.DataFrame(neg, index=snap)
        errs = {}
        for k in ("es", "ses"):
            for d in ("ds", "us"):
                errs[f"{k}_{d}"] = np.cumsum(rng.integers(0, 3, n)).astype(float)
        for k in ("crc", "dtu_uncorr"):
            for d in ("ds", "us"):
                errs[f"{k}_15min_{d}"] = rng.integers(0, 5, n).astype(float)
        self.dsl_errors = pd.DataFrame(errs, index=snap)
        g = _idx(7, "1h")
        self.dsl_graph = pd.DataFrame(
            {
                "crc_ds": rng.integers(0, 9, len(g)),
                "crc_us": rng.integers(0, 9, len(g)),
                "dtu_ds": rng.integers(0, 9, len(g)),
                "dtu_us": rng.integers(0, 9, len(g)),
                "snr_ds": 8 + rng.random(len(g)),
                "snr_us": 8 + rng.random(len(g)),
                "resync": (rng.random(len(g)) > 0.97).astype(int),
            },
            index=g,
        )
        tr = pd.DataFrame(
            {
                "this_month_rx_gib": np.linspace(10, 900, n),
                "this_month_tx_gib": np.linspace(1, 40, n),
                "last_month_rx_gib": 800.0,
                "last_month_tx_gib": 30.0,
                "today_rx_gib": rng.random(n) * 30,
                "today_tx_gib": rng.random(n) * 2,
                "yesterday_rx_gib": rng.random(n) * 30,
                "yesterday_tx_gib": rng.random(n) * 2,
            },
            index=snap,
        )
        self.traffic = tr
        self.devices_count = pd.DataFrame(
            {"total": 40, "active": rng.integers(15, 25, n), "online": 20, "wlan": 12, "ethernet": 8}, index=snap
        )
        hist = []
        for i in range(0, n, 20):
            hist.extend((snap[i], f"mac{k}", f"mac{k}", f"Gerät {k}", True, True) for k in range(5 + i // 100))
        h = pd.DataFrame(hist, columns=["datetime", "key", "mac", "name", "active", "online"]).set_index("datetime")
        self.devices_history = h
        self.energy = pd.DataFrame(
            {c: rng.random(n) * 30 for c in ["DSL", "Gesamtsystem", "Hauptprozessor", "USB", "WLAN", "FON"]}, index=snap
        )
        sysidx = _idx(120, "6min")
        m = len(sysidx)
        self.system = pd.DataFrame(
            {
                "cpu_usage": rng.random(m) * 40,
                "cpu_temperature": 50 + rng.random(m) * 5,
                "ram_usage": 60 + rng.random(m) * 5,
            },
            index=sysidx,
        )
        ch = []
        for i, t in enumerate(snap[::10]):
            ch.append((t, "2.4 GHz", 1 + (i // 10) % 3 * 5, "auto"))
            ch.append((t, "5 GHz", 44, "manual"))
        self.channels = pd.DataFrame(ch, columns=["datetime", "band", "channel", "mode"]).set_index("datetime")
        self.neighbors_count = pd.DataFrame(
            {"total_networks": 12, "networks_2ghz": rng.integers(5, 9, n), "networks_5ghz": 4}, index=snap
        )
        self.firmware = pd.DataFrame({"version": "08.51", "nspver": "8.51"}, index=snap)
        sh = []
        for t in snap[::4]:
            sh.append((t, "u1", "Thermostat A", "thermostat", 20 + rng.random(), 22.0, 80 - (t.day % 30), True))
            sh.append((t, "u2", "Sensor B", "sensor", np.nan, np.nan, 15.0, True))
        self.smarthome = pd.DataFrame(
            sh,
            columns=[
                "datetime",
                "uid",
                "name",
                "category",
                "temperature",
                "target_temperature",
                "battery_pct",
                "connected",
            ],
        ).set_index("datetime")
        self.dect = pd.DataFrame(
            {
                "channel": 10,
                "interference_mean": rng.random(n),
                "interference_max": rng.random(n) + 1,
                "handsets_connected": 1,
                "handsets_total": 2,
            },
            index=snap,
        )
        ci = _idx(60, "5h")
        self.calls = pd.DataFrame(
            {
                "id": np.arange(len(ci)),
                "duration": pd.to_timedelta(rng.integers(5, 900, len(ci)), unit="s"),
                "call_type": rng.integers(1, 5, len(ci)),
                "port_name": "Fon 1",
            },
            index=ci,
        )
        self.calls["call_type_label"] = self.calls["call_type"].map(
            {1: "eingehend", 2: "verpasst", 3: "abgewiesen", 4: "ausgehend"}
        )
        self.metadata = pd.DataFrame(
            {
                "epoch": snap.astype("int64") / 1e9,
                "failed_endpoints": rng.integers(0, 3, n),
                "program_version": "2.0.0",
            },
            index=snap,
        )
        # device log: events + outages
        ev_idx = _idx(150, "3h", END - pd.Timedelta(days=10))
        cats = [c for c in CATEGORIES if c in ("Zwangstrennung", "DSL-Sync verloren", "WLAN-Autokanal", "Sonstiges")]
        sev = {"Zwangstrennung": "warning", "DSL-Sync verloren": "error"}
        cat = rng.choice(cats, len(ev_idx))
        self.events = pd.DataFrame(
            {
                "message": [f"Meldung {i} {c}" for i, c in enumerate(cat)],
                "source": "Internet",
                "category": cat,
                "severity": [sev.get(c, "info") for c in cat],
            },
            index=pd.DatetimeIndex(ev_idx, name="timestamp"),
        )
        begins = pd.DatetimeIndex(sorted(rng.choice(ev_idx[:-2], 25, replace=False)), name="begin")
        dur = pd.to_timedelta(rng.integers(60, 3600, len(begins)), unit="s")
        self.outages = pd.DataFrame({"begin": begins, "end": begins + dur, "duration": dur}, index=begins)
        self.log_span = (ev_idx[0], ev_idx[-1])
        self.ip_history = pd.DataFrame(
            {
                "seq": [1, 2],
                "timestamp": [pd.Timestamp("2026-06-01 10:00"), pd.NaT],
                "external_ip": ["1.2.3.4", "1.2.3.5"],
                "external_ipv6": ["2003::1", "2003::2"],
            }
        )
        self._airtime = {
            b: pd.DataFrame({"airtime_pct": rng.random(len(a)) * 60}, index=a)
            for b, a in (("24ghz", _idx(30, "1min")), ("5ghz", _idx(30, "1min")))
        }

    def airtime(self, band: str = "24ghz") -> pd.DataFrame:
        """Return synthetic airtime."""
        return self._airtime[band]

    def availability(self, rule: str = "ME") -> pd.DataFrame:
        """Return synthetic availability per period."""
        return availability_per_period(self.log_span, self.outages, rule)

    def resync_rates(self) -> pd.DataFrame:
        """Return synthetic negotiated rates per resync."""
        idx = pd.DatetimeIndex(self.outages["end"].to_numpy(), name="timestamp")
        return pd.DataFrame({"ds_kbit": 250000.0, "us_kbit": 42460.0}, index=idx)

    def dsl_spectrum_latest(self) -> pd.DataFrame:
        """Return a synthetic spectrum."""
        k = np.arange(64)
        return pd.DataFrame(
            {
                "tone_group": k,
                "frequency_khz": k * 69.0,
                "snr_db": 40 - k * 0.3,
                "bits": np.clip(12 - k // 6, 0, 12).astype(float),
                "max_bits": 13.0,
            }
        )

    def devices_latest(self) -> pd.DataFrame:
        """Return a synthetic device table."""
        return pd.DataFrame(
            {
                "key": ["a", "b"],
                "mac": ["AA:BB", "CC:DD"],
                "name": ["Drucker", "Laptop"],
                "ip": ["192.168.1.5", "192.168.1.6"],
                "active": [True, False],
                "online": [True, False],
                "connection": ["wlan", "lan"],
                "speed": [100, 1000],
                "lastused": [END, pd.NaT],
                "vendor": ["X", "Y"],
                "device_class": ["Generic", "Generic"],
            }
        )

    def neighbors_latest(self) -> pd.DataFrame:
        """Return synthetic neighbor networks."""
        return pd.DataFrame(
            {
                "ssid": ["a", "b", "c"],
                "mac": ["1", "2", "3"],
                "channel": [1, 1, 44],
                "band": ["2.4 GHz", "2.4 GHz", "5 GHz"],
                "rssi": [5, 3, 2],
            }
        )

    def wlan_timer(self) -> WlanTimer:
        """Return a daily timer (off 00:00-06:00)."""
        return WlanTimer(mode="daily", points=[(0, False), (360, True)])

    def describe(self) -> pd.DataFrame:
        """Return an empty description."""
        return pd.DataFrame()


class EmptyDataset(FakeDataset):
    """Dataset without any data (all frames empty with the documented columns)."""

    def __init__(self):
        super().__init__()
        for name, value in list(vars(self).items()):
            if isinstance(value, pd.DataFrame):
                setattr(self, name, value.iloc[0:0])
        self.log_span = None
        self._airtime = {b: v.iloc[0:0] for b, v in self._airtime.items()}

    def dsl_spectrum_latest(self) -> pd.DataFrame:
        """Return an empty spectrum."""
        return super().dsl_spectrum_latest().iloc[0:0]

    def devices_latest(self) -> pd.DataFrame:
        """Return an empty device table."""
        return super().devices_latest().iloc[0:0]

    def neighbors_latest(self) -> pd.DataFrame:
        """Return no neighbors."""
        return super().neighbors_latest().iloc[0:0]

    def resync_rates(self) -> pd.DataFrame:
        """Return no resyncs."""
        return super().resync_rates().iloc[0:0]


__all__ = ["END", "EmptyDataset", "FakeDataset"]
