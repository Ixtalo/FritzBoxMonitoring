"""Synthetic network demo generators (outages, events, IP, DSL, traffic, devices)."""

import numpy as np
import pandas as pd

from fritzboxmonitoring.analysis.domains.events import classify_events


_DEMO_DEVICES = [
    ("02:00:00:10:00:01", "Synology-NAS", "192.168.178.10", "lan", 1000, "Synology", "NAS"),
    ("02:00:00:10:00:02", "FRITZ-Repeater-2400", "192.168.178.11", "wlan", 866, "AVM", "Repeater"),
    ("02:00:00:10:00:03", "Arbeits-Laptop", "192.168.178.20", "wlan", 1200, "Lenovo", "Laptop"),
    ("02:00:00:10:00:04", "Desktop-PC", "192.168.178.21", "lan", 1000, "MSI", "PC"),
    ("02:00:00:10:00:05", "RaspberryPi-Home", "192.168.178.22", "lan", 1000, "Raspberry Pi", "Server"),
    ("02:00:00:10:00:06", "Pixel-Smartphone", "192.168.178.30", "wlan", 720, "Google", "Smartphone"),
    ("02:00:00:10:00:07", "iPhone-Privat", "192.168.178.31", "wlan", 866, "Apple", "Smartphone"),
    ("02:00:00:10:00:08", "iPad-Wohnzimmer", "192.168.178.32", "wlan", 433, "Apple", "Tablet"),
    ("02:00:00:10:00:09", "LG-OLED-TV", "192.168.178.40", "lan", 100, "LG Electronics", "TV"),
    ("02:00:00:10:00:10", "Apple-TV-4K", "192.168.178.41", "lan", 1000, "Apple", "Media"),
    ("02:00:00:10:00:11", "Spielkonsole", "192.168.178.42", "lan", 1000, "Sony", "Konsole"),
    ("02:00:00:10:00:12", "Brother-Drucker", "192.168.178.50", "wlan", 72, "Brother", "Drucker"),
    ("02:00:00:10:00:13", "Hue-Bridge", "192.168.178.51", "lan", 100, "Signify", "Smarthome"),
    ("02:00:00:10:00:14", "Sonos-Kueche", "192.168.178.52", "wlan", 144, "Sonos", "Audio"),
    ("02:00:00:10:00:15", "Saugroboter", "192.168.178.53", "wlan", 72, "Roborock", "Smarthome"),
    ("02:00:00:10:00:16", "Wallbox-Garage", "192.168.178.54", "wlan", 65, "go-e", "Smarthome"),
    ("02:00:00:10:00:17", "Wechselrichter-PV", "192.168.178.55", "lan", 100, "SMA", "Energie"),
    ("02:00:00:10:00:18", "Gast-Laptop", "192.168.178.80", "wlan", 433, "Dell", "Laptop"),
]


def _grid(end: pd.Timestamp, days: int, freq: str) -> pd.DatetimeIndex:
    periods = int(days * pd.Timedelta("1D") / pd.Timedelta(freq))
    return pd.date_range(end=end, periods=periods, freq=freq, name="datetime")


def _build_outages(rng: np.random.Generator, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """Create realistic DSL outages: brief resyncs, medium disturbances and major provider outages."""
    entries: list[tuple[pd.Timestamp, pd.Timedelta]] = []

    # Anchored notable outages so every preset (7d, 30d, 90d, 1y) shows clear, interesting incidents:
    anchored = [
        (end - pd.Timedelta(days=3, hours=14, minutes=20), pd.Timedelta(minutes=11)),  # visible in 7-day detail
        (end - pd.Timedelta(days=18, hours=6, minutes=10), pd.Timedelta(hours=4, minutes=35)),  # major outage (90d)
        (end - pd.Timedelta(days=47, hours=20, minutes=5), pd.Timedelta(minutes=42)),  # evening disturbance
        (end - pd.Timedelta(days=115, hours=11, minutes=30), pd.Timedelta(hours=6, minutes=15)),  # provider maintenance
        (end - pd.Timedelta(days=230, hours=19, minutes=45), pd.Timedelta(hours=2, minutes=50)),  # storm incident
    ]
    for begin, dur in anchored:
        if begin > start + pd.Timedelta(days=1) and begin + dur < end - pd.Timedelta(hours=2):
            entries.append((begin, dur))

    # Additional stochastic outages across the full timeline (weighted slightly toward evening hours)
    n_random = max(18, int((end - start).days / 13))
    hour_weights = np.array(
        [
            0.4,
            0.3,
            0.3,
            0.8,
            0.5,
            0.4,
            0.5,
            0.7,
            0.9,
            1.0,
            1.0,
            1.0,
            1.0,
            1.0,
            1.1,
            1.2,
            1.4,
            1.7,
            2.0,
            2.2,
            2.0,
            1.6,
            1.1,
            0.6,
        ]
    )
    hour_weights /= hour_weights.sum()

    for _ in range(n_random):
        day_offset = int(rng.integers(2, max(3, (end - start).days - 2)))
        hour = int(rng.choice(24, p=hour_weights))
        minute = int(rng.integers(0, 60))
        begin = start.normalize() + pd.Timedelta(days=day_offset, hours=hour, minutes=minute)
        if not (start < begin < end - pd.Timedelta(hours=2)):
            continue
        roll = float(rng.random())
        if roll < 0.65:
            # Brief DSL resync: 2 - 8 minutes
            dur = pd.Timedelta(seconds=int(rng.integers(120, 480)))
        elif roll < 0.92:
            # Medium disturbance: 10 - 55 minutes
            dur = pd.Timedelta(seconds=int(rng.integers(600, 3300)))
        else:
            # Longer outage: 1 - 3 hours
            dur = pd.Timedelta(seconds=int(rng.integers(3600, 10800)))
        entries.append((begin, dur))

    # Sort and drop overlapping intervals so outages are strictly disjoint
    entries.sort(key=lambda item: item[0])
    clean: list[tuple[pd.Timestamp, pd.Timestamp, pd.Timedelta]] = []
    for begin, dur in entries:
        finish = begin + dur
        if finish >= end:
            continue
        if clean and begin <= clean[-1][1] + pd.Timedelta(minutes=15):
            continue
        clean.append((begin, finish, dur))

    begins = pd.DatetimeIndex([b for b, _, _ in clean], name="begin")
    return pd.DataFrame(
        {
            "begin": begins,
            "end": [e for _, e, _ in clean],
            "duration": [d for _, _, d in clean],
        },
        index=begins,
    )


def _dlm_factor(ts: pd.DatetimeIndex, outages: pd.DataFrame) -> np.ndarray:
    """Return a DLM (Dynamic Line Management) rate multiplier <= 1.0 after major outages."""
    factor = np.ones(len(ts), dtype=float)
    major = outages[outages["duration"] >= pd.Timedelta(hours=2)]
    for _, row in major.iterrows():
        after = (ts >= row["end"]) & (ts < row["end"] + pd.Timedelta(days=16))
        recovery = (ts >= row["end"] + pd.Timedelta(days=16)) & (ts < row["end"] + pd.Timedelta(days=26))
        factor[after] = np.minimum(factor[after], 0.90)
        factor[recovery] = np.minimum(factor[recovery], 0.95)
    return factor


def _append_periodic_events(
    rng: np.random.Generator,
    start: pd.Timestamp,
    end: pd.Timestamp,
    rows: list[tuple[pd.Timestamp, str]],
    ip_rows: list[dict],
    next_ips,
) -> None:
    """Append periodic FRITZ!Box events (Zwangstrennung, WLAN-Autokanal, DFS/Radar, UI login, Telephony)."""
    days = pd.date_range(start.normalize() + pd.Timedelta(days=1), end.normalize(), freq="1D")
    for idx, day in enumerate(days):
        if idx % 14 == 3:
            ts = day + pd.Timedelta(hours=3, minutes=int(rng.integers(5, 45)))
            if ts < end:
                rows.append(
                    (
                        ts,
                        "[fritzbox7590] Zwangstrennung durch den Anbieter wurde verschoben in die Zeit zwischen 3-4 Uhr.",
                    )
                )
                rows.append((ts + pd.Timedelta(seconds=4), "[fritzbox7590] Internetverbindung wurde getrennt."))
                v4, v6 = next_ips()
                rows.append(
                    (
                        ts + pd.Timedelta(seconds=11),
                        f"[fritzbox7590] Internetverbindung wurde erfolgreich hergestellt. IP-Adresse: {v4}.",
                    )
                )
                ip_rows.append(
                    {
                        "seq": len(ip_rows),
                        "timestamp": ts + pd.Timedelta(seconds=11),
                        "external_ip": v4,
                        "external_ipv6": v6,
                    }
                )
        if idx % 5 == 0:
            ts = day + pd.Timedelta(hours=int(rng.integers(6, 22)), minutes=int(rng.integers(0, 60)))
            if ts < end:
                rows.append(
                    (
                        ts,
                        "[fritzbox7590] WLAN-Autokanal: Aktuelle Erfassung der WLAN-Umgebung (2,4 GHz) zur Optimierung.",
                    )
                )
        if idx % 23 == 7:
            ts = day + pd.Timedelta(hours=int(rng.integers(10, 21)), minutes=int(rng.integers(0, 60)))
            if ts < end:
                rows.append(
                    (
                        ts,
                        "[fritzbox7590] 5-GHz-Band für 1 Min. auf dem gewählten Kanal 100 nicht nutzbar wegen Prüfung auf bevorrechtigten Nutzer (z.B. RADAR).",
                    )
                )
        if idx % 11 == 2:
            ts = day + pd.Timedelta(hours=int(rng.integers(8, 22)), minutes=int(rng.integers(0, 60)))
            if ts < end:
                rows.append((ts, "[fritzbox7590] Anmeldung an der FRITZ!Box-Benutzeroberfläche von IP 192.168.178.20."))
        if idx % 37 == 12:
            ts = day + pd.Timedelta(hours=int(rng.integers(9, 19)), minutes=int(rng.integers(0, 60)))
            if ts < end:
                rows.append(
                    (
                        ts,
                        "[fritzbox7590] Anmeldung der Internetrufnummer 0305550199 war nicht erfolgreich. Ursache 503.",
                    )
                )


def _build_events_and_ip(
    rng: np.random.Generator,
    start: pd.Timestamp,
    end: pd.Timestamp,
    outages: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate realistic German FRITZ!Box event log entries and external IP history."""
    rows: list[tuple[pd.Timestamp, str]] = []
    ip_rows: list[dict] = []
    ip_counter = 10

    def next_ips() -> tuple[str, str]:
        nonlocal ip_counter
        ip_counter += 1
        net = "198.51.100" if ip_counter % 2 == 0 else "203.0.113"
        v4 = f"{net}.{(ip_counter * 17) % 240 + 10}"
        v6 = f"2001:db8:42:{ip_counter:x}::/56"
        return v4, v6

    # Initial IP at start of log
    v4, v6 = next_ips()
    ip_rows.append({"seq": 0, "timestamp": start, "external_ip": v4, "external_ipv6": v6})

    # 1) Full event chain for every outage
    outage_end_idx = pd.DatetimeIndex(outages["end"])
    dlm = _dlm_factor(outage_end_idx, outages)
    for i, (_, row) in enumerate(outages.iterrows()):
        b: pd.Timestamp = row["begin"]
        e: pd.Timestamp = row["end"]
        dur_s = row["duration"].total_seconds()
        rows.append((b, "[fritzbox7590] DSL antwortet nicht (Keine DSL-Synchronisierung)."))
        rows.append((b + pd.Timedelta(seconds=12), "[fritzbox7590] Internetverbindung wurde getrennt."))
        rows.append((b + pd.Timedelta(seconds=38), "[fritzbox7590] DSL-Synchronisierung beginnt (Training)."))
        if dur_s >= 600:
            mid = b + pd.Timedelta(seconds=int(dur_s * 0.45))
            rows.append((mid, "[fritzbox7590] PPPoE-Fehler: Zeitüberschreitung."))
            rows.append((mid + pd.Timedelta(seconds=45), "[fritzbox7590] DSL-Synchronisierung beginnt (Training)."))
        if dur_s >= 3600:
            late = b + pd.Timedelta(seconds=int(dur_s * 0.75))
            rows.append(
                (late, "[fritzbox7590] Anmeldung beim Internetanbieter ist fehlgeschlagen. Zeitüberschreitung.")
            )
        ds_kbit = round(249500 * dlm[i] - float(rng.integers(0, 1200)))
        us_kbit = round(42460 * (0.97 + 0.03 * dlm[i]) - float(rng.integers(0, 300)))
        rows.append(
            (
                e - pd.Timedelta(seconds=14),
                f"[fritzbox7590] DSL ist verfügbar (DSL-Synchronisierung besteht mit {ds_kbit}/{us_kbit} kbit/s).",
            )
        )
        v4, v6 = next_ips()
        rows.append(
            (
                e,
                f"[fritzbox7590] Internetverbindung wurde erfolgreich hergestellt. IP-Adresse: {v4}, DNS-Server: 198.51.100.1.",
            )
        )
        rows.append(
            (e + pd.Timedelta(seconds=3), f"[fritzbox7590] IPv6-Präfix wurde erfolgreich bezogen. Neues Präfix: {v6}")
        )
        ip_rows.append({"seq": len(ip_rows), "timestamp": e, "external_ip": v4, "external_ipv6": v6})

    # 2) Periodic background FRITZ!Box events
    _append_periodic_events(rng, start, end, rows, ip_rows, next_ips)

    raw = pd.DataFrame(rows, columns=["timestamp", "message"]).set_index("timestamp").sort_index()
    events = classify_events(raw)

    ip_df = pd.DataFrame(ip_rows, columns=["seq", "timestamp", "external_ip", "external_ipv6"])
    ip_df["timestamp"] = pd.to_datetime(ip_df["timestamp"])
    return events, ip_df


def _build_dsl(
    rng: np.random.Generator,
    snap: pd.DatetimeIndex,
    end: pd.Timestamp,
    outages: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Generate DSL connection, negotiated parameters, errors, 7-day graph, and spectrum."""
    n = len(snap)
    dlm = _dlm_factor(snap, outages)
    diurnal = np.sin(2 * np.pi * (snap.hour - 4) / 24)

    # DSL connection & negotiated
    ds_kbit = np.clip(249600 * dlm + rng.normal(0, 350, n), 195000, 250000)
    us_kbit = np.clip(42460 * (0.97 + 0.03 * dlm) + rng.normal(0, 80, n), 35000, 42464)
    cap_ds = 271000 + 2500 * np.sin(2 * np.pi * np.arange(n) / 1460) + rng.normal(0, 600, n)
    cap_us = 46100 + 400 * np.sin(2 * np.pi * np.arange(n) / 1460) + rng.normal(0, 120, n)

    # Mark snapshots near an outage for SNR dip and error bursts
    near_outage = np.zeros(n, dtype=bool)
    for b in outages["begin"]:
        near_outage |= np.abs((snap - b).total_seconds()) < 12 * 3600

    snr_ds = np.clip(9.2 - 0.6 * diurnal - 1.8 * near_outage + rng.normal(0, 0.25, n), 5.0, 12.0)
    snr_us = np.clip(8.6 - 0.4 * diurnal - 1.2 * near_outage + rng.normal(0, 0.2, n), 5.0, 11.5)

    dsl_connection = pd.DataFrame(
        {"ds_mbit": ds_kbit / 1000.0, "us_mbit": us_kbit / 1000.0, "line_length_m": 245.0},
        index=snap,
    )
    dsl_negotiated = pd.DataFrame(
        {
            "dslam_max_ds_kbit": np.full(n, 250000.0),
            "dslam_max_us_kbit": np.full(n, 42464.0),
            "capacity_ds_kbit": cap_ds,
            "capacity_us_kbit": cap_us,
            "rate_ds_kbit": ds_kbit,
            "rate_us_kbit": us_kbit,
            "snr_margin_ds_db": snr_ds,
            "snr_margin_us_db": snr_us,
            "attenuation_ds_db": 17.0 + rng.normal(0, 0.15, n),
            "attenuation_us_db": 12.0 + rng.normal(0, 0.12, n),
            "line_length_m": np.full(n, 245.0),
        },
        index=snap,
    )

    # Cumulative ES/SES counters that reset on resyncs (matches real FRITZ!Box behavior)
    es_ds = np.zeros(n, dtype=float)
    es_us = np.zeros(n, dtype=float)
    ses_ds = np.zeros(n, dtype=float)
    ses_us = np.zeros(n, dtype=float)
    outage_ends = sorted(outages["end"])
    o_idx = 0
    for i in range(n):
        reset = False
        while o_idx < len(outage_ends) and outage_ends[o_idx] <= snap[i]:
            reset = True
            o_idx += 1
        prev = 0 if (i == 0 or reset) else i - 1
        spike = 12.0 if near_outage[i] else 1.0
        es_ds[i] = (0.0 if (i == 0 or reset) else es_ds[prev]) + float(rng.poisson(1.4 * spike))
        es_us[i] = (0.0 if (i == 0 or reset) else es_us[prev]) + float(rng.poisson(0.6 * spike))
        ses_ds[i] = (0.0 if (i == 0 or reset) else ses_ds[prev]) + float(rng.poisson(0.15 * spike))
        ses_us[i] = (0.0 if (i == 0 or reset) else ses_us[prev]) + float(rng.poisson(0.05 * spike))

    dsl_errors = pd.DataFrame(
        {
            "es_ds": es_ds,
            "es_us": es_us,
            "ses_ds": ses_ds,
            "ses_us": ses_us,
            "crc_15min_ds": rng.poisson(0.5 + 8.0 * near_outage).astype(float),
            "crc_15min_us": rng.poisson(0.2 + 3.0 * near_outage).astype(float),
            "dtu_uncorr_15min_ds": rng.poisson(0.3 + 5.0 * near_outage).astype(float),
            "dtu_uncorr_15min_us": rng.poisson(0.1 + 1.5 * near_outage).astype(float),
        },
        index=snap,
    )

    # 7-day hourly graph detail aligned with any outages in the last 7 days
    g = _grid(end, 7, "1h")
    gn = len(g)
    resync = np.zeros(gn, dtype=int)
    recent_out = outages[outages["begin"] >= g[0]]
    for b in recent_out["begin"]:
        pos = int(np.argmin(np.abs((g - b).total_seconds())))
        resync[pos] = 1
    near_g = np.convolve(resync, np.ones(5), mode="same") > 0
    dsl_graph = pd.DataFrame(
        {
            "crc_ds": rng.poisson(1.0 + 18.0 * near_g),
            "crc_us": rng.poisson(0.4 + 6.0 * near_g),
            "dtu_ds": rng.poisson(2.0 + 25.0 * near_g),
            "dtu_us": rng.poisson(0.8 + 9.0 * near_g),
            "snr_ds": np.clip(
                9.1 - 0.5 * np.sin(2 * np.pi * g.hour / 24) - 2.2 * near_g + rng.normal(0, 0.2, gn), 5, 12
            ),
            "snr_us": np.clip(
                8.5 - 0.3 * np.sin(2 * np.pi * g.hour / 24) - 1.5 * near_g + rng.normal(0, 0.15, gn), 5, 11
            ),
            "resync": resync,
        },
        index=g,
    )

    # VDSL2 35b spectrum (512 tone groups up to ~35.3 MHz)
    k = np.arange(512)
    freq_khz = k * 69.0
    snr_spec = np.clip(
        48.0 - 0.065 * k - 8.0 * np.exp(-(((k - 140) / 18) ** 2)) + rng.normal(0, 0.9, len(k)), 4.0, 52.0
    )
    # Guard bands at very low frequencies
    snr_spec[:4] = 0.0
    bits = np.clip(np.floor((snr_spec - 6.0) / 3.0), 0, 15).astype(float)
    bits[:4] = 0.0
    spectrum = pd.DataFrame(
        {
            "tone_group": k,
            "frequency_khz": freq_khz,
            "snr_db": snr_spec,
            "bits": bits,
            "max_bits": np.where(k < 4, 0.0, 15.0),
        }
    )

    return dsl_connection, dsl_negotiated, dsl_errors, dsl_graph, spectrum


def _build_traffic(rng: np.random.Generator, snap: pd.DatetimeIndex) -> pd.DataFrame:
    """Generate consistent daily and monthly traffic counters."""
    days = pd.date_range(snap[0].normalize() - pd.Timedelta(days=35), snap[-1].normalize(), freq="1D")
    weekend = (days.dayofweek >= 5).astype(float)
    seasonal = 1.0 + 0.18 * np.cos(2 * np.pi * (days.dayofyear - 15) / 365.25)
    daily_rx = np.clip((18.0 + 9.0 * weekend) * seasonal + rng.normal(0, 4.5, len(days)), 4.0, 65.0)
    daily_tx = np.clip((1.8 + 0.8 * weekend) * seasonal + rng.normal(0, 0.6, len(days)), 0.3, 12.0)
    day_rx = pd.Series(daily_rx, index=days)
    day_tx = pd.Series(daily_tx, index=days)

    # Monthly cumulative totals per day
    month_key = days.to_period("M")
    cum_rx = day_rx.groupby(month_key).cumsum()
    cum_tx = day_tx.groupby(month_key).cumsum()
    month_totals_rx = day_rx.groupby(month_key).sum()
    month_totals_tx = day_tx.groupby(month_key).sum()

    snap_day = snap.normalize()
    frac = (snap.hour + snap.minute / 60.0) / 24.0
    prev_day = snap_day - pd.Timedelta(days=1)
    prev_month = snap.to_period("M") - 1

    today_rx = day_rx.reindex(snap_day).to_numpy() * frac
    today_tx = day_tx.reindex(snap_day).to_numpy() * frac
    yest_rx = day_rx.reindex(prev_day).to_numpy()
    yest_tx = day_tx.reindex(prev_day).to_numpy()
    this_m_rx = cum_rx.reindex(snap_day).to_numpy() - day_rx.reindex(snap_day).to_numpy() * (1.0 - frac)
    this_m_tx = cum_tx.reindex(snap_day).to_numpy() - day_tx.reindex(snap_day).to_numpy() * (1.0 - frac)
    last_m_rx = month_totals_rx.reindex(prev_month).fillna(600.0).to_numpy()
    last_m_tx = month_totals_tx.reindex(prev_month).fillna(55.0).to_numpy()

    return pd.DataFrame(
        {
            "today_rx_gib": today_rx,
            "today_tx_gib": today_tx,
            "yesterday_rx_gib": yest_rx,
            "yesterday_tx_gib": yest_tx,
            "this_month_rx_gib": this_m_rx,
            "this_month_tx_gib": this_m_tx,
            "last_month_rx_gib": last_m_rx,
            "last_month_tx_gib": last_m_tx,
            "box_time": snap,
        },
        index=snap,
    )


def _build_devices(
    rng: np.random.Generator, snap: pd.DatetimeIndex, end: pd.Timestamp
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Generate device counts, device history (with churn), and latest device table."""
    n = len(snap)
    evening = np.exp(-((((snap.hour - 20) % 24) / 6.0) ** 2))
    wlan_active = np.clip(np.round(10 + 7 * evening + rng.normal(0, 1.5, n)), 5, 22).astype(int)
    lan_active = np.clip(np.round(7 + 2 * evening + rng.normal(0, 0.8, n)), 5, 11).astype(int)
    active = wlan_active + lan_active
    online = active + rng.integers(1, 5, n)
    total = np.full(n, 38) + np.linspace(0, 4, n).astype(int)

    devices_count = pd.DataFrame(
        {"total": total, "active": active, "online": online, "wlan": wlan_active, "ethernet": lan_active},
        index=snap,
    )

    # Device history (sampled every ~2 days for realistic monthly/weekly churn)
    hist_rows = []
    for i, ts in enumerate(snap[::8]):
        for mac, name, *_ in _DEMO_DEVICES[:-1]:
            hist_rows.append((ts, mac, mac, name, True, True))
        # Periodic guest / temporary IoT devices to produce visible churn
        guest_id = i // 15
        hist_rows.append(
            (
                ts,
                f"02:00:00:99:{guest_id:02x}:01",
                f"02:00:00:99:{guest_id:02x}:01",
                f"Gast-Gerät-{guest_id + 1}",
                True,
                True,
            )
        )
        if i % 3 == 0:
            hist_rows.append((ts, "02:00:00:10:00:18", "02:00:00:10:00:18", "Gast-Laptop", True, True))
    devices_history = pd.DataFrame(hist_rows, columns=["datetime", "key", "mac", "name", "active", "online"]).set_index(
        "datetime"
    )

    latest_rows = []
    for idx, (mac, name, ip, conn, speed, vendor, dev_class) in enumerate(_DEMO_DEVICES):
        is_active = idx < 15
        is_online = idx < 16
        last_used = (
            end - pd.Timedelta(minutes=int(rng.integers(1, 30)))
            if is_active
            else end - pd.Timedelta(days=int(rng.integers(2, 14)))
        )
        latest_rows.append(
            {
                "key": mac,
                "mac": mac,
                "name": name,
                "ip": ip,
                "active": is_active,
                "online": is_online,
                "connection": conn,
                "speed": speed,
                "lastused": last_used,
                "vendor": vendor,
                "device_class": dev_class,
            }
        )
    devices_latest = pd.DataFrame(latest_rows)
    return devices_count, devices_history, devices_latest
