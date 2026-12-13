"""Page "WLAN" / "Wi-Fi": airtime, channels and neighbouring networks."""

import streamlit as st

from fritzboxmonitoring.webapp import data, figure_cache, i18n, state, ui
from fritzboxmonitoring.webapp.charts import wlan as wlan_charts


BAND_KEYS = ["24ghz", "5ghz"]


def render() -> None:
    """Render the WLAN page."""
    lang = state.get_lang()
    ds = data.get_dataset()
    start, end = state.get_range()
    st.title(i18n.tr("wlan.title", lang))
    st.caption(i18n.tr("wlan.caption", lang))
    left, right = st.columns([1, 2])
    with left:
        band = st.radio(
            i18n.tr("wlan.band_label", lang),
            BAND_KEYS,
            format_func=lambda b: i18n.tr("wlan.band_24" if b == "24ghz" else "wlan.band_5", lang),
            horizontal=True,
            key="wlan_band",
        )
    with right:
        threshold = st.slider(i18n.tr("wlan.threshold_slider", lang), 0, 100, 50, key="wlan_threshold")
    t_air, t_chan, t_neigh = st.tabs(
        [
            i18n.tr("wlan.tab_airtime", lang),
            i18n.tr("wlan.tab_channels", lang),
            i18n.tr("wlan.tab_neighbors", lang),
        ]
    )
    with t_air:
        if band == "24ghz" or len(ds.airtime(band)):
            fig_line, fig_heat, fig_box = figure_cache.airtime_figures(
                ds, data.dataset_key(ds), band, start, end, float(threshold), lang=lang
            )
            ui.show(fig_line, f"wlan_airtime_{band}")
            col1, col2 = st.columns(2)
            with col1:
                ui.show(fig_heat, f"wlan_heat_{band}")
            with col2:
                ui.show(fig_box, f"wlan_box_{band}")
            if not ds.wlan_timer().points:
                st.info(i18n.tr("wlan.no_timer_info", lang))
        else:
            st.info(i18n.tr("wlan.no_airtime_info", lang))
    with t_chan:
        st.caption(i18n.tr("wlan.channels_caption", lang))
        channels = state.filter_df(ds.channels)
        ui.show(wlan_charts.channel_history(channels, lang=lang), "wlan_channel_history")
        ui.show(wlan_charts.channel_usage(channels, lang=lang), "wlan_channel_usage")
    with t_neigh:
        st.caption(i18n.tr("wlan.neighbors_caption", lang))
        ui.show(wlan_charts.neighbors_timeline(state.filter_df(ds.neighbors_count), lang=lang), "wlan_neighbors_time")
        ui.show(wlan_charts.neighbors_per_channel(ds.neighbors_latest(), lang=lang), "wlan_neighbors_channel")
