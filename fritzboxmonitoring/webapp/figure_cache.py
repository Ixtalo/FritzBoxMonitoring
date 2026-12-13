"""Cached Plotly figure builders for heavy time series in the Streamlit web app."""

import pandas as pd
import streamlit as st

from fritzboxmonitoring.webapp import i18n
from fritzboxmonitoring.webapp.charts import system as system_charts
from fritzboxmonitoring.webapp.charts import wlan as wlan_charts


def _slice(df: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    return df[(df.index >= start) & (df.index <= end)]


@st.cache_data(show_spinner=False, max_entries=32)
def airtime_figures(
    _ds, key: int, band: str, start: pd.Timestamp, end: pd.Timestamp, threshold: float, lang: str = i18n.DEFAULT_LANG
):
    """Build the three airtime figures of a band for a period (cached, the 1-min data is large).

    :param _ds: Dataset (not hashed).
    :param key: :func:`dataset_key` of ``_ds`` (invalidates the cache after a reload).
    :param band: ``24ghz`` or ``5ghz``.
    :param start: Period start.
    :param end: Period end.
    :param threshold: Threshold in percent.
    :param lang: UI language (part of cache key).
    :return: Tuple (time series, heatmap, box plot).
    """
    del key  # cache key only
    df = _slice(_ds.airtime(band), start, end)
    label = i18n.tr("wlan.band_24" if band == "24ghz" else "wlan.band_5", lang)
    return (
        wlan_charts.airtime(df, threshold, label, lang=lang),
        wlan_charts.airtime_heatmap(df, lang=lang),
        wlan_charts.airtime_timer_box(df, _ds.wlan_timer(), lang=lang),
    )


@st.cache_data(show_spinner=False, max_entries=32)
def system_figures(_ds, key: int, start: pd.Timestamp, end: pd.Timestamp, lang: str = i18n.DEFAULT_LANG):
    """Build the system figures for a period (cached, ~250k rows).

    :param _ds: Dataset (not hashed).
    :param key: :func:`dataset_key` of ``_ds`` (invalidates the cache after a reload).
    :param start: Period start.
    :param end: Period end.
    :param lang: UI language (part of cache key).
    :return: Dict name -> figure.
    """
    del key  # cache key only
    df = _slice(_ds.system, start, end)
    figs = {}
    for col in ("cpu_usage", "cpu_temperature", "ram_usage"):
        figs[f"band_{col}"] = system_charts.daily_band(df, col, lang=lang)
        figs[f"hist_{col}"] = system_charts.histogram(df, col, lang=lang)
    figs["heatmap"] = system_charts.temperature_heatmap(df, lang=lang)
    return figs
