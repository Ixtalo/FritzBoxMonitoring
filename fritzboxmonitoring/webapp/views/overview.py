"""Page "Übersicht" / "Overview": key figures, sparklines and the latest warnings."""

import pandas as pd
import streamlit as st

from fritzboxmonitoring.analysis.domains import traffic as traffic_analysis
from fritzboxmonitoring.analysis.parsers.devicelog import window_availability
from fritzboxmonitoring.webapp import data, i18n, metrics, state, ui
from fritzboxmonitoring.webapp.charts import overview as overview_charts
from fritzboxmonitoring.webapp.charts.theme import COLORS, PALETTE


SLA = 97.0


def _sync_metrics(ds, ref: pd.Timestamp | None, lang: str) -> None:
    conn, neg = ds.dsl_connection, ds.dsl_negotiated
    cols = st.columns(4)
    for col, (label_key, series, unit) in zip(
        cols[:2],
        [("overview.sync_ds", conn["ds_mbit"], "Mbit/s"), ("overview.sync_us", conn["us_mbit"], "Mbit/s")],
        strict=True,
    ):
        now = metrics.latest(series)
        before = metrics.value_ago(series, ref, 30) if ref is not None else None
        col.metric(
            i18n.tr(label_key, lang),
            ui.fmt_num(now, 1, unit, lang=lang),
            ui.signed(None if now is None or before is None else now - before, 1, unit, lang=lang),
            help=i18n.tr("overview.sync_help", lang),
        )
    snr = neg["snr_margin_ds_db"] if "snr_margin_ds_db" in neg else pd.Series(dtype=float)
    now = metrics.latest(snr)
    before = metrics.value_ago(snr, ref, 30) if ref is not None else None
    cols[2].metric(
        i18n.tr("overview.snr_ds", lang),
        ui.fmt_num(now, 1, "dB", lang=lang),
        ui.signed(None if now is None or before is None else now - before, 1, "dB", lang=lang),
        help=i18n.tr("overview.snr_help", lang),
    )
    firmware = metrics.latest(ds.firmware["version"]) if "version" in ds.firmware else None
    cols[3].metric(i18n.tr("overview.firmware", lang), str(firmware) if firmware else "\u2013")


def _availability_metrics(ds, start: pd.Timestamp, end: pd.Timestamp, lang: str) -> None:
    cols = st.columns(4)
    period = window_availability(ds.log_span, ds.outages, start, end)
    if period is None:
        cols[0].metric(
            i18n.tr("overview.avail_period", lang),
            "\u2013",
            help=i18n.tr("overview.avail_period_missing", lang),
        )
    else:
        cols[0].metric(
            i18n.tr("overview.avail_period", lang),
            ui.fmt_num(period["availability_pct"], 3, "%", lang=lang),
            i18n.tr(
                "overview.avail_sla_delta",
                lang,
                delta=ui.signed(period["availability_pct"] - SLA, 2, lang=lang),
                sla=f"{SLA:g}",
            ),
            help=i18n.tr("overview.avail_sla_help", lang, sla=f"{SLA:g}"),
        )
    year = end.year
    yearly = ds.availability("YE")
    row = yearly[yearly.index.year == year] if len(yearly) else yearly
    if len(row):
        pct = float(row["availability_pct"].iloc[0])
        cols[1].metric(
            i18n.tr("overview.avail_year", lang, year=year),
            ui.fmt_num(pct, 3, "%", lang=lang),
            i18n.tr("overview.avail_sla_delta", lang, delta=ui.signed(pct - SLA, 2, lang=lang), sla=f"{SLA:g}"),
        )
    else:
        cols[1].metric(i18n.tr("overview.avail_year", lang, year=year), "\u2013")
    out = state.filter_df(ds.outages)
    total = out["duration"].sum() if len(out) else pd.Timedelta(0)
    cols[2].metric(
        i18n.tr("overview.outages_period", lang),
        str(len(out)),
        i18n.tr("overview.total_suffix", lang, dur=ui.fmt_duration(total)),
        delta_color="off",
    )
    monthly = traffic_analysis.monthly_traffic(ds.traffic)
    if len(monthly):
        last = monthly.iloc[-1]
        cols[3].metric(
            i18n.tr("overview.traffic_month", lang),
            ui.fmt_num(last["rx_gib"] + last["tx_gib"], 0, "GiB", lang=lang),
            f"↓ {ui.fmt_num(last['rx_gib'], 0, lang=lang)} / ↑ {ui.fmt_num(last['tx_gib'], 0, lang=lang)} GiB",
            delta_color="off",
        )
    else:
        cols[3].metric(i18n.tr("overview.traffic_month", lang), "\u2013")


def _device_metrics(ds, lang: str) -> None:
    cols = st.columns(4)
    active = metrics.latest(ds.devices_count["active"]) if "active" in ds.devices_count else None
    cols[0].metric(i18n.tr("overview.active_devices", lang), "\u2013" if active is None else str(int(active)))
    temp = metrics.latest(ds.system["cpu_temperature"]) if "cpu_temperature" in ds.system else None
    cols[1].metric(i18n.tr("overview.cpu_temp", lang), ui.fmt_num(temp, 0, "°C", lang=lang))


def render() -> None:
    """Render the overview page."""
    lang = state.get_lang()
    ds = data.get_dataset()
    start, end = state.get_range()
    st.title(i18n.tr("overview.title", lang))
    st.caption(i18n.tr("overview.caption", lang))
    conn = ds.dsl_connection
    ref = conn.index.max() if len(conn) else None
    _sync_metrics(ds, ref, lang)
    _availability_metrics(ds, start, end, lang)
    _device_metrics(ds, lang)

    st.subheader(i18n.tr("overview.trend_subheader", lang))
    neg = state.filter_df(ds.dsl_negotiated)
    cpu = (
        state.filter_df(ds.system)["cpu_temperature"].resample("1D").mean()
        if len(ds.system)
        else pd.Series(dtype=float)
    )
    sparks = [
        ("ds", i18n.tr("overview.spark_ds", lang), state.filter_df(conn)["ds_mbit"], COLORS["downstream"]),
        (
            "snr",
            i18n.tr("overview.spark_snr", lang),
            neg["snr_margin_ds_db"] if "snr_margin_ds_db" in neg else pd.Series(dtype=float),
            PALETTE[2],
        ),
        ("cpu", i18n.tr("overview.spark_cpu", lang), cpu, COLORS["error"]),
        ("devices", i18n.tr("overview.spark_devices", lang), state.filter_df(ds.devices_count)["active"], PALETTE[3]),
    ]
    for col, (spark_key, title, series, color) in zip(st.columns(4), sparks, strict=True):
        with col:
            st.caption(title)
            ui.show(overview_charts.sparkline(series, color, lang=lang), f"overview_spark_{spark_key}")

    st.subheader(i18n.tr("overview.warnings_subheader", lang))
    ev = ds.events
    recent = ev[ev["severity"].isin(["warning", "error"])].tail(10).iloc[::-1] if len(ev) else ev
    if recent.empty:
        st.info(i18n.tr("overview.no_warnings", lang))
    else:
        col_time = i18n.tr("overview.col_time", lang)
        table = pd.DataFrame(
            {
                col_time: recent.index,
                i18n.tr("overview.col_severity", lang): recent["severity"].map(
                    lambda s: i18n.translate_severity(s, lang)
                ),
                i18n.tr("overview.col_category", lang): recent["category"].map(
                    lambda c: i18n.translate_event_category(c, lang)
                ),
                i18n.tr("overview.col_message", lang): recent["message"],
            }
        )
        ui.table(
            table,
            column_config={col_time: st.column_config.DatetimeColumn(col_time, format=i18n.ST_DATETIME_SEC_FMT[lang])},
        )
    ui.stale_log_hint(ds, state.data_bounds(ds)[1])
