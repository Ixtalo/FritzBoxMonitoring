"""Device charts: connected devices over time and churn."""

import pandas as pd
import plotly.graph_objects as go

from fritzboxmonitoring.webapp import i18n
from fritzboxmonitoring.webapp.charts import theme
from fritzboxmonitoring.webapp.charts.theme import COLORS, add_line, empty_figure, is_empty, new_figure


def counts(df: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Plot the number of active/online/WLAN/LAN devices over time.

    :param df: ``Dataset.devices_count``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.devices.counts_title", lang)
    if is_empty(df):
        return empty_figure(title=title, lang=lang)
    fig = new_figure(1, 1, title, height=380, lang=lang)
    series = (
        ("active", i18n.tr("chart.devices.active", lang)),
        ("online", i18n.tr("chart.devices.online", lang)),
        ("wlan", i18n.tr("chart.devices.wlan", lang)),
        ("ethernet", i18n.tr("chart.devices.lan", lang)),
    )
    for col, name in series:
        if col in df:
            d = theme.resample_for_plot(df[[col]])
            add_line(fig, d.index, d[col], name, theme.PALETTE[len(fig.data) % 8])
    fig.update_yaxes(title_text=i18n.tr("chart.devices.y_count", lang), rangemode="tozero")
    theme.time_axes(fig, lang=lang)
    theme.add_range_selector(fig, lang=lang)
    return fig


def churn(df: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Plot new and disappeared devices per period.

    :param df: Output of ``traffic.device_churn`` (new, disappeared).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.devices.churn_title", lang)
    if is_empty(df):
        return empty_figure(title=title, lang=lang)
    bars = theme.stacked_bars(
        df,
        {"new": COLORS["ok"], "disappeared": COLORS["error"]},
        {"new": i18n.tr("chart.devices.new", lang), "disappeared": i18n.tr("chart.devices.disappeared", lang)},
    )
    return theme.finish_time_bars(
        go.Figure(bars), title, 340, i18n.tr("chart.devices.y_count", lang), barmode="group", lang=lang
    )
