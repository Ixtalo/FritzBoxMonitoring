"""DSL charts: sync rates, signal quality, error increments, 7-day detail, spectrum."""

import pandas as pd
import plotly.graph_objects as go

from fritzboxmonitoring.analysis.domains.dsl import error_deltas
from fritzboxmonitoring.webapp import i18n
from fritzboxmonitoring.webapp.charts import theme
from fritzboxmonitoring.webapp.charts.theme import (
    COLORS,
    add_line,
    empty_figure,
    is_empty,
    new_figure,
    resample_for_plot,
    time_axes,
)


def sync_rates(connection: pd.DataFrame, negotiated: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Sync rate over time (down/up in two stacked subplots) with capacity and DSLAM maximum.

    :param connection: ``Dataset.dsl_connection`` (ds_mbit, us_mbit).
    :param negotiated: ``Dataset.dsl_negotiated`` (capacity_*/dslam_max_* in kbit/s).
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.dsl.sync_title", lang)
    if is_empty(connection):
        return empty_figure(title=title, lang=lang)
    cols = ["ds_mbit", "us_mbit"]
    conn = resample_for_plot(connection[cols])
    neg = pd.DataFrame() if is_empty(negotiated) else negotiated
    fig = new_figure(2, 1, title, height=520, subplot_titles=["Downstream", "Upstream"], lang=lang)
    ref_specs = (
        ("capacity", i18n.tr("chart.dsl.capacity", lang), "dot"),
        ("dslam_max", i18n.tr("chart.dsl.dslam_max", lang), "dash"),
    )
    for row, (d, label, color) in enumerate(theme.DIRECTIONS, start=1):
        add_line(fig, conn.index, conn[f"{d}_mbit"], label, color, row=row, legendgroup=label)
        for base, name, dash in ref_specs:
            col = f"{base}_{d}_kbit"
            if col in neg and neg[col].notna().any():
                ref = resample_for_plot(neg[[col]])[col] / 1000
                add_line(
                    fig,
                    ref.index,
                    ref,
                    name,
                    theme.hex_to_rgba(color, 0.7),
                    row=row,
                    dash=dash,
                    width=1.2,
                    showlegend=row == 1,
                    legendgroup=name,
                )
    fig.update_yaxes(title_text="Mbit/s")
    time_axes(fig, lang=lang)
    theme.add_range_selector(fig, lang=lang)
    return fig


def snr_attenuation(negotiated: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Signal-to-noise margin and attenuation as small multiples (rows: metric, columns: direction).

    :param negotiated: ``Dataset.dsl_negotiated``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.dsl.snr_att_title", lang)
    metrics = [
        ("snr_margin", i18n.tr("chart.dsl.snr_margin", lang)),
        ("attenuation", i18n.tr("chart.dsl.attenuation", lang)),
    ]
    needed = [f"{m}_{d}_db" for m, _ in metrics for d in ("ds", "us")]
    if is_empty(negotiated) or not any(c in negotiated for c in needed):
        return empty_figure(title=title, lang=lang)
    neg = resample_for_plot(negotiated[[c for c in needed if c in negotiated]])
    fig = new_figure(
        2,
        2,
        title,
        height=520,
        subplot_titles=[f"{label} {dname}" for _, label in metrics for dname in ("Downstream", "Upstream")],
        lang=lang,
    )
    for row, (metric, _) in enumerate(metrics, start=1):
        for col, (d, label, color) in enumerate(theme.DIRECTIONS, start=1):
            name = f"{metric}_{d}_db"
            if name in neg:
                add_line(fig, neg.index, neg[name], label, color, row=row, col=col, showlegend=row == 1)
    fig.update_yaxes(title_text="dB")
    time_axes(fig, lang=lang)
    fig.update_layout(hovermode="x")
    return fig


def _bar_or_line(fig: go.Figure, x, y, name: str, color: str, row: int, col: int, showlegend: bool) -> None:
    if len(x) > 3000:
        add_line(fig, x, y, name, color, row=row, col=col, showlegend=showlegend, width=1)
    else:
        fig.add_trace(
            go.Bar(x=x, y=y, name=name, marker_color=color, showlegend=showlegend, legendgroup=name),
            row=row,
            col=col,
        )


def error_increments(
    errors: pd.DataFrame, freq: str = "1h", log_y: bool = False, lang: str = i18n.DEFAULT_LANG
) -> go.Figure:
    """Error increments per hour as small multiples (ES, SES, CRC, uncorrected DTU x down/up).

    :param errors: ``Dataset.dsl_errors``.
    :param freq: Resample rule.
    :param log_y: Logarithmic y axes.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.dsl.errors_title", lang)
    if is_empty(errors):
        return empty_figure(title=title, lang=lang)
    cum = error_deltas(errors, freq, [c for c in ("es_ds", "es_us", "ses_ds", "ses_us") if c in errors])
    rates_cols = [
        c for c in ("crc_15min_ds", "crc_15min_us", "dtu_uncorr_15min_ds", "dtu_uncorr_15min_us") if c in errors
    ]
    rates = errors[rates_cols].resample(freq).mean() if rates_cols else pd.DataFrame()
    data = pd.concat([cum, rates], axis=1, sort=True)
    rows = [
        ("es", i18n.tr("chart.dsl.es_hour", lang)),
        ("ses", i18n.tr("chart.dsl.ses_hour", lang)),
        ("crc_15min", i18n.tr("chart.dsl.crc_15m", lang)),
        ("dtu_uncorr_15min", i18n.tr("chart.dsl.dtu_15m", lang)),
    ]
    rows = [r for r in rows if any(f"{r[0]}_{d}" in data for d in ("ds", "us"))]
    if data.empty or not rows or data.isna().all().all():
        return empty_figure(title=title, lang=lang)
    fig = new_figure(
        len(rows),
        2,
        title,
        height=170 * len(rows) + 120,
        subplot_titles=[f"{label} - {dn}" for _, label in rows for dn in ("Downstream", "Upstream")],
        lang=lang,
    )
    for i, (prefix, _) in enumerate(rows, start=1):
        for j, (d, label, color) in enumerate(theme.DIRECTIONS, start=1):
            col = f"{prefix}_{d}"
            if col in data:
                _bar_or_line(fig, data.index, data[col], label, color, i, j, showlegend=i == 1)
    fig.update_yaxes(title_text=i18n.tr("common.count", lang), type="log" if log_y else "linear")
    time_axes(fig, lang=lang)
    fig.update_layout(hovermode="x")
    return fig


def graph_detail(graph: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Hourly 7-day detail of the newest snapshot (SNR, CRC, DTU, resyncs).

    :param graph: ``Dataset.dsl_graph``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.dsl.detail_title", lang)
    if is_empty(graph):
        return empty_figure(title=title, lang=lang)
    g = graph[graph.index >= graph.index.max() - pd.Timedelta(days=7)]
    fig = new_figure(
        3,
        1,
        title,
        height=620,
        subplot_titles=[
            i18n.tr("chart.dsl.snr", lang),
            i18n.tr("chart.dsl.crc_hour", lang),
            i18n.tr("chart.dsl.dtu_hour", lang),
        ],
        lang=lang,
    )
    for row, prefix in enumerate(("snr", "crc", "dtu"), start=1):
        for d, label, color in theme.DIRECTIONS:
            col = f"{prefix}_{d}"
            if col in g:
                add_line(
                    fig, g.index, g[col], label, color, row=row, showlegend=row == 1, shape="hv" if row > 1 else None
                )
    if "resync" in g and (g["resync"] > 0).any() and "snr_ds" in g:
        hits = g[g["resync"] > 0]
        fig.add_trace(
            go.Scatter(
                x=hits.index,
                y=[g["snr_ds"].min()] * len(hits),
                mode="markers",
                name=i18n.tr("chart.dsl.resync", lang),
                marker={"symbol": "x", "size": 10, "color": COLORS["error"]},
            ),
            row=1,
            col=1,
        )
    count_label = i18n.tr("common.count", lang)
    fig.update_yaxes(title_text="dB", row=1, col=1)
    fig.update_yaxes(title_text=count_label, row=2, col=1)
    fig.update_yaxes(title_text=count_label, row=3, col=1)
    time_axes(fig, lang=lang)
    return fig


def spectrum(spec: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Spectrum of the newest snapshot: SNR and bit loading per frequency.

    :param spec: ``Dataset.dsl_spectrum_latest()``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.dsl.spectrum_title", lang)
    if is_empty(spec):
        return empty_figure(title=title, lang=lang)
    mhz = spec["frequency_khz"] / 1000
    fig = new_figure(
        2,
        1,
        title,
        height=520,
        subplot_titles=[i18n.tr("chart.dsl.spectrum_snr", lang), i18n.tr("chart.dsl.spectrum_bits", lang)],
        lang=lang,
    )
    add_line(fig, mhz, spec["snr_db"], "SNR", theme.PALETTE[0], row=1, hovertemplate="%{y:.1f} dB")
    fig.add_trace(go.Bar(x=mhz, y=spec["bits"], name="Bits", marker_color=theme.PALETTE[2]), row=2, col=1)
    add_line(
        fig,
        mhz,
        spec["max_bits"],
        i18n.tr("chart.dsl.max_bits", lang),
        COLORS["neutral"],
        row=2,
        dash="dash",
        width=1.2,
    )
    fig.update_yaxes(title_text="dB", row=1, col=1)
    fig.update_yaxes(title_text="Bits", row=2, col=1)
    fig.update_xaxes(title_text=i18n.tr("chart.dsl.freq_mhz", lang), row=2, col=1)
    return fig


def sync_histogram(connection: pd.DataFrame, lang: str = i18n.DEFAULT_LANG) -> go.Figure:
    """Histogram of the sync rates (down and up side by side).

    :param connection: ``Dataset.dsl_connection``.
    :param lang: UI language (``'de'`` or ``'en'``).
    :return: Figure.
    """
    title = i18n.tr("chart.dsl.sync_hist_title", lang)
    if is_empty(connection):
        return empty_figure(title=title, lang=lang)
    fig = new_figure(
        1,
        2,
        title,
        height=340,
        shared_x=False,
        subplot_titles=["Downstream", "Upstream"],
        hovermode="closest",
        lang=lang,
    )
    for col, (c, name, color) in enumerate(
        [("ds_mbit", "Downstream", COLORS["downstream"]), ("us_mbit", "Upstream", COLORS["upstream"])], start=1
    ):
        fig.add_trace(go.Histogram(x=connection[c].dropna(), name=name, marker_color=color, nbinsx=40), row=1, col=col)
    fig.update_xaxes(title_text="Mbit/s")
    fig.update_yaxes(title_text=i18n.tr("chart.dsl.num_measurements", lang))
    return fig
