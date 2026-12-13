"""Page "Geräte" / "Devices": connected devices over time and the current device table."""

import pandas as pd
import streamlit as st

from fritzboxmonitoring.analysis.domains import devices as devices_analysis
from fritzboxmonitoring.webapp import data, i18n, state, ui
from fritzboxmonitoring.webapp.charts import devices as device_charts


def render() -> None:
    """Render the devices page."""
    lang = state.get_lang()
    ds = data.get_dataset()
    st.title(i18n.tr("devices.title", lang))
    st.caption(i18n.tr("devices.caption", lang))
    ui.show(device_charts.counts(state.filter_df(ds.devices_count), lang=lang), "devices_counts")
    unit = st.radio(
        i18n.tr("devices.churn_freq", lang),
        ["ME", "W"],
        format_func=lambda u: i18n.tr("common.month" if u == "ME" else "common.week", lang),
        horizontal=True,
        key="devices_churn_freq",
    )
    churn = devices_analysis.device_churn(ds.devices_history, unit)
    ui.show(device_charts.churn(state.filter_df(churn), lang=lang), "devices_churn")

    st.subheader(i18n.tr("devices.latest_subheader", lang))
    latest = ds.devices_latest()
    col1, col2 = st.columns([3, 1])
    query = col1.text_input(i18n.tr("devices.search", lang), key="devices_search")
    only_active = col2.toggle(i18n.tr("devices.only_active", lang), key="devices_only_active")
    if only_active and "active" in latest:
        latest = latest[latest["active"].astype(bool)]
    if query and len(latest):
        haystack = latest[[c for c in ("name", "ip", "mac", "vendor") if c in latest]].astype(str).agg(" ".join, axis=1)
        latest = latest[haystack.str.contains(query, case=False, regex=False)]
    cols = [
        c
        for c in ("name", "ip", "mac", "connection", "active", "online", "speed", "lastused", "vendor", "device_class")
        if c in latest
    ]
    ui.table(
        latest[cols] if len(latest) else pd.DataFrame(columns=cols),
        column_config={
            "name": st.column_config.TextColumn(i18n.tr("devices.col_name", lang)),
            "ip": st.column_config.TextColumn(i18n.tr("devices.col_ip", lang)),
            "mac": st.column_config.TextColumn(i18n.tr("devices.col_mac", lang)),
            "connection": st.column_config.TextColumn(i18n.tr("devices.col_connection", lang)),
            "active": st.column_config.CheckboxColumn(i18n.tr("devices.col_active", lang)),
            "online": st.column_config.CheckboxColumn(i18n.tr("devices.col_online", lang)),
            "speed": st.column_config.NumberColumn(i18n.tr("devices.col_speed", lang), format="%d"),
            "lastused": st.column_config.DatetimeColumn(
                i18n.tr("devices.col_lastused", lang), format=i18n.ST_DATETIME_FMT[lang]
            ),
            "vendor": st.column_config.TextColumn(i18n.tr("devices.col_vendor", lang)),
            "device_class": st.column_config.TextColumn(i18n.tr("devices.col_class", lang)),
        },
    )
    st.caption(i18n.tr("devices.shown_count", lang, count=len(latest)))
