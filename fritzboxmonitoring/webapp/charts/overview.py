"""Small charts for the overview and data quality pages."""

import pandas as pd
import plotly.graph_objects as go

from fritzboxmonitoring.webapp import i18n
from fritzboxmonitoring.webapp.charts import theme
from fritzboxmonitoring.webapp.charts.theme import COLORS, empty_figure, is_empty, style


def sparkline(series: pd.Series, color: str, height: int = 90, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Minimal line chart without axes.

    :param series: Time-indexed values.
    :param color: Line color.
    :param height: Figure height in px.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    if is_empty(series):
        return empty_figure(height=height, lang=lang)
    s = theme.resample_for_plot(series.dropna().to_frame("v"), 400)["v"]
    fig = go.Figure(
        go.Scatter(
            x=s.index,
            y=s,
            mode="lines",
            line={"color": color, "width": 1.5},
            fill="tozeroy",
            fillcolor=theme.hex_to_rgba(color, 0.12),
            hovertemplate=f"%{{x|{i18n.hover_time(lang)}}}<br>%{{y:.1f}}<extra></extra>",
            showlegend=False,
        )
    )
    style(fig, None, height, hovermode=None, lang=lang)
    fig.update_layout(margin={"l": 0, "r": 0, "t": 5, "b": 0})
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return fig


def snapshots_per_day(metadata: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Plot the number of snapshots per day.

    :param metadata: ``Dataset.metadata``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.overview.snapshots_title", lang)
    if is_empty(metadata):
        return empty_figure(title=title, lang=lang)
    per_day = metadata["epoch"].resample("1D").count()
    fig = go.Figure(go.Bar(x=per_day.index, y=per_day.to_numpy(), marker_color=theme.PALETTE[0], name="Snapshots"))
    return theme.finish_time_bars(fig, title, 320, i18n.tr("chart.overview.snapshots_y", lang), daily=True, lang=lang)


def failed_endpoints(metadata: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Failed endpoint requests per snapshot.

    :param metadata: ``Dataset.metadata``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.overview.failed_title", lang)
    if is_empty(metadata) or "failed_endpoints" not in metadata:
        return empty_figure(title=title, lang=lang)
    s = metadata["failed_endpoints"].resample("1D").max()
    fig = go.Figure(
        go.Bar(
            x=s.index,
            y=s.to_numpy(),
            marker_color=COLORS["error"],
            name=i18n.tr("chart.overview.failed_legend", lang),
        )
    )
    return theme.finish_time_bars(fig, title, 320, i18n.tr("chart.overview.failed_y", lang), daily=True, lang=lang)
