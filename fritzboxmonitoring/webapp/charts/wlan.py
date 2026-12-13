"""WLAN charts: airtime, channels and neighbouring networks."""

import pandas as pd
import plotly.graph_objects as go

from fritzboxmonitoring.analysis.domains.wlan import WlanTimer
from fritzboxmonitoring.webapp import i18n
from fritzboxmonitoring.webapp.charts import theme
from fritzboxmonitoring.webapp.charts.theme import (
    BAND_COLORS,
    COLORS,
    add_line,
    empty_figure,
    is_empty,
    new_figure,
    resample_for_plot,
    style,
)


def _hourly(df: pd.DataFrame) -> pd.Series:
    return df["airtime_pct"].resample("1h").mean()


def airtime(
    df: pd.DataFrame, threshold: float | None = None, band: str = "", lang: str = i18n.DEFAULT_LANG
) -> go.Figure:
    """Airtime: hourly maximum (thin) and 24 h rolling mean (bold) with an optional threshold line.

    :param df: ``Dataset.airtime(band)`` (airtime_pct, 1 min resolution).
    :param threshold: Threshold in percent (None = no line).
    :param band: Band label for the title.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.wlan.airtime_title", lang, band=band).strip()
    if is_empty(df):
        return empty_figure(title=title, lang=lang)
    hourly = df["airtime_pct"].resample("1h")
    peak = resample_for_plot(hourly.max().to_frame("v"), how="max")["v"]
    mean = hourly.mean().rolling(24, min_periods=6).mean()
    mean = resample_for_plot(mean.to_frame("v"))["v"]
    fig = new_figure(1, 1, title, height=420, lang=lang)
    add_line(
        fig,
        peak.index,
        peak,
        i18n.tr("chart.wlan.hourly_max", lang),
        COLORS["downstream"],
        width=0.8,
        opacity=0.45,
        hovertemplate="%{y:.0f} %",
    )
    add_line(
        fig,
        mean.index,
        mean,
        i18n.tr("chart.wlan.rolling_mean", lang),
        COLORS["downstream"],
        width=2.5,
        hovertemplate="%{y:.1f} %",
    )
    if threshold is not None:
        fig.add_hline(
            y=threshold,
            line_dash="dash",
            line_color=COLORS["error"],
            annotation_text=i18n.tr("chart.wlan.threshold_line", lang, threshold=f"{threshold:g}"),
        )
    fig.update_yaxes(title_text="Airtime [%]", rangemode="tozero")
    theme.time_axes(fig, lang=lang)
    theme.add_range_selector(fig, lang=lang)
    return fig


def airtime_heatmap(df: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Mean airtime by weekday and hour.

    :param df: ``Dataset.airtime(band)``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.wlan.heatmap_title", lang)
    if is_empty(df):
        return empty_figure(title=title, lang=lang)
    return theme.weekday_hour_heatmap(_hourly(df), "mean", title, "Airtime [%]", colorscale="YlOrRd", lang=lang)


def airtime_timer_box(df: pd.DataFrame, timer: WlanTimer, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Airtime distribution while the WLAN is on versus switched off by the time switch.

    :param df: ``Dataset.airtime(band)``.
    :param timer: ``Dataset.wlan_timer()``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.wlan.box_title", lang)
    if is_empty(df):
        return empty_figure(title=title, lang=lang)
    hourly = _hourly(df).dropna()
    off = pd.Series(timer.is_off(pd.DatetimeIndex(hourly.index)), index=hourly.index)
    fig = go.Figure()
    for name, values, color in (
        (i18n.tr("chart.wlan.on", lang), hourly[~off], COLORS["ok"]),
        (i18n.tr("chart.wlan.off_timer", lang), hourly[off], COLORS["neutral"]),
    ):
        if len(values):
            fig.add_trace(go.Box(y=values, name=name, marker_color=color, boxmean=True))
    if not fig.data:
        return empty_figure(title=title, lang=lang)
    style(fig, title, 380, hovermode="closest", lang=lang)
    fig.update_yaxes(title_text="Airtime [%]")
    return fig


def channel_history(channels: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Plot the used channel over time as step chart, one subplot per band.

    :param channels: ``Dataset.channels`` (band, channel).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.wlan.channel_history_title", lang)
    if is_empty(channels):
        return empty_figure(title=title, lang=lang)
    bands = [b for b in ("2.4 GHz", "5 GHz") if (channels["band"] == b).any()]
    fig = new_figure(len(bands), 1, title, height=200 * len(bands) + 100, subplot_titles=bands, lang=lang)
    for row, band in enumerate(bands, start=1):
        sub = channels[channels["band"] == band]
        add_line(
            fig, sub.index, sub["channel"], band, BAND_COLORS[band], row=row, shape="hv", showlegend=False, width=1.5
        )
    fig.update_yaxes(title_text=i18n.tr("chart.wlan.channel", lang))
    theme.time_axes(fig, lang=lang)
    return fig


def channel_usage(channels: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Share of snapshots per channel and band.

    :param channels: ``Dataset.channels``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.wlan.channel_usage_title", lang)
    if is_empty(channels):
        return empty_figure(title=title, lang=lang)
    fig = go.Figure()
    for band in ("2.4 GHz", "5 GHz"):
        sub = channels[channels["band"] == band]
        if sub.empty:
            continue
        share = sub["channel"].value_counts(normalize=True).sort_index() * 100
        fig.add_trace(
            go.Bar(x=share.index.astype(int).astype(str), y=share.to_numpy(), name=band, marker_color=BAND_COLORS[band])
        )
    style(fig, title, 340, hovermode="closest", lang=lang)
    fig.update_xaxes(title_text=i18n.tr("chart.wlan.channel", lang), type="category")
    fig.update_yaxes(title_text=i18n.tr("chart.wlan.share_pct", lang))
    return fig


def neighbors_timeline(counts: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Plot the number of neighbouring networks over time.

    :param counts: ``Dataset.neighbors_count``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.wlan.neighbors_time_title", lang)
    if is_empty(counts):
        return empty_figure(title=title, lang=lang)
    fig = new_figure(1, 1, title, height=340, lang=lang)
    band_24 = i18n.tr("wlan.band_24", lang)
    band_5 = i18n.tr("wlan.band_5", lang)
    for col, name, band in (("networks_2ghz", band_24, "2.4 GHz"), ("networks_5ghz", band_5, "5 GHz")):
        if col in counts:
            add_line(fig, counts.index, counts[col], name, BAND_COLORS[band], shape="hv")
    fig.update_yaxes(title_text=i18n.tr("chart.wlan.num_networks", lang), rangemode="tozero")
    theme.time_axes(fig, lang=lang)
    return fig


def neighbors_per_channel(neighbors: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Neighbouring networks per channel (latest scan), colored by band.

    :param neighbors: ``Dataset.neighbors_latest()`` (band, channel).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.wlan.neighbors_ch_title", lang)
    if is_empty(neighbors):
        return empty_figure(title=title, lang=lang)
    fig = go.Figure()
    for band in sorted(neighbors["band"].dropna().unique()):
        per = neighbors[neighbors["band"] == band]["channel"].value_counts().sort_index()
        fig.add_trace(
            go.Bar(
                x=per.index.astype(int).astype(str),
                y=per.to_numpy(),
                name=band,
                marker_color=BAND_COLORS.get(band, theme.PALETTE[7]),
            )
        )
    style(fig, title, 340, hovermode="closest", lang=lang)
    fig.update_xaxes(title_text=i18n.tr("chart.wlan.channel", lang), type="category")
    fig.update_yaxes(title_text=i18n.tr("chart.wlan.num_networks", lang))
    return fig
