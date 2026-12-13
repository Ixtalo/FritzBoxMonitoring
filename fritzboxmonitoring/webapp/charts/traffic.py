"""Traffic charts: monthly, daily and yearly volume."""

import pandas as pd
import plotly.graph_objects as go

from fritzboxmonitoring.webapp import i18n
from fritzboxmonitoring.webapp.charts import theme
from fritzboxmonitoring.webapp.charts.theme import COLORS, empty_figure, is_empty, style


def _grouped(
    x, rx, tx, title: str, height: int = 360, time_axis: bool = True, lang: str = i18n.DEFAULT_LANG
) -> go.Figure:
    ytitle = i18n.tr("chart.traffic.y_title", lang)
    fig = go.Figure()
    fig.add_trace(go.Bar(x=x, y=rx, name="Downstream", marker_color=COLORS["downstream"]))
    fig.add_trace(go.Bar(x=x, y=tx, name="Upstream", marker_color=COLORS["upstream"]))
    if time_axis:
        return theme.finish_time_bars(fig, title, height, ytitle, barmode="group", lang=lang)
    style(fig, title, height, lang=lang)
    fig.update_layout(barmode="group")
    fig.update_yaxes(title_text=ytitle)
    return fig


def monthly_bars(monthly: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Monthly volume, downstream and upstream grouped.

    :param monthly: ``traffic.monthly_traffic`` output (rx_gib, tx_gib).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.traffic.month_title", lang)
    if is_empty(monthly):
        return empty_figure(title=title, lang=lang)
    fig = _grouped(monthly.index, monthly["rx_gib"], monthly["tx_gib"], title, lang=lang)
    fig.update_xaxes(tickformat="%m/%Y" if lang == "de" else "%Y-%m", hoverformat="%B %Y")
    return fig


def daily_bars(daily: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Daily volume, downstream and upstream grouped.

    :param daily: ``traffic.daily_traffic`` output (rx_gib, tx_gib).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.traffic.day_title", lang)
    if is_empty(daily):
        return empty_figure(title=title, lang=lang)
    fig = _grouped(daily.index, daily["rx_gib"], daily["tx_gib"], title, lang=lang)
    fig.update_xaxes(hoverformat=i18n.hover_date(lang))
    theme.add_range_selector(fig, lang=lang)
    return fig


def yearly_totals(monthly: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Yearly totals derived from the monthly volume.

    :param monthly: ``traffic.monthly_traffic`` output.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.traffic.year_title", lang)
    if is_empty(monthly):
        return empty_figure(title=title, lang=lang)
    yearly = monthly[["rx_gib", "tx_gib"]].groupby(monthly.index.year).sum()
    fig = _grouped(yearly.index.astype(str), yearly["rx_gib"], yearly["tx_gib"], title, time_axis=False, lang=lang)
    fig.update_xaxes(type="category", title_text=i18n.tr("common.year", lang))
    return fig
