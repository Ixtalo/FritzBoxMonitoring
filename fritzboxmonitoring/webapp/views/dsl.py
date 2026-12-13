"""Page "DSL": sync rate, signal quality, errors, 7-day detail and spectrum."""

import pandas as pd
import streamlit as st

from fritzboxmonitoring.webapp import data, i18n, state, ui
from fritzboxmonitoring.webapp.charts import dsl as dsl_charts


def _key_figures(conn: pd.DataFrame, lang: str) -> pd.DataFrame:
    rows = []
    for col, label in (("ds_mbit", "Downstream"), ("us_mbit", "Upstream")):
        s = conn[col].dropna()
        if s.empty:
            continue
        rows.append(
            {
                i18n.tr("dsl.col_direction", lang): label,
                i18n.tr("dsl.col_current", lang): ui.fmt_num(s.iloc[-1], 1, lang=lang),
                i18n.tr("dsl.col_min", lang): ui.fmt_num(s.min(), 1, lang=lang),
                i18n.tr("dsl.col_mean", lang): ui.fmt_num(s.mean(), 1, lang=lang),
                i18n.tr("dsl.col_max", lang): ui.fmt_num(s.max(), 1, lang=lang),
            }
        )
    return pd.DataFrame(rows)


def render() -> None:
    """Render the DSL page."""
    lang = state.get_lang()
    ds = data.get_dataset()
    start, end = state.get_range()
    st.title(i18n.tr("dsl.title", lang))
    st.caption(i18n.tr("dsl.caption", lang))
    conn = state.filter_df(ds.dsl_connection)
    neg = state.filter_df(ds.dsl_negotiated)
    t_sync, t_quality, t_err, t_detail = st.tabs(
        [
            i18n.tr("dsl.tab_sync", lang),
            i18n.tr("dsl.tab_quality", lang),
            i18n.tr("dsl.tab_errors", lang),
            i18n.tr("dsl.tab_detail", lang),
        ]
    )
    with t_sync:
        ui.show(dsl_charts.sync_rates(conn, neg, lang=lang), "dsl_sync")
        left, right = st.columns([1, 1])
        with left:
            ui.show(dsl_charts.sync_histogram(conn, lang=lang), "dsl_hist")
        with right:
            st.subheader(i18n.tr("dsl.key_figures", lang))
            ui.table(_key_figures(conn, lang))
    with t_quality:
        st.caption(i18n.tr("dsl.quality_caption", lang))
        ui.show(dsl_charts.snr_attenuation(neg, lang=lang), "dsl_snr")
    with t_err:
        freq = state.resolve_freq(state.get_agg(), start, end)
        st.caption(i18n.tr("dsl.errors_caption", lang, freq=freq))
        log_y = st.checkbox(i18n.tr("dsl.log_y", lang), key="dsl_log_y")
        ui.show(dsl_charts.error_increments(state.filter_df(ds.dsl_errors), freq, log_y, lang=lang), "dsl_errors")
    with t_detail:
        st.caption(i18n.tr("dsl.detail_caption", lang))
        ui.show(dsl_charts.graph_detail(ds.dsl_graph, lang=lang), "dsl_graph")
        ui.show(dsl_charts.spectrum(ds.dsl_spectrum_latest(), lang=lang), "dsl_spectrum")
