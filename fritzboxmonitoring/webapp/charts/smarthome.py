"""Smart-home charts: temperatures and battery levels."""

import pandas as pd
import plotly.graph_objects as go

from fritzboxmonitoring.webapp import i18n
from fritzboxmonitoring.webapp.charts import theme
from fritzboxmonitoring.webapp.charts.theme import COLORS, add_line, empty_figure, is_empty, new_figure


def temperatures(sh: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Actual versus target temperature per device (small multiples).

    :param sh: ``Dataset.smarthome`` (name, temperature, target_temperature).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.sh.temp_title", lang)
    if is_empty(sh) or "temperature" not in sh:
        return empty_figure(title=title, lang=lang)
    with_temp = sh[sh["temperature"].notna()]
    names = sorted(with_temp["name"].unique())
    if not names:
        return empty_figure(title=title, lang=lang)
    fig = new_figure(len(names), 1, title, height=220 * len(names) + 100, subplot_titles=names, lang=lang)
    for row, name in enumerate(names, start=1):
        sub = with_temp[with_temp["name"] == name]
        add_line(
            fig,
            sub.index,
            sub["temperature"],
            i18n.tr("chart.sh.actual", lang),
            theme.PALETTE[0],
            row=row,
            showlegend=row == 1,
        )
        if sub["target_temperature"].notna().any():
            add_line(
                fig,
                sub.index,
                sub["target_temperature"],
                i18n.tr("chart.sh.target", lang),
                COLORS["neutral"],
                row=row,
                dash="dash",
                shape="hv",
                showlegend=row == 1,
            )
    fig.update_yaxes(title_text="°C")
    theme.time_axes(fig, lang=lang)
    return fig


def battery(sh: pd.DataFrame, threshold: float = 20.0, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Battery level per device with a warning threshold.

    :param sh: ``Dataset.smarthome`` (name, battery_pct).
    :param threshold: Threshold in percent.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.sh.battery_title", lang)
    if is_empty(sh) or "battery_pct" not in sh or sh["battery_pct"].isna().all():
        return empty_figure(title=title, lang=lang)
    fig = new_figure(1, 1, title, height=360, lang=lang)
    for i, (name, sub) in enumerate(sh[sh["battery_pct"].notna()].groupby("name")):
        add_line(fig, sub.index, sub["battery_pct"], str(name), theme.PALETTE[i % 8], shape="hv")
    fig.add_hline(
        y=threshold,
        line_dash="dash",
        line_color=COLORS["error"],
        annotation_text=f"{i18n.tr('common.threshold', lang)} {threshold:g} %",
    )
    fig.update_yaxes(title_text=i18n.tr("chart.sh.battery_y", lang), range=[0, 105])
    theme.time_axes(fig, lang=lang)
    return fig
