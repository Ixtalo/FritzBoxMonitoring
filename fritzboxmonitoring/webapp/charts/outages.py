"""Outage charts: calendar, weekday/hour pattern, durations, availability, resync rates, causes."""

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from fritzboxmonitoring.webapp import i18n
from fritzboxmonitoring.webapp.charts import theme
from fritzboxmonitoring.webapp.charts.theme import COLORS, empty_figure, is_empty, new_figure, style


CAUSE_CATEGORIES = [
    "Zwangstrennung",
    "DSL-Sync verloren",
    "DSL-Training",
    "PPP-Timeout/PPPoE-Fehler",
    "Internet getrennt",
]


def calendar_heatmap(outages: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Calendar heatmap (weekday x calendar week, one row per year) of the daily outage count.

    :param outages: ``Dataset.outages`` (index = begin).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.outages.cal_title", lang)
    if is_empty(outages):
        return empty_figure(title=title, lang=lang)
    counts = pd.Series(1, index=outages.index.normalize()).groupby(level=0).sum()
    years = list(range(counts.index.min().year, counts.index.max().year + 1))
    fig = new_figure(len(years), 1, title, height=40 + 170 * len(years), shared_x=False, hovermode="closest", lang=lang)
    zmax = max(int(counts.max()), 1)
    date_fmt = i18n.DATE_FMT[lang]
    outages_label = i18n.tr("chart.outages.outages", lang)
    weekdays_list = i18n.weekdays(lang)
    for row, year in enumerate(years, start=1):
        days = pd.date_range(f"{year}-01-01", f"{year}-12-31")
        offset = days[0].dayofweek
        week = (days.dayofyear - 1 + offset) // 7
        z = np.full((7, int(week.max()) + 1), np.nan)
        text = np.full(z.shape, "", dtype=object)
        z[days.dayofweek, week] = counts.reindex(days).fillna(0).to_numpy()
        for d, w in zip(days, week, strict=True):
            text[d.dayofweek, w] = d.strftime(date_fmt)
        fig.add_trace(
            go.Heatmap(
                z=z,
                y=weekdays_list,
                x=list(range(1, z.shape[1] + 1)),
                text=text,
                hovertemplate=f"%{{text}}<br>%{{z}} {outages_label}<extra></extra>",
                coloraxis="coloraxis",
                xgap=2,
                ygap=2,
                name=str(year),
            ),
            row=row,
            col=1,
        )
        fig.update_yaxes(autorange="reversed", title_text=str(year), row=row, col=1)
    fig.update_xaxes(title_text=i18n.tr("chart.outages.cal_week", lang), row=len(years), col=1)
    fig.update_layout(
        coloraxis={
            "colorscale": [[0, "#EEEEEE"], [1 / zmax, "#F7C1B8"], [1, COLORS["error"]]] if zmax > 1 else "Reds",
            "cmin": 0,
            "cmax": zmax,
            "colorbar": {"title": outages_label},
        }
    )
    return fig


def weekday_hour(outages: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Outage start by weekday and hour.

    :param outages: ``Dataset.outages``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    s = pd.Series(1, index=pd.DatetimeIndex(outages.index))
    return theme.weekday_hour_heatmap(
        s,
        "count",
        i18n.tr("chart.outages.weekday_title", lang),
        i18n.tr("chart.outages.outages", lang),
        colorscale="Reds",
        lang=lang,
    )


def duration_histogram(outages: pd.DataFrame, bins: int = 20, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Histogram of the outage durations on a logarithmic duration axis.

    :param outages: ``Dataset.outages``.
    :param bins: Number of logarithmic bins.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.outages.duration_title", lang)
    if is_empty(outages):
        return empty_figure(title=title, lang=lang)
    minutes = outages["duration"].dt.total_seconds().to_numpy() / 60
    minutes = minutes[minutes > 0]
    if minutes.size == 0:
        return empty_figure(title=title, lang=lang)
    lo, hi = minutes.min() * 0.9, minutes.max() * 1.1
    edges = np.logspace(np.log10(lo), np.log10(hi), bins + 1)
    counts, _ = np.histogram(minutes, bins=edges)
    centers = np.sqrt(edges[:-1] * edges[1:])
    outages_label = i18n.tr("chart.outages.outages", lang)
    fig = go.Figure(
        go.Bar(
            x=centers,
            y=counts,
            width=np.diff(edges),
            marker_color=COLORS["error"],
            name=outages_label,
            hovertemplate=f"%{{x:.1f}} min<br>%{{y}} {outages_label}<extra></extra>",
        )
    )
    style(fig, title, 340, hovermode="closest", lang=lang)
    fig.update_xaxes(type="log", title_text=i18n.tr("common.duration_min", lang))
    fig.update_yaxes(title_text=i18n.tr("chart.outages.count_y", lang))
    return fig


def outage_minutes(outages: pd.DataFrame, freq: str = "W", lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Total outage minutes per week or month.

    :param outages: ``Dataset.outages``.
    :param freq: ``W`` (week) or ``ME`` (month).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.outages.minutes_week" if freq.startswith("W") else "chart.outages.minutes_month", lang)
    if is_empty(outages):
        return empty_figure(title=title, lang=lang)
    minutes = outages["duration"].dt.total_seconds() / 60
    minutes.index = pd.DatetimeIndex(outages.index)
    per = minutes.resample(freq).sum()
    fig = go.Figure(
        go.Bar(
            x=per.index, y=per.to_numpy(), marker_color=COLORS["error"], name=i18n.tr("chart.outages.outage_time", lang)
        )
    )
    return theme.finish_time_bars(fig, title, 340, i18n.tr("chart.outages.outage_time_min", lang), lang=lang)


def availability_bars(
    avail: pd.DataFrame,
    sla: float = 97.0,
    title: str | None = None,
    tickformat: str | None = None,
    lang: str = i18n.DEFAULT_LANG,
) -> go.Figure:
    """Availability per period with the SLA threshold.

    :param avail: Output of ``Dataset.availability(rule)``.
    :param sla: SLA threshold in percent.
    :param title: Figure title (defaults to localized "Availability").
    :param tickformat: Date format of the x axis ticks (e.g. ``%Y``).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    fig_title = title if title is not None else i18n.tr("chart.outages.availability", lang)
    if is_empty(avail):
        return empty_figure(title=fig_title, lang=lang)
    pct = avail["availability_pct"]
    colors = [COLORS["ok"] if v >= sla else COLORS["error"] for v in pct]
    fig = go.Figure(
        go.Bar(
            x=avail.index,
            y=pct,
            marker_color=colors,
            name=i18n.tr("chart.outages.availability", lang),
            customdata=np.column_stack([avail["outage_hours"], avail["outages"]]),
            hovertemplate=i18n.tr("chart.outages.avail_hover", lang),
        )
    )
    style(fig, fig_title, 340, hovermode="closest", lang=lang)
    fig.add_hline(
        y=sla,
        line_dash="dash",
        line_color=COLORS["neutral"],
        annotation_text=i18n.tr("chart.outages.threshold_line", lang, sla=f"{sla:g}"),
    )
    fig.update_yaxes(
        title_text=i18n.tr("chart.outages.availability_pct", lang), range=[max(min(sla, pct.min()) - 0.5, 0), 100.2]
    )
    fig.update_xaxes(tickformat=tickformat, hoverformat=i18n.hover_date(lang))
    return fig


def resync_rates(resync: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Negotiated sync rates after each resync event.

    :param resync: ``Dataset.resync_rates()`` (ds_kbit, us_kbit).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.outages.resync_title", lang)
    if is_empty(resync):
        return empty_figure(title=title, lang=lang)
    fig = new_figure(2, 1, title, height=440, subplot_titles=["Downstream", "Upstream"], hovermode="x", lang=lang)
    for row, (d, name, color) in enumerate(theme.DIRECTIONS, start=1):
        fig.add_trace(
            go.Scatter(
                x=resync.index,
                y=resync[f"{d}_kbit"] / 1000,
                mode="markers",
                name=name,
                marker={"color": color, "size": 6},
            ),
            row=row,
            col=1,
        )
    fig.update_yaxes(title_text="Mbit/s")
    theme.time_axes(fig, lang=lang)
    return fig


def cause_breakdown(events: pd.DataFrame, freq: str = "ME", lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Connection-related events per month by category (stacked bars).

    :param events: ``Dataset.events`` (category column).
    :param freq: Resample rule.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.outages.causes_title", lang)
    if is_empty(events):
        return empty_figure(title=title, lang=lang)
    ev = events[events["category"].isin(CAUSE_CATEGORIES)]
    if ev.empty:
        return empty_figure(title=title, lang=lang)
    table = ev.groupby([pd.Grouper(freq=freq), "category"]).size().unstack(fill_value=0)
    present = [c for c in CAUSE_CATEGORIES if c in table]
    names = {c: i18n.translate_event_category(c, lang) for c in present}
    fig = go.Figure(theme.stacked_bars(table[present], theme.PALETTE, names))
    return theme.finish_time_bars(fig, title, 380, i18n.tr("chart.outages.num_events", lang), lang=lang)
