"""DECT charts: channel, interference and handsets."""

import pandas as pd
import plotly.graph_objects as go

from fritzboxmonitoring.webapp import i18n
from fritzboxmonitoring.webapp.charts import theme
from fritzboxmonitoring.webapp.charts.theme import COLORS, add_line, empty_figure, is_empty, new_figure


def channel(df: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """DECT channel over time.

    :param df: ``Dataset.dect``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.dect.channel_title", lang)
    if is_empty(df) or df["channel"].isna().all():
        return empty_figure(title=title, lang=lang)
    fig = new_figure(1, 1, title, height=280, lang=lang)
    ch_label = i18n.tr("chart.dect.channel", lang)
    add_line(fig, df.index, df["channel"], ch_label, theme.PALETTE[0], shape="hv")
    fig.update_yaxes(title_text=ch_label)
    theme.time_axes(fig, lang=lang)
    return fig


def interference(df: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Mean and maximum DECT interference.

    :param df: ``Dataset.dect``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.dect.interference_title", lang)
    if is_empty(df) or df[["interference_mean", "interference_max"]].isna().all().all():
        return empty_figure(title=title, lang=lang)
    fig = new_figure(1, 1, title, height=320, lang=lang)
    add_line(fig, df.index, df["interference_max"], i18n.tr("common.maximum", lang), COLORS["error"], width=1)
    add_line(fig, df.index, df["interference_mean"], i18n.tr("common.mean", lang), theme.PALETTE[0])
    fig.update_yaxes(title_text=i18n.tr("chart.dect.interference_y", lang), rangemode="tozero")
    theme.time_axes(fig, lang=lang)
    return fig


def handsets(df: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Plot connected and registered handsets over time.

    :param df: ``Dataset.dect``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.dect.handsets_title", lang)
    if is_empty(df) or df["handsets_connected"].isna().all():
        return empty_figure(title=title, lang=lang)
    fig = new_figure(1, 1, title, height=280, lang=lang)
    add_line(
        fig,
        df.index,
        df["handsets_total"],
        i18n.tr("chart.dect.registered", lang),
        COLORS["neutral"],
        dash="dash",
        shape="hv",
    )
    add_line(fig, df.index, df["handsets_connected"], i18n.tr("chart.dect.connected", lang), COLORS["ok"], shape="hv")
    fig.update_yaxes(title_text=i18n.tr("common.count", lang), rangemode="tozero")
    theme.time_axes(fig, lang=lang)
    return fig
