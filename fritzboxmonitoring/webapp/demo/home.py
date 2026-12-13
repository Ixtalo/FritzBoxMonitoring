"""Synthetic home demo generators (WLAN, system, energy, smart home, DECT, calls, metadata)."""

import numpy as np
import pandas as pd

from fritzboxmonitoring.analysis.domains.wlan import WlanTimer
from fritzboxmonitoring.webapp.demo.network import _grid


_DEMO_NEIGHBORS = [
    ("FRITZ!Box 7590 Nachbar", "02:AA:01:00:00:01", 1, "2.4 GHz", 4),
    ("WLAN-482910", "02:AA:01:00:00:02", 1, "2.4 GHz", 3),
    ("Vodafone-A3F1", "02:AA:01:00:00:03", 6, "2.4 GHz", 5),
    ("o2-WLAN77", "02:AA:01:00:00:04", 6, "2.4 GHz", 2),
    ("Telekom-Gast", "02:AA:01:00:00:05", 6, "2.4 GHz", 2),
    ("Heimnetz-OG", "02:AA:01:00:00:06", 11, "2.4 GHz", 4),
    ("DIRECT-Printer", "02:AA:01:00:00:07", 11, "2.4 GHz", 3),
    ("IoT-Net-24", "02:AA:01:00:00:08", 3, "2.4 GHz", 1),
    ("FRITZ!Box 7590 Nachbar", "02:AA:02:00:00:01", 36, "5 GHz", 3),
    ("Vodafone-A3F1", "02:AA:02:00:00:02", 44, "5 GHz", 4),
    ("Heimnetz-OG", "02:AA:02:00:00:03", 52, "5 GHz", 2),
    ("Mesh-5G-EG", "02:AA:02:00:00:04", 100, "5 GHz", 2),
]


def _build_wlan(
    rng: np.random.Generator, snap: pd.DatetimeIndex, end: pd.Timestamp
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Generate WLAN airtime (2.4 & 5 GHz), channel history, and neighbor counts/table."""
    timer = WlanTimer(mode="daily", points=[(0, False), (360, True)])
    airtime_data: dict[str, pd.DataFrame] = {}
    air_idx = _grid(end, 60, "1min")
    off_mask = timer.is_off(air_idx)
    hour = air_idx.hour + air_idx.minute / 60.0
    evening_wave = np.exp(-(((hour - 20.0) / 4.2) ** 2))
    day_wave = np.exp(-(((hour - 13.0) / 5.0) ** 2))

    # 2.4 GHz: noticeable interference even when own WLAN is off, peaks in evening
    base_24 = np.where(off_mask, 11.0, 22.0 + 18.0 * evening_wave + 7.0 * day_wave)
    pct_24 = np.clip(base_24 + rng.normal(0, 7.5, len(air_idx)), 2.0, 92.0)
    airtime_data["24ghz"] = pd.DataFrame({"airtime_pct": pct_24}, index=air_idx)

    # 5 GHz: much cleaner spectrum, very low when own WLAN is off
    base_5 = np.where(off_mask, 2.5, 8.0 + 11.0 * evening_wave + 4.0 * day_wave)
    pct_5 = np.clip(base_5 + rng.normal(0, 4.0, len(air_idx)), 0.5, 65.0)
    airtime_data["5ghz"] = pd.DataFrame({"airtime_pct": pct_5}, index=air_idx)

    # Channel history
    ch_rows = []
    ch24_choices = [1, 6, 11]
    ch5_choices = [36, 44, 100, 108]
    c24, c5 = 6, 44
    for i, ts in enumerate(snap[::4]):
        if i % 18 == 0:
            c24 = int(rng.choice(ch24_choices))
        if i % 30 == 0:
            c5 = int(rng.choice(ch5_choices))
        ch_rows.append((ts, "2.4 GHz", c24, "auto"))
        ch_rows.append((ts, "5 GHz", c5, "auto"))
    channels = pd.DataFrame(ch_rows, columns=["datetime", "band", "channel", "mode"]).set_index("datetime")

    # Neighbors count & latest scan
    n = len(snap)
    n2 = np.clip(8 + rng.integers(-2, 3, n), 5, 12)
    n5 = np.clip(4 + rng.integers(-1, 3, n), 2, 7)
    neighbors_count = pd.DataFrame({"total_networks": n2 + n5, "networks_2ghz": n2, "networks_5ghz": n5}, index=snap)
    neighbors_latest = pd.DataFrame(_DEMO_NEIGHBORS, columns=["ssid", "mac", "channel", "band", "rssi"])

    return airtime_data, channels, neighbors_count, neighbors_latest


def _build_system_and_energy(
    rng: np.random.Generator, snap: pd.DatetimeIndex, end: pd.Timestamp, days: int
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate 6-minute system telemetry (CPU, temperature, RAM) and energy shares."""
    sys_idx = _grid(end, days, "6min")
    m = len(sys_idx)
    hour = sys_idx.hour + sys_idx.minute / 60.0
    evening = np.exp(-(((hour - 20.0) / 4.5) ** 2))
    summer = np.sin(2 * np.pi * (sys_idx.dayofyear - 105) / 365.25)

    cpu = np.clip(18.0 + 16.0 * evening + rng.normal(0, 5.0, m), 6.0, 88.0)
    temp = np.clip(56.0 + 3.5 * summer + 2.8 * evening + rng.normal(0, 1.1, m), 48.0, 72.0)
    ram = np.clip(62.0 + 3.0 * evening + rng.normal(0, 1.5, m), 52.0, 78.0)
    system = pd.DataFrame({"cpu_usage": cpu, "cpu_temperature": temp, "ram_usage": ram}, index=sys_idx)

    n = len(snap)
    energy = pd.DataFrame(
        {
            "DSL": np.clip(28.0 + rng.normal(0, 1.5, n), 20.0, 35.0),
            "Gesamtsystem": np.clip(44.0 + rng.normal(0, 2.5, n), 35.0, 55.0),
            "Hauptprozessor": np.clip(22.0 + rng.normal(0, 3.0, n), 12.0, 38.0),
            "USB": np.clip(4.0 + rng.normal(0, 0.5, n), 1.0, 8.0),
            "WLAN": np.clip(19.0 + rng.normal(0, 2.0, n), 8.0, 28.0),
            "FON": np.clip(7.0 + rng.normal(0, 0.8, n), 4.0, 12.0),
        },
        index=snap,
    )
    return system, energy


def _build_smarthome_and_dect(rng: np.random.Generator, snap: pd.DatetimeIndex) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate FRITZ!DECT smart-home telemetry and DECT base metrics."""
    sh_rows = []
    sample = snap[::4]
    total_steps = max(len(sample) - 1, 1)
    for i, ts in enumerate(sample):
        progress = i / total_steps
        diurnal = np.sin(2 * np.pi * (ts.hour - 8) / 24.0)
        winter = np.cos(2 * np.pi * (ts.dayofyear - 15) / 365.25)
        sh_rows.append(
            (
                ts,
                "09995-001",
                "Heizkörper Wohnzimmer",
                "thermostat",
                round(21.2 + 0.8 * diurnal + float(rng.normal(0, 0.25)), 1),
                21.5,
                max(35.0, round(92.0 - 48.0 * progress, 0)),
                True,
            )
        )
        sh_rows.append(
            (
                ts,
                "09995-002",
                "Heizkörper Arbeitszimmer",
                "thermostat",
                round(20.4 + 0.9 * diurnal + float(rng.normal(0, 0.25)), 1),
                20.5,
                max(25.0, round(78.0 - 45.0 * progress, 0)),
                True,
            )
        )
        sh_rows.append(
            (
                ts,
                "09995-003",
                "Heizkörper Schlafzimmer",
                "thermostat",
                round(18.2 - 0.5 * winter + 0.4 * diurnal + float(rng.normal(0, 0.2)), 1),
                18.0,
                max(50.0, round(95.0 - 30.0 * progress, 0)),
                True,
            )
        )
        sh_rows.append(
            (
                ts,
                "11630-001",
                "Steckdose Balkon-PV",
                "switch",
                round(19.5 + 3.0 * (-winter) + 1.5 * diurnal, 1),
                np.nan,
                np.nan,
                True,
            )
        )
        # Low battery sensor (~14% at end) to demonstrate the battery warning threshold
        sh_rows.append(
            (
                ts,
                "11657-001",
                "Fenstersensor Terrasse",
                "sensor",
                np.nan,
                np.nan,
                max(14.0, round(58.0 - 44.0 * progress, 0)),
                True,
            )
        )
    smarthome = pd.DataFrame(
        sh_rows,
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

    n = len(snap)
    dect = pd.DataFrame(
        {
            "channel": np.where(np.arange(n) < n // 2, 10, 12),
            "interference_mean": np.clip(0.8 + rng.normal(0, 0.25, n), 0.1, 3.0),
            "interference_max": np.clip(2.4 + rng.normal(0, 0.7, n), 0.8, 6.5),
            "handsets_connected": np.where(rng.random(n) > 0.04, 2, 1),
            "handsets_total": np.full(n, 2),
        },
        index=snap,
    )
    return smarthome, dect


def _build_calls(rng: np.random.Generator, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """Generate realistic anonymized telephony statistics."""
    n_calls = max(120, int((end - start).days * 1.1))
    day_offsets = rng.integers(0, max(1, (end - start).days), n_calls)
    hours = rng.choice(np.arange(8, 22), size=n_calls)
    minutes = rng.integers(0, 60, n_calls)
    times = sorted(
        start.normalize() + pd.Timedelta(days=int(d), hours=int(h), minutes=int(m))
        for d, h, m in zip(day_offsets, hours, minutes, strict=True)
    )
    times = [t for t in times if start <= t <= end]
    m = len(times)
    call_types = rng.choice([1, 2, 3, 4], size=m, p=[0.42, 0.14, 0.06, 0.38])
    durations = np.where(
        np.isin(call_types, [2, 3]),
        0,
        np.clip(rng.lognormal(mean=5.1, sigma=1.0, size=m), 15, 2400).astype(int),
    )
    ports = rng.choice(["DECT Mobilteil 1", "DECT Mobilteil 2", "Anrufbeantworter"], size=m, p=[0.55, 0.35, 0.10])
    labels = {1: "eingehend", 2: "verpasst", 3: "abgewiesen", 4: "ausgehend"}
    return pd.DataFrame(
        {
            "id": np.arange(1, m + 1),
            "duration": pd.to_timedelta(durations, unit="s"),
            "call_type": call_types,
            "call_type_label": [labels[int(t)] for t in call_types],
            "port_name": ports,
        },
        index=pd.DatetimeIndex(times, name="datetime"),
    )


def _build_metadata_and_firmware(rng: np.random.Generator, snap: pd.DatetimeIndex) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate snapshot metadata (with one realistic collection gap) and firmware upgrades."""
    # Drop 5 consecutive snapshots (~30h) ~60 days ago to show a realistic gap in Datenqualität
    gap_center = snap[-1] - pd.Timedelta(days=60)
    keep = ~((snap >= gap_center) & (snap < gap_center + pd.Timedelta(hours=30)))
    meta_idx = snap[keep]
    m = len(meta_idx)
    versions = np.where(meta_idx < snap[len(snap) // 3], "1.9.0", "2.0.0")
    failed = rng.choice([0, 1, 2], size=m, p=[0.93, 0.05, 0.02])
    metadata = pd.DataFrame(
        {
            "epoch": meta_idx.astype("int64") / 1e9,
            "failed_endpoints": failed,
            "program_version": versions,
        },
        index=meta_idx,
    )

    fw_ver = np.where(snap < snap[len(snap) // 4], "07.57", np.where(snap < snap[3 * len(snap) // 4], "08.00", "08.02"))
    nsp_ver = np.where(snap < snap[len(snap) // 4], "7.57", np.where(snap < snap[3 * len(snap) // 4], "8.00", "8.02"))
    firmware = pd.DataFrame({"version": fw_ver, "nspver": nsp_ver}, index=snap)
    return metadata, firmware
