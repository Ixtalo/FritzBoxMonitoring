"""Synthetic demo dataset for the web app (``fbmon web --demo`` or sidebar toggle)."""

from collections.abc import Iterable

import numpy as np
import pandas as pd

from fritzboxmonitoring.analysis.dataset import FRAME_NAMES
from fritzboxmonitoring.analysis.domains.events import resync_rates
from fritzboxmonitoring.analysis.domains.wlan import WlanTimer
from fritzboxmonitoring.analysis.parsers.devicelog import availability_per_period
from fritzboxmonitoring.webapp.demo.home import (
    _build_calls,
    _build_metadata_and_firmware,
    _build_smarthome_and_dect,
    _build_system_and_energy,
    _build_wlan,
)
from fritzboxmonitoring.webapp.demo.network import (
    _build_devices,
    _build_dsl,
    _build_events_and_ip,
    _build_outages,
    _build_traffic,
    _grid,
)


DEFAULT_DAYS = 400
DEFAULT_SEED = 42


class DemoDataset:
    """Dataset-compatible synthetic dataset for the interactive web app demo mode."""

    is_demo: bool = True

    def __init__(self, *, end: pd.Timestamp | None = None, days: int = DEFAULT_DAYS, seed: int = DEFAULT_SEED):
        """Build a realistic simulated dataset ending at ``end``.

        :param end: Newest snapshot timestamp (default: current time floored to the hour).
        :param days: History span in days.
        :param seed: Random seed for reproducible demo data.
        """
        rng = np.random.default_rng(seed)
        ref_end = (end if end is not None else pd.Timestamp.now()).floor("h")
        snap = _grid(ref_end, days, "6h")
        start = snap[0]

        self.outages = _build_outages(rng, start, ref_end)
        self.events, self.ip_history = _build_events_and_ip(rng, start, ref_end, self.outages)
        self.log_span: tuple[pd.Timestamp, pd.Timestamp] = (start, ref_end)

        (
            self.dsl_connection,
            self.dsl_negotiated,
            self.dsl_errors,
            self.dsl_graph,
            self._spectrum,
        ) = _build_dsl(rng, snap, ref_end, self.outages)
        self.traffic = _build_traffic(rng, snap)
        self.devices_count, self.devices_history, self._devices_latest = _build_devices(rng, snap, ref_end)
        self._airtime, self.channels, self.neighbors_count, self._neighbors_latest = _build_wlan(rng, snap, ref_end)
        self.system, self.energy = _build_system_and_energy(rng, snap, ref_end, days)
        self.smarthome, self.dect = _build_smarthome_and_dect(rng, snap)
        self.calls = _build_calls(rng, start, ref_end)
        self.metadata, self.firmware = _build_metadata_and_firmware(rng, snap)
        self.n_sources = len(self.metadata)
        self._wlan_timer = WlanTimer(mode="daily", points=[(0, False), (360, True)])

    def airtime(self, band: str = "24ghz") -> pd.DataFrame:
        """Return simulated WLAN airtime for one band.

        :param band: ``24ghz`` or ``5ghz``.
        :return: DataFrame with ``airtime_pct``.
        :raises ValueError: For an unknown band.
        """
        if band not in self._airtime:
            raise ValueError(f"Unknown band '{band}', expected '24ghz' or '5ghz'")
        return self._airtime[band]

    def availability(self, rule: str = "ME") -> pd.DataFrame:
        """Return availability per period.

        :param rule: Pandas offset alias such as ``YE`` or ``ME``.
        :return: DataFrame with observed_hours, outage_hours, availability_pct, outages.
        """
        return availability_per_period(self.log_span, self.outages, rule)

    def resync_rates(self) -> pd.DataFrame:
        """Return negotiated rates extracted from the simulated ``DSL verfügbar`` events."""
        return resync_rates(self.events)

    def dsl_spectrum_latest(self) -> pd.DataFrame:
        """Return the simulated VDSL2 35b spectrum of the newest snapshot."""
        return self._spectrum

    def devices_latest(self) -> pd.DataFrame:
        """Return the simulated device table of the newest snapshot."""
        return self._devices_latest

    def neighbors_latest(self) -> pd.DataFrame:
        """Return the simulated neighbouring WLAN networks of the newest snapshot."""
        return self._neighbors_latest

    def wlan_timer(self) -> WlanTimer:
        """Return the simulated daily WLAN timer (off 00:00-06:00)."""
        return self._wlan_timer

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


def build_demo_dataset(seed: int = DEFAULT_SEED, *, end: pd.Timestamp | None = None) -> DemoDataset:
    """Create a :class:`DemoDataset` instance.

    :param seed: Random seed for reproducible demo data.
    :param end: Optional reference end timestamp.
    :return: DemoDataset.
    """
    return DemoDataset(end=end, seed=seed)
