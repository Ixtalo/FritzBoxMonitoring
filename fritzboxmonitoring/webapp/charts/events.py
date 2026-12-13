"""Device log event charts."""

import pandas as pd
import plotly.graph_objects as go

from fritzboxmonitoring.webapp import i18n
from fritzboxmonitoring.webapp.charts import theme
from fritzboxmonitoring.webapp.charts.theme import COLORS, empty_figure, is_empty


SEVERITIES = {
    "error": ("Fehler", COLORS["error"]),
    "warning": ("Warnung", COLORS["warning"]),
    "info": ("Info", COLORS["neutral"]),
}


def category_per_week(events: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Event count per category and week (stacked bars).

    :param events: ``Dataset.events``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.events.cat_week_title", lang)
    if is_empty(events):
        return empty_figure(title=title, lang=lang)
    table = events.groupby([pd.Grouper(freq="W"), "category"]).size().unstack(fill_value=0)
    names = {c: i18n.translate_event_category(str(c), lang) for c in table.columns}
    fig = go.Figure(theme.stacked_bars(table, theme.PALETTE, names))
    return theme.finish_time_bars(fig, title, 400, i18n.tr("chart.outages.num_events", lang), lang=lang)


def severity_over_time(events: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Event count per severity over time (stacked bars).

    :param events: ``Dataset.events``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.events.sev_time_title", lang)
    if is_empty(events):
        return empty_figure(title=title, lang=lang)
    table = events.groupby([pd.Grouper(freq="W"), "severity"]).size().unstack(fill_value=0)
    fig = go.Figure(
        theme.stacked_bars(
            table,
            {k: color for k, (_, color) in SEVERITIES.items()},
            {k: i18n.translate_severity(k, lang) for k in SEVERITIES},
        )
    )
    return theme.finish_time_bars(fig, title, 340, i18n.tr("chart.outages.num_events", lang), lang=lang)
