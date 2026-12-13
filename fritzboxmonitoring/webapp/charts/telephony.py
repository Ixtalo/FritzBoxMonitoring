"""Telephony charts (aggregates only)."""

import pandas as pd
import plotly.graph_objects as go

from fritzboxmonitoring.webapp import i18n
from fritzboxmonitoring.webapp.charts import theme
from fritzboxmonitoring.webapp.charts.theme import COLORS, empty_figure, is_empty, style


CALL_COLORS = {
    "eingehend": COLORS["downstream"],
    "verpasst": COLORS["error"],
    "abgewiesen": COLORS["neutral"],
    "ausgehend": COLORS["upstream"],
}


def per_day(calls: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Plot calls per day, stacked by call type.

    :param calls: ``Dataset.calls``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.calls.per_day_title", lang)
    if is_empty(calls):
        return empty_figure(title=title, lang=lang)
    table = calls.groupby([pd.Grouper(freq="1D"), "call_type_label"]).size().unstack(fill_value=0)
    names = {k: i18n.translate_call_type(k, lang) for k in CALL_COLORS}
    fig = go.Figure(theme.stacked_bars(table, CALL_COLORS, names))
    return theme.finish_time_bars(fig, title, 340, i18n.tr("chart.calls.y_count", lang), daily=True, lang=lang)


def weekday_hour(calls: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Plot calls by weekday and hour.

    :param calls: ``Dataset.calls``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    s = pd.Series(1, index=pd.DatetimeIndex(calls.index))
    return theme.weekday_hour_heatmap(
        s,
        "count",
        i18n.tr("chart.calls.weekday_title", lang),
        i18n.tr("chart.calls.calls", lang),
        colorscale="Blues",
        lang=lang,
    )


def duration_histogram(calls: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Plot a histogram of the call durations (answered calls only).

    :param calls: ``Dataset.calls``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.calls.duration_title", lang)
    if is_empty(calls):
        return empty_figure(title=title, lang=lang)
    minutes = calls["duration"].dt.total_seconds() / 60
    minutes = minutes[minutes > 0]
    if minutes.empty:
        return empty_figure(title=title, lang=lang)
    fig = go.Figure(
        go.Histogram(x=minutes, nbinsx=30, marker_color=theme.PALETTE[0], name=i18n.tr("chart.calls.talk", lang))
    )
    style(fig, title, 320, hovermode="closest", lang=lang)
    fig.update_xaxes(title_text=i18n.tr("common.duration_min", lang))
    fig.update_yaxes(title_text=i18n.tr("chart.calls.y_talks", lang))
    return fig
