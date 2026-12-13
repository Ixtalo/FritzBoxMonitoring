"""Page "Datenqualität" / "Data Quality": completeness of the collected snapshots and logs."""

import pandas as pd
import streamlit as st

from fritzboxmonitoring.webapp import data, i18n, metrics, state, ui
from fritzboxmonitoring.webapp.charts import overview as overview_charts


def render() -> None:
    """Render the data quality page."""
    lang = state.get_lang()
    date_fmt = i18n.DATE_FMT[lang]
    dt_fmt = i18n.DATETIME_FMT[lang]
    ds = data.get_dataset()
    st.title(i18n.tr("quality.title", lang))
    st.caption(i18n.tr("quality.caption", lang))
    meta = ds.metadata
    first, last = state.data_bounds(ds)
    cols = st.columns(4)
    cols[0].metric(i18n.tr("quality.kpi_snapshots", lang), str(len(meta)))
    cols[1].metric(i18n.tr("quality.kpi_first", lang), f"{first:{date_fmt}}" if len(meta) else "\u2013")
    cols[2].metric(i18n.tr("quality.kpi_last", lang), f"{last:{dt_fmt}}" if len(meta) else "\u2013")
    span = ds.log_span
    cols[3].metric(i18n.tr("quality.kpi_log_until", lang), f"{span[1]:{date_fmt}}" if span else "\u2013")
    if span is not None:
        st.caption(i18n.tr("quality.log_span", lang, start=f"{span[0]:{dt_fmt}}", end=f"{span[1]:{dt_fmt}}"))
    ui.stale_log_hint(ds, last)

    ui.show(overview_charts.snapshots_per_day(state.filter_df(meta), lang=lang), "quality_snapshots")
    st.subheader(i18n.tr("quality.gaps_subheader", lang))
    col_from = i18n.tr("quality.col_from", lang)
    col_to = i18n.tr("quality.col_to", lang)
    col_dur = i18n.tr("outages.col_duration", lang)
    gap_table = (
        metrics.gaps(meta.index, pd.Timedelta(days=1)) if len(meta) else pd.DataFrame(columns=["Von", "Bis", "Dauer"])
    )
    if gap_table.empty:
        st.success(i18n.tr("quality.no_gaps", lang))
    else:
        gap_table["Dauer"] = gap_table["Dauer"].map(ui.fmt_duration)
        gap_table = gap_table.rename(columns={"Von": col_from, "Bis": col_to, "Dauer": col_dur})
        ui.table(
            gap_table.iloc[::-1],
            column_config={
                col_from: st.column_config.DatetimeColumn(col_from, format=i18n.ST_DATETIME_FMT[lang]),
                col_to: st.column_config.DatetimeColumn(col_to, format=i18n.ST_DATETIME_FMT[lang]),
            },
        )
    ui.show(overview_charts.failed_endpoints(state.filter_df(meta), lang=lang), "quality_failed")

    st.subheader(i18n.tr("quality.versions_subheader", lang))
    if len(meta) and "program_version" in meta:
        col_first = i18n.tr("quality.col_first_seen", lang)
        col_last = i18n.tr("quality.col_last_seen", lang)
        col_snaps = i18n.tr("quality.kpi_snapshots", lang)
        versions = meta.groupby("program_version").apply(
            lambda g: pd.Series({col_first: g.index.min(), col_last: g.index.max(), col_snaps: len(g)}),
            include_groups=False,
        )
        ui.table(versions.reset_index().rename(columns={"program_version": "Version"}))
    with st.expander(i18n.tr("quality.expander_tables", lang)):
        ui.table(ds.describe().reset_index())
