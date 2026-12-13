"""System charts: CPU, temperature, RAM and energy consumption."""

import pandas as pd
import plotly.graph_objects as go

from fritzboxmonitoring.webapp import i18n
from fritzboxmonitoring.webapp.charts import theme
from fritzboxmonitoring.webapp.charts.theme import add_line, empty_figure, is_empty, new_figure, style


LABELS = {
    "cpu_usage": ("CPU-Auslastung", "%"),
    "cpu_temperature": ("CPU-Temperatur", "°C"),
    "ram_usage": ("RAM-Auslastung", "%"),
}
ENERGY_COMPONENTS = ["Hauptprozessor", "WLAN", "DSL", "USB", "FON"]


def _col_label(column: str, lang: str) -> tuple[str, str]:
    _, unit = LABELS[column]
    return i18n.tr(f"chart.system.{column}", lang), unit


def daily_band(system: pd.DataFrame, column: str, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Daily min-max band (filled) with the daily mean line.

    :param system: ``Dataset.system``.
    :param column: ``cpu_usage``, ``cpu_temperature`` or ``ram_usage``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    label, unit = _col_label(column, lang)
    title = i18n.tr("chart.system.daily_suffix", lang, label=label)
    if is_empty(system) or column not in system or system[column].isna().all():
        return empty_figure(title=title, lang=lang)
    daily = system[column].resample("1D").agg(["min", "max", "mean"])
    color = theme.PALETTE[0]
    fig = new_figure(1, 1, title, height=380, lang=lang)
    add_line(
        fig,
        daily.index,
        daily["min"],
        i18n.tr("common.minimum", lang),
        theme.hex_to_rgba(color, 0.3),
        width=0.5,
        hovertemplate="%{y:.1f}",
    )
    add_line(
        fig,
        daily.index,
        daily["max"],
        i18n.tr("common.maximum", lang),
        theme.hex_to_rgba(color, 0.3),
        width=0.5,
        fill="tonexty",
        fillcolor=theme.hex_to_rgba(color, 0.2),
        hovertemplate="%{y:.1f}",
    )
    add_line(fig, daily.index, daily["mean"], i18n.tr("common.mean", lang), color, width=2, hovertemplate="%{y:.1f}")
    fig.update_yaxes(title_text=f"{label} [{unit}]")
    theme.time_axes(fig, lang=lang)
    theme.add_range_selector(fig, lang=lang)
    return fig


def temperature_heatmap(system: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """CPU temperature as heatmap date x hour of day.

    :param system: ``Dataset.system``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.system.temp_heatmap_title", lang)
    if is_empty(system) or "cpu_temperature" not in system:
        return empty_figure(title=title, lang=lang)
    s = system["cpu_temperature"].dropna()
    if s.empty:
        return empty_figure(title=title, lang=lang)
    hourly = s.resample("1h").mean()
    table = hourly.groupby([hourly.index.normalize(), hourly.index.hour]).mean().unstack().reindex(columns=range(24))
    oclock = i18n.tr("common.oclock", lang)
    time_suffix = f" {oclock}" if oclock else ""
    date_fmt = i18n.DATE_FMT[lang]
    fig = go.Figure(
        go.Heatmap(
            z=table.to_numpy().T,
            x=table.index,
            y=list(range(24)),
            colorscale="Turbo",
            colorbar={"title": "°C"},
            hovertemplate=f"%{{x|{date_fmt}}} %{{y}}:00{time_suffix}<br>%{{z:.1f}} °C<extra></extra>",
        )
    )
    style(fig, title, 380, hovermode="closest", lang=lang)
    fig.update_yaxes(title_text=i18n.tr("common.time_of_day", lang), dtick=3)
    return fig


def histogram(system: pd.DataFrame, column: str, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Histogram of one system metric.

    :param system: ``Dataset.system``.
    :param column: Column name.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    label, unit = _col_label(column, lang)
    title = i18n.tr("chart.system.dist_prefix", lang, label=label)
    if is_empty(system) or column not in system or system[column].isna().all():
        return empty_figure(title=title, lang=lang)
    fig = go.Figure(go.Histogram(x=system[column].dropna(), nbinsx=50, marker_color=theme.PALETTE[0], name=label))
    style(fig, title, 320, hovermode="closest", lang=lang)
    fig.update_xaxes(title_text=f"{label} [{unit}]")
    fig.update_yaxes(title_text=i18n.tr("chart.dsl.num_measurements", lang))
    return fig


def energy_area(energy: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Energy consumption per component (stacked area, daily mean).

    :param energy: ``Dataset.energy`` (percent per component).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.system.energy_title", lang)
    comps = [c for c in ENERGY_COMPONENTS if not is_empty(energy) and c in energy]
    if is_empty(energy) or not comps:
        return empty_figure(title=title, lang=lang)
    daily = energy[comps].resample("1D").mean().dropna(how="all")
    fig = new_figure(1, 1, title, height=380, lang=lang)
    for i, c in enumerate(comps):
        fig.add_trace(
            go.Scatter(
                x=daily.index,
                y=daily[c],
                name=i18n.translate_energy_component(c, lang),
                stackgroup="one",
                mode="lines",
                line={"width": 0.5, "color": theme.PALETTE[i]},
                hovertemplate="%{y:.1f} %",
            )
        )
    fig.update_yaxes(title_text=i18n.tr("chart.system.energy_share", lang))
    theme.time_axes(fig, lang=lang)
    return fig
