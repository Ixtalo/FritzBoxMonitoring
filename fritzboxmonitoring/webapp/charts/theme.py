"""Shared look and helpers of all charts: colors, layout, empty figures, resampling, heatmaps."""

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from fritzboxmonitoring.webapp import i18n


#: Semantic colors, identical on every chart (Downstream = blue, Upstream = orange).
COLORS: dict[str, str] = {
    "downstream": "#0072B2",
    "upstream": "#E69F00",
    "error": "#C0392B",
    "ok": "#2E8B57",
    "warning": "#F2B705",
    "neutral": "#7F7F7F",
}

#: Colorblind-safe categorical palette (Okabe-Ito).
PALETTE: list[str] = [
    "#0072B2",
    "#E69F00",
    "#009E73",
    "#CC79A7",
    "#56B4E9",
    "#D55E00",
    "#F0E442",
    "#999999",
]

#: Direction key (column infix), label and color of downstream/upstream series.
DIRECTIONS: tuple[tuple[str, str, str], ...] = (
    ("ds", "Downstream", COLORS["downstream"]),
    ("us", "Upstream", COLORS["upstream"]),
)

BAND_COLORS = {"2.4 GHz": "#D55E00", "5 GHz": "#009E73"}
WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
HOVER_TIME = "%d.%m.%Y %H:%M"
HOVER_DATE = "%d.%m.%Y"
NO_DATA = "Keine Daten"

_RULES = ["1min", "5min", "15min", "30min", "1h", "3h", "6h", "12h", "1D", "7D"]
_GL_THRESHOLD = 10_000


def hex_to_rgba(color: str, alpha: float) -> str:
    """Convert ``#rrggbb`` to an ``rgba(...)`` string.

    :param color: Hex color.
    :param alpha: Opacity 0..1.
    :return: CSS rgba string.
    """
    c = color.lstrip("#")
    r, g, b = (int(c[i : i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha})"


def is_empty(df: pd.DataFrame | pd.Series | None) -> bool:
    """Tell whether a frame is missing, has no rows or only NaN values.

    :param df: Frame, series or None.
    :return: True if there is nothing to plot.
    """
    return (
        df is None or len(df) == 0 or bool(df.isna().all().all() if isinstance(df, pd.DataFrame) else df.isna().all())
    )


def style(
    fig: go.Figure,
    title: str | None = None,
    height: int = 420,
    hovermode: str | None = "x unified",
    lang: str = i18n.DEFAULT_LANG,
) -> go.Figure:
    """Apply the common layout (template, locale separators, legend on top).

    :param fig: Figure to style (modified in place).
    :param title: Optional title.
    :param height: Figure height in px.
    :param hovermode: Plotly hover mode (None to keep the default).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: The same figure.
    """
    fig.update_layout(
        template="plotly_white",
        separators=i18n.separators(lang),
        height=height,
        title={"text": title, "x": 0, "xanchor": "left"} if title else None,
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "left", "x": 0},
        margin={"l": 60, "r": 20, "t": 80 if title else 50, "b": 40},
        colorway=PALETTE,
    )
    if hovermode:
        fig.update_layout(hovermode=hovermode)
    return fig


def new_figure(
    rows: int = 1,
    cols: int = 1,
    title: str | None = None,
    height: int = 420,
    shared_x: bool = True,
    subplot_titles: list[str] | None = None,
    hovermode: str | None = "x unified",
    lang: str = i18n.DEFAULT_LANG,
    **kwargs,
) -> go.Figure:
    """Create a styled (sub)plot figure.

    :param rows: Number of subplot rows.
    :param cols: Number of subplot columns.
    :param title: Figure title.
    :param height: Height in px.
    :param shared_x: Share the x axis between rows.
    :param subplot_titles: Titles of the subplots.
    :param hovermode: Plotly hover mode.
    :param lang: UI language (``'de'`` or ``'en'``).
    :param kwargs: Further arguments of ``make_subplots``.
    :return: Styled figure.
    """
    fig = make_subplots(
        rows=rows,
        cols=cols,
        shared_xaxes=shared_x,
        subplot_titles=subplot_titles,
        vertical_spacing=kwargs.pop("vertical_spacing", 0.08 if rows > 1 else 0.3),
        **kwargs,
    )
    return style(fig, title, height, hovermode, lang=lang)


def empty_figure(
    message: str | None = None,
    title: str | None = None,
    height: int = 300,
    lang: str = i18n.DEFAULT_LANG,
) -> go.Figure:
    """Create a figure that only shows a message.

    :param message: Text to display (defaults to localized "No data").
    :param title: Optional title.
    :param height: Height in px.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure without traces.
    """
    text = message if message is not None else i18n.tr("common.no_data", lang)
    fig = go.Figure()
    style(fig, title, height, hovermode=None, lang=lang)
    fig.add_annotation(text=text, x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False, font={"size": 16})
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return fig


def pick_rule(index: pd.DatetimeIndex, max_points: int = 5000) -> str | None:
    """Choose the finest resample rule that yields at most ``max_points`` points.

    :param index: Time index of the data.
    :param max_points: Point budget.
    :return: Pandas rule, or None if no resampling is necessary.
    """
    if len(index) <= max_points:
        return None
    span = index.max() - index.min()
    for rule in _RULES:
        if span / pd.Timedelta(rule) <= max_points:
            return rule
    return _RULES[-1]


def resample_for_plot(df: pd.DataFrame, max_points: int = 5000, how: str = "mean") -> pd.DataFrame:
    """Aggregate a large time series before plotting.

    :param df: Frame with a DatetimeIndex (non-numeric columns are dropped when resampling).
    :param max_points: Point budget per series.
    :param how: Aggregation (``mean``, ``max``, ``min``, ``sum``).
    :return: The input if small enough, else the resampled numeric frame.
    """
    if df is None or df.empty:
        return df
    rule = pick_rule(df.index, max_points)
    if rule is None:
        return df
    return getattr(df.select_dtypes("number").resample(rule), how)()


def scatter_cls(n_points: int):
    """Return ``Scattergl`` for large series and ``Scatter`` otherwise.

    :param n_points: Number of points of the series.
    :return: Plotly trace class.
    """
    return go.Scattergl if n_points > _GL_THRESHOLD else go.Scatter


def add_range_selector(fig: go.Figure, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Add 7d / 30d / 6m / 1y / All buttons on top and a range slider at the bottom.

    :param fig: Time series figure (modified in place).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: The same figure.
    """
    buttons = [
        {"count": 7, "label": i18n.tr("range.7d", lang), "step": "day", "stepmode": "backward"},
        {"count": 30, "label": i18n.tr("range.30d", lang), "step": "day", "stepmode": "backward"},
        {"count": 6, "label": i18n.tr("range.6m", lang), "step": "month", "stepmode": "backward"},
        {"count": 1, "label": i18n.tr("range.1y", lang), "step": "year", "stepmode": "backward"},
        {"step": "all", "label": i18n.tr("range.all", lang)},
    ]
    axes = list(fig.select_xaxes())
    axes[0].update(rangeselector={"buttons": buttons})
    axes[-1].update(rangeslider={"visible": True, "thickness": 0.05})
    return fig


def time_axes(fig: go.Figure, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Format all x axes as dates with localized hover text.

    :param fig: Figure (modified in place).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: The same figure.
    """
    fig.update_xaxes(hoverformat=i18n.hover_time(lang), title_text=None)
    return fig


def stacked_bars(
    table: pd.DataFrame, colors: dict[str, str] | list[str], names: dict[str, str] | None = None
) -> list[go.Bar]:
    """Create one bar trace per table column (x = index).

    :param table: Frame (e.g. from ``groupby(...).unstack``); columns missing from ``colors`` are skipped.
    :param colors: Mapping column -> color, or a list of colors used in column order (cycled).
    :param names: Optional mapping column -> legend name (default: ``str(column)``).
    :return: Bar traces in the order of ``colors`` (mapping) or of the columns (list).
    """
    names = names or {}
    if isinstance(colors, dict):
        pairs = [(c, color) for c, color in colors.items() if c in table]
    else:
        pairs = [(c, colors[i % len(colors)]) for i, c in enumerate(table.columns)]
    return [go.Bar(x=table.index, y=table[c], name=names.get(c, str(c)), marker_color=color) for c, color in pairs]


def finish_time_bars(
    fig: go.Figure,
    title: str,
    height: int,
    ytitle: str,
    barmode: str = "stack",
    daily: bool = False,
    lang: str = i18n.DEFAULT_LANG,
) -> go.Figure:
    """Apply the common tail of time-based bar charts (style, bar mode, y title, date axes).

    :param fig: Figure with bar traces (modified in place).
    :param title: Figure title.
    :param height: Height in px.
    :param ytitle: Y axis title.
    :param barmode: Plotly bar mode.
    :param daily: Use the date-only hover format (daily resolution).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: The same figure.
    """
    style(fig, title, height, lang=lang)
    fig.update_layout(barmode=barmode)
    fig.update_yaxes(title_text=ytitle)
    time_axes(fig, lang=lang)
    if daily:
        fig.update_xaxes(hoverformat=i18n.hover_date(lang))
    return fig


def weekday_hour_heatmap(
    series: pd.Series,
    agg: str = "mean",
    title: str | None = None,
    colorbar_title: str = "",
    colorscale: str = "Blues",
    lang: str = i18n.DEFAULT_LANG,
) -> go.Figure:
    """Heatmap weekday (Mon..Sun) x hour of day.

    :param series: Values indexed by time (for ``agg="count"`` only the index matters).
    :param agg: ``mean`` or ``count``.
    :param title: Figure title.
    :param colorbar_title: Title of the color bar.
    :param colorscale: Plotly colorscale.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Heatmap figure, or the empty figure.
    """
    if series is None or len(series) == 0:
        return empty_figure(title=title, lang=lang)
    s = series.dropna() if agg != "count" else series
    if s.empty:
        return empty_figure(title=title, lang=lang)
    grouped = s.groupby([s.index.dayofweek, s.index.hour])
    agg_s = grouped.size() if agg == "count" else grouped.mean()
    matrix = agg_s.unstack().reindex(index=range(7), columns=range(24))
    if agg == "count":
        matrix = matrix.fillna(0)
    oclock = i18n.tr("common.oclock", lang)
    time_suffix = f" {oclock}" if oclock else ""
    fig = go.Figure(
        go.Heatmap(
            z=matrix.to_numpy(),
            x=list(range(24)),
            y=i18n.weekdays(lang),
            colorscale=colorscale,
            colorbar={"title": colorbar_title},
            hovertemplate=f"%{{y}}, %{{x}}:00{time_suffix}<br>%{{z:.1f}}<extra></extra>",
            xgap=1,
            ygap=1,
        )
    )
    style(fig, title, 340, hovermode="closest", lang=lang)
    fig.update_xaxes(title_text=i18n.tr("common.time_of_day", lang), dtick=2)
    fig.update_yaxes(autorange="reversed")
    return fig


def add_line(
    fig: go.Figure,
    x,
    y,
    name: str,
    color: str,
    row: int = 1,
    col: int = 1,
    dash: str | None = None,
    width: float = 1.6,
    showlegend: bool = True,
    legendgroup: str | None = None,
    opacity: float = 1.0,
    shape: str | None = None,
    fill: str | None = None,
    fillcolor: str | None = None,
    hovertemplate: str | None = None,
    **kwargs,
) -> None:
    """Add a line trace (``Scattergl`` for large series) to a (sub)plot.

    :param fig: Target figure.
    :param x: X values.
    :param y: Y values.
    :param name: Legend name.
    :param color: Line color.
    :param row: Subplot row.
    :param col: Subplot column.
    :param dash: Plotly dash style.
    :param width: Line width.
    :param showlegend: Show in legend.
    :param legendgroup: Legend group (toggle together).
    :param opacity: Trace opacity.
    :param shape: Line shape (e.g. ``hv`` for steps).
    :param fill: Plotly fill mode.
    :param fillcolor: Fill color.
    :param hovertemplate: Hover template.
    :param kwargs: Further trace arguments.
    """
    cls = scatter_cls(len(x))
    line = {"color": color, "width": width, "dash": dash}
    if shape and cls is go.Scatter:
        line["shape"] = shape
    fig.add_trace(
        cls(
            x=x,
            y=y,
            name=name,
            mode="lines",
            line=line,
            showlegend=showlegend,
            legendgroup=legendgroup or name,
            opacity=opacity,
            fill=fill,
            fillcolor=fillcolor,
            hovertemplate=hovertemplate,
            **kwargs,
        ),
        row=row,
        col=col,
    )
