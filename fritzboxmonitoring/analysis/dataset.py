"""Dataset facade: the public data API for the web app.

``Dataset.load(config)`` opens every source ONCE (ZIP archives and legacy HTML directories, cached
per source in ``$TEMP/fbmon-cache``), concatenates the per-snapshot results lazily and exposes
them as DataFrames. All time indexes are naive LOCAL (Europe/Berlin) datetimes, sorted ascending,
without duplicates (later snapshots win). Missing data yields an EMPTY frame with the documented
columns, never an exception.

Properties (index = ``datetime`` unless noted)
----------------------------------------------
``dsl_connection``     ds_mbit, us_mbit, line_length_m
``dsl_negotiated``     ``<metric>_<ds|us>[_unit]`` with metric in dslam_max, dslam_min, capacity,
                       min_effective_rate, rate (current rate), sra, bitswap, inp, ginp (0/1 flags),
                       snr_margin (_db), attenuation (_db); rates in ``_kbit``; plus line_length_m.
                       German display names: ``dsl.LABELS[column]``.
``dsl_errors``         es_/ses_ ``<ds|us>`` (counters since last resync, cumulative; use
                       ``dsl.error_deltas``), crc_/dtu_corr_/dtu_uncorr_ ``<1min|15min>_<ds|us>`` (rates).
``dsl_graph``          crc_ds, crc_us, dtu_ds, dtu_us, snr_ds, snr_us, resync - HOURLY, 7 days per
                       snapshot (``dslGraph2.json``: 168 points ``[weekday, hour, value]`` in ascending
                       time order; the last point is the running hour of the snapshot). snr 0 -> NaN.
``traffic``            ``<period>_rx_gib`` / ``_tx_gib`` / ``_conn_seconds`` for period in today,
                       yesterday, this_week, last_week, this_month, last_month, total; box_time.
                       Helpers: ``traffic.monthly_traffic(df)``, ``traffic.daily_traffic(df)``.
``devices_count``      total, active, online, wlan, ethernet (wlan/ethernet = ACTIVE devices only)
``devices_history``    long, per snapshot: key (mac or UID), mac, name, active, online;
                       helper ``traffic.device_churn``.
``energy``             DSL, Gesamtsystem, Hauptprozessor, USB, WLAN, FON (percent)
``system``             cpu_usage, cpu_temperature, ram_usage (6 min grid; zero/negative -> NaN)
``channels``           band ("2.4 GHz"/"5 GHz"), channel, mode ("auto"/"manual"/None)
``neighbors_count``    total_networks, networks_2ghz, networks_5ghz
``firmware``           version (metadata), nspver (data.json, "" if unknown)
``smarthome``          long: uid, name, category, temperature, target_temperature, battery_pct, connected
``dect``               channel, interference_mean, interference_max, handsets_connected, handsets_total
``calls``              index = call time; id, duration (Timedelta), call_type (1-4), call_type_label
                       (eingehend/verpasst/abgewiesen/ausgehend), port_name. No personal data.
``metadata``           epoch, failed_endpoints (count), program_version
``events``             index ``timestamp``: message, source, category, severity (device log)
``outages``            index begin: begin, end, duration (DSL sync lost -> Internet connected)
``log_span``           (first, last) timestamp of the device log, or None
``ip_history``         seq, timestamp (NaT for the newest lines, which carry none), external_ip,
                       external_ipv6 - only rows where an address changed

Methods
-------
``airtime(band)``            "24ghz"/"5ghz" -> airtime_pct (legacy HTML only contributes to 24ghz)
``availability(rule)``       observed_hours, outage_hours, availability_pct, outages per period ("YE", "ME")
``resync_rates()``           ds_kbit, us_kbit per "DSL verfügbar" event
``dsl_spectrum_latest()``    tone_group, frequency_khz, snr_db, bits, max_bits of the newest snapshot
``devices_latest()``         device table of the newest snapshot (key, mac, name, ip, active, online,
                             connection, speed, lastused, vendor, device_class)
``neighbors_latest()``       ssid, mac, channel, band, rssi of the newest snapshot
``wlan_timer()``             ``WlanTimer`` (``.is_off(ts)``) of the newest snapshot

"""

from collections.abc import Iterable
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from fritzboxmonitoring.analysis.domains.devices import DEVICE_COLUMNS
from fritzboxmonitoring.analysis.domains.dsl import (
    CONNECTION_COLUMNS,
    ERROR_COLUMNS,
    GRAPH_COLUMNS,
    NEGOTIATED_COLUMNS,
    spectrum_to_long,
)
from fritzboxmonitoring.analysis.domains.events import classify_events, ip_changes, load_ip_history, resync_rates
from fritzboxmonitoring.analysis.domains.smarthome import SMARTHOME_COLUMNS
from fritzboxmonitoring.analysis.domains.system import SYSTEM_COLUMNS
from fritzboxmonitoring.analysis.domains.telephony import CALL_COLUMNS
from fritzboxmonitoring.analysis.domains.traffic import TRAFFIC_PERIODS
from fritzboxmonitoring.analysis.domains.wlan import CHANNEL_COLUMNS, NEIGHBOR_COLUMNS, TIMER_COLUMNS, WlanTimer
from fritzboxmonitoring.analysis.parsers.devicelog import (
    DeviceLogAnalyzer,
    availability_per_period,
    sync_loss_intervals_from_frame,
)
from fritzboxmonitoring.analysis.storage.cache import SnapshotCache
from fritzboxmonitoring.analysis.storage.snapshot import is_legacy_dir
from fritzboxmonitoring.core.settings import AnalysisConfig


logger = logging.getLogger(__name__)

_TRAFFIC_COLUMNS = [
    f"{name}_{kind}" for name in TRAFFIC_PERIODS.values() for kind in ("rx_gib", "tx_gib", "conn_seconds")
] + ["box_time"]

_EMPTY_COLUMNS: dict[str, list[str]] = {
    "dsl_connection": CONNECTION_COLUMNS,
    "dsl_negotiated": NEGOTIATED_COLUMNS,
    "dsl_errors": ERROR_COLUMNS,
    "dsl_graph": GRAPH_COLUMNS,
    "dsl_spectrum": ["snr_raw", "bits", "max_bits", "tones_per_value", "tone_spacing_hz", "mode"],
    "traffic": _TRAFFIC_COLUMNS,
    "devices_count": ["total", "active", "online", "wlan", "ethernet"],
    "devices": DEVICE_COLUMNS,
    "energy": ["DSL", "Gesamtsystem", "Hauptprozessor", "USB", "WLAN", "FON"],
    "system": SYSTEM_COLUMNS,
    "airtime_24ghz": ["airtime_pct"],
    "airtime_5ghz": ["airtime_pct"],
    "channels": CHANNEL_COLUMNS,
    "neighbors": NEIGHBOR_COLUMNS,
    "neighbors_count": ["total_networks", "networks_2ghz", "networks_5ghz"],
    "firmware": ["version", "nspver"],
    "smarthome": SMARTHOME_COLUMNS,
    "dect": ["channel", "interference_mean", "interference_max", "handsets_connected", "handsets_total"],
    "calls": CALL_COLUMNS,
    "eventlog": ["message"],
    "metadata": ["epoch", "failed_endpoints", "program_version"],
    "wlan_timer": TIMER_COLUMNS,
}

# Frames where several rows share one snapshot time: de-duplication needs more than the index.
# name -> (columns, include_index); None = keep all rows (the snapshots do not overlap).
_DEDUP_KEYS: dict[str, tuple[list[str], bool] | None] = {
    "channels": (["band"], True),
    "neighbors": None,
    "devices": None,
    "smarthome": None,
    "wlan_timer": None,
    "calls": (["id"], False),
    "eventlog": (["message"], True),
}

_EVENT_EMPTY = ["message", "source", "category", "severity"]

#: Names of the public DataFrame properties (for iteration / documentation).
FRAME_NAMES = (
    "dsl_connection",
    "dsl_negotiated",
    "dsl_errors",
    "dsl_graph",
    "traffic",
    "devices_count",
    "devices_history",
    "energy",
    "system",
    "channels",
    "neighbors_count",
    "firmware",
    "smarthome",
    "dect",
    "calls",
    "metadata",
    "events",
    "outages",
    "ip_history",
)


def _empty(name: str) -> pd.DataFrame:
    return pd.DataFrame(columns=_EMPTY_COLUMNS[name], index=pd.DatetimeIndex([], name="datetime"))


def _sort_by_time(df: pd.DataFrame, name: str) -> pd.DataFrame:
    """Stable sort by the datetime index, robust against pandas' extension-array argsort.

    ``DataFrame.sort_index`` crashed with an ``IndexError`` inside pandas for some real-world
    indexes; sorting the underlying int64 values avoids that code path. Failures are logged
    with the offending frame so that the data can be diagnosed.
    """
    index = df.index
    try:
        if isinstance(index, pd.DatetimeIndex):
            order = np.argsort(index.asi8, kind="stable")
            return df.iloc[order]
        return df.sort_index(kind="stable")
    except Exception:
        logger.exception(
            "Sorting frame %r failed (index %s, dtype %s, %d rows)", name, type(index).__name__, index.dtype, len(df)
        )
        raise


def _load_raw_log(path: Path) -> pd.DataFrame:
    """Load raw device log entries from a legacy file (cached by :class:`SnapshotCache`)."""
    analyzer = DeviceLogAnalyzer.from_gzip(path) if path.suffix == ".gz" else DeviceLogAnalyzer.from_file(path)
    return analyzer.to_dataframe()


class Dataset:
    """Lazily merged view over all snapshots, the device log and the IP log."""

    def __init__(
        self,
        parts: dict[str, list[pd.DataFrame]],
        log_file: Path | None = None,
        ip_file: Path | None = None,
        cache: SnapshotCache | None = None,
        n_sources: int = 0,
    ):
        """Initialize from already extracted parts (use :meth:`load` normally).

        :param parts: Mapping result name -> frames ordered by snapshot time.
        :param log_file: Device log (gz or plain text).
        :param ip_file: ``myip.log.gz``.
        :param cache: Cache for the log files.
        :param n_sources: Number of snapshot sources (informational).
        """
        self._parts = parts
        self._log_file = log_file
        self._ip_file = ip_file
        self._cache = cache or SnapshotCache()
        self.n_sources = n_sources
        self._merged: dict[str, pd.DataFrame] = {}
        self._aux: dict[str, object] = {}

    # -- construction --------------------------------------------------------------------------

    @classmethod
    def load(cls, config: AnalysisConfig, cache_dir: Path | None = None, workers: int | None = None) -> "Dataset":
        """Load all sources (cached) and create the dataset.

        :param config: Analysis configuration (pages root, device log, output dir).
        :param cache_dir: Cache directory (default ``$TEMP/fbmon-cache``).
        :param workers: Processes for the cold extraction (None = automatic, 1 = in-process).
        :return: Dataset.
        """
        cache = SnapshotCache(cache_dir)
        root = config.pages_root_dir
        sources: list[Path] = []
        if root.is_dir():
            sources.extend(config.get_zip_files())
            sources.extend(p for p in sorted(root.glob("????-??-??_??????")) if is_legacy_dir(p))
        ip_file = config.output_dir / "myip.log.gz"

        # Fast path: the merged frames of exactly these sources are cached as one blob, so a warm
        # start unpickles ~20 big frames instead of ~12000 tiny ones.
        blob_key = cache.sources_key(sources)
        blob_name = f"merged:{root.resolve()}"
        merged = cache.read_blob(blob_name, blob_key)
        if merged is not None:
            ds = cls({}, config.log_file, ip_file, cache, n_sources=len(sources))
            ds._merged = merged
            return ds

        logger.info("Loading dataset from %d sources in %s", len(sources), root)
        results = cache.load_sources(sources, workers=workers)
        logger.info("Merging %d extracted sources", len(results))

        # order the sources by the real snapshot time (never by file name)
        def snapshot_time(item: tuple[Path, dict]) -> pd.Timestamp:
            meta = item[1].get("metadata")
            return meta.index[0] if meta is not None and not meta.empty else pd.Timestamp.max

        parts: dict[str, list[pd.DataFrame]] = {}
        for _, data in sorted(results.items(), key=snapshot_time):
            for name, df in data.items():
                parts.setdefault(name, []).append(df)
        ds = cls(parts, config.log_file, ip_file, cache, n_sources=len(results))
        for name in parts:
            ds._frame(name)
        cache.write_blob(blob_name, blob_key, ds._merged)
        ds._parts = {}
        return ds

    # -- merging -------------------------------------------------------------------------------

    def _frame(self, name: str) -> pd.DataFrame:
        """Concatenate, de-duplicate (last wins) and sort the parts of one result name."""
        if name in self._merged:
            return self._merged[name]
        parts = self._parts.get(name)
        if not parts:
            df = _empty(name)
        else:
            df = pd.concat(parts)
            if name in _DEDUP_KEYS:
                spec = _DEDUP_KEYS[name]
                if spec:
                    cols, with_index = spec
                    arrays = [df[c] for c in cols] + ([df.index] if with_index else [])
                    df = df[~pd.MultiIndex.from_arrays(arrays).duplicated(keep="last")]
            else:
                df = df[~df.index.duplicated(keep="last")]
            df = _sort_by_time(df, name)
        self._merged[name] = df
        return df

    def _latest_rows(self, name: str) -> pd.DataFrame:
        df = self._frame(name)
        return df if df.empty else df[df.index == df.index.max()]

    # -- snapshot based frames -----------------------------------------------------------------

    @property
    def dsl_connection(self) -> pd.DataFrame:
        """DSL sync rates and line length (ds_mbit, us_mbit, line_length_m)."""
        return self._frame("dsl_connection")

    @property
    def dsl_negotiated(self) -> pd.DataFrame:
        """Negotiated DSL values with normalized columns (see module docstring)."""
        return self._frame("dsl_negotiated")

    @property
    def dsl_errors(self) -> pd.DataFrame:
        """DSL error counters/rates with normalized columns."""
        return self._frame("dsl_errors")

    @property
    def dsl_graph(self) -> pd.DataFrame:
        """Hourly DSL graph data (crc, dtu, snr, resync)."""
        return self._frame("dsl_graph")

    @property
    def traffic(self) -> pd.DataFrame:
        """Per-snapshot Internet traffic counters (GiB)."""
        return self._frame("traffic")

    @property
    def devices_count(self) -> pd.DataFrame:
        """Connected device counts per snapshot."""
        return self._frame("devices_count")

    @property
    def devices_history(self) -> pd.DataFrame:
        """Long device history per snapshot (key, mac, name, active, online)."""
        return self._frame("devices")[["key", "mac", "name", "active", "online"]]

    @property
    def energy(self) -> pd.DataFrame:
        """Energy consumption percentages."""
        return self._frame("energy")

    @property
    def system(self) -> pd.DataFrame:
        """CPU usage, CPU temperature and RAM usage (6 min grid)."""
        return self._frame("system")

    @property
    def channels(self) -> pd.DataFrame:
        """Used WLAN channel per band over time."""
        return self._frame("channels")

    @property
    def neighbors_count(self) -> pd.DataFrame:
        """Number of neighbouring WLAN networks per snapshot."""
        return self._frame("neighbors_count")

    @property
    def firmware(self) -> pd.DataFrame:
        """Firmware version per snapshot."""
        return self._frame("firmware")

    @property
    def smarthome(self) -> pd.DataFrame:
        """Smart-home devices per snapshot (long format)."""
        return self._frame("smarthome")

    @property
    def dect(self) -> pd.DataFrame:
        """DECT channel, interference and handset counts per snapshot."""
        return self._frame("dect")

    @property
    def calls(self) -> pd.DataFrame:
        """Call list (de-duplicated by call id, without personal data)."""
        return self._frame("calls")

    @property
    def metadata(self) -> pd.DataFrame:
        """Snapshot metadata (epoch, failed_endpoints, program_version)."""
        return self._frame("metadata")

    def airtime(self, band: str = "24ghz") -> pd.DataFrame:
        """WLAN airtime history of one band.

        :param band: "24ghz" or "5ghz".
        :return: DataFrame with airtime_pct.
        :raises ValueError: For an unknown band.
        """
        if band not in ("24ghz", "5ghz"):
            raise ValueError(f"Unknown band '{band}', expected '24ghz' or '5ghz'")
        return self._frame(f"airtime_{band}")

    # -- "latest snapshot" helpers ---------------------------------------------------------------

    def dsl_spectrum_latest(self) -> pd.DataFrame:
        """Spectrum of the newest snapshot (tone_group, frequency_khz, snr_db, bits, max_bits)."""
        df = self._frame("dsl_spectrum")
        cols = ["tone_group", "frequency_khz", "snr_db", "bits", "max_bits"]
        return pd.DataFrame(columns=cols) if df.empty else spectrum_to_long(df.iloc[-1])

    def devices_latest(self) -> pd.DataFrame:
        """Device table of the newest snapshot."""
        return self._latest_rows("devices").reset_index(drop=True)

    def neighbors_latest(self) -> pd.DataFrame:
        """Neighbouring networks of the newest snapshot."""
        return self._latest_rows("neighbors").reset_index(drop=True)

    def wlan_timer(self) -> WlanTimer:
        """WLAN time switch of the newest snapshot (always on if none was recorded)."""
        rows = self._latest_rows("wlan_timer")
        return WlanTimer.from_frame(rows if not rows.empty else None)

    # -- device log ----------------------------------------------------------------------------

    def _log(self) -> dict:
        if "log" not in self._aux:
            frames: list[pd.DataFrame] = []
            legacy = self._cache.get_or_compute("devicelog_raw", self._log_file, _load_raw_log)
            if legacy is not None and not legacy.empty:
                frames.append(legacy)
            zip_events = self._frame("eventlog")
            if not zip_events.empty:
                frames.append(zip_events)
            if frames:
                if len(frames) == 1:
                    raw = frames[0]
                else:
                    raw = pd.concat(frames)
                    raw = raw[~pd.MultiIndex.from_arrays([raw["message"], raw.index]).duplicated(keep="last")]
                    raw = _sort_by_time(raw, "eventlog")
                self._aux["log"] = {
                    "events": classify_events(raw),
                    "outages": sync_loss_intervals_from_frame(raw),
                    "span": (pd.Timestamp(raw.index[0]), pd.Timestamp(raw.index[-1])),
                }
            else:
                self._aux["log"] = {
                    "events": classify_events(pd.DataFrame(columns=["message"])),
                    "outages": pd.DataFrame(columns=["begin", "end", "duration"]),
                    "span": None,
                }
        return self._aux["log"]  # type: ignore[return-value]

    @property
    def events(self) -> pd.DataFrame:
        """Classified device log events (message, source, category, severity)."""
        return self._log()["events"]

    @property
    def outages(self) -> pd.DataFrame:
        """DSL outage intervals (begin, end, duration)."""
        return self._log()["outages"]

    @property
    def log_span(self) -> tuple[pd.Timestamp, pd.Timestamp] | None:
        """First and last device log entry, or None without log."""
        return self._log()["span"]

    def resync_rates(self) -> pd.DataFrame:
        """Negotiated rates (ds_kbit, us_kbit) per "DSL verfügbar" event."""
        return resync_rates(self.events)

    def availability(self, rule: str = "ME") -> pd.DataFrame:
        """Availability per period.

        :param rule: Pandas offset alias such as "YE" or "ME".
        :return: DataFrame with observed_hours, outage_hours, availability_pct, outages.
        """
        return availability_per_period(self.log_span, self.outages, rule)

    # -- IP history ----------------------------------------------------------------------------

    @property
    def ip_history(self) -> pd.DataFrame:
        """External IP changes (seq, timestamp, external_ip, external_ipv6)."""
        if "ip" not in self._aux:
            data = self._cache.get_or_compute("myip", self._ip_file, lambda p: ip_changes(load_ip_history(p)))
            self._aux["ip"] = data if data is not None else ip_changes(pd.DataFrame())
        return self._aux["ip"]  # type: ignore[return-value]

    # -- misc ----------------------------------------------------------------------------------

    def describe(self, names: Iterable[str] = FRAME_NAMES) -> pd.DataFrame:
        """Summarize the public frames (rows, first/last index, columns).

        :param names: Property names to describe.
        :return: DataFrame indexed by name.
        """
        rows = []
        for name in names:
            df = getattr(self, name)
            rows.append(
                {
                    "name": name,
                    "rows": len(df),
                    "first": df.index.min() if len(df) and isinstance(df.index, pd.DatetimeIndex) else None,
                    "last": df.index.max() if len(df) and isinstance(df.index, pd.DatetimeIndex) else None,
                    "columns": ", ".join(map(str, df.columns)),
                }
            )
        return pd.DataFrame(rows).set_index("name")
