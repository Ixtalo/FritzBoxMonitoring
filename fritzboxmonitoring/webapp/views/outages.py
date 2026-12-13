"""Page "Ausfälle & SLA" / "Outages & SLA": outages, availability and causes."""

import pandas as pd
import streamlit as st

from fritzboxmonitoring.webapp import data, i18n, state, ui
from fritzboxmonitoring.webapp.charts import outages as outage_charts


def _kpis(out: pd.DataFrame, lang: str) -> None:
    cols = st.columns(4)
    cols[0].metric(i18n.tr("outages.kpi_count", lang), str(len(out)))
    cols[1].metric(i18n.tr("outages.kpi_total", lang), ui.fmt_duration(out["duration"].sum() if len(out) else None))
    cols[2].metric(i18n.tr("outages.kpi_median", lang), ui.fmt_duration(out["duration"].median() if len(out) else None))
    cols[3].metric(i18n.tr("outages.kpi_longest", lang), ui.fmt_duration(out["duration"].max() if len(out) else None))


def _availability_table(avail: pd.DataFrame, sla: float, lang: str) -> pd.DataFrame:
    return pd.DataFrame(
        {
            i18n.tr("outages.col_year", lang): avail.index.year,
            i18n.tr("outages.col_observed", lang): avail["observed_hours"].round(1).to_numpy(),
            i18n.tr("outages.col_outage_h", lang): avail["outage_hours"].round(2).to_numpy(),
            i18n.tr("outages.col_avail_pct", lang): avail["availability_pct"].round(3).to_numpy(),
            i18n.tr("outages.col_outages", lang): avail["outages"].to_numpy(),
            i18n.tr("outages.col_sla_met", lang): ["✅" if v >= sla else "❌" for v in avail["availability_pct"]],
        }
    )


def render() -> None:
    """Render the outages and SLA page."""
    lang = state.get_lang()
    ds = data.get_dataset()
    _, end = state.get_range()
    st.title(i18n.tr("outages.title", lang))
    st.caption(i18n.tr("outages.caption", lang))
    ui.stale_log_hint(ds, end)
    out = state.filter_df(ds.outages)
    _kpis(out, lang)
    t_cal, t_pattern, t_time, t_sla, t_cause = st.tabs(
        [
            i18n.tr("outages.tab_cal", lang),
            i18n.tr("outages.tab_pattern", lang),
            i18n.tr("outages.tab_time", lang),
            i18n.tr("outages.tab_sla", lang),
            i18n.tr("outages.tab_causes", lang),
        ]
    )
    with t_cal:
        st.caption(i18n.tr("outages.cal_caption", lang))
        ui.show(outage_charts.calendar_heatmap(out, lang=lang), "outages_calendar")
    with t_pattern:
        left, right = st.columns(2)
        with left:
            ui.show(outage_charts.weekday_hour(out, lang=lang), "outages_weekday_hour")
        with right:
            ui.show(outage_charts.duration_histogram(out, lang=lang), "outages_duration")
    with t_time:
        unit = st.radio(
            i18n.tr("outages.time_unit", lang),
            ["W", "ME"],
            format_func=lambda u: i18n.tr("common.week" if u == "W" else "common.month", lang),
            horizontal=True,
            key="outages_freq",
        )
        ui.show(outage_charts.outage_minutes(out, unit, lang=lang), "outages_minutes")
        st.caption(i18n.tr("outages.resync_caption", lang))
        ui.show(outage_charts.resync_rates(state.filter_df(ds.resync_rates()), lang=lang), "outages_resync")
    with t_sla:
        sla = st.slider(i18n.tr("outages.sla_slider", lang), 90.0, 100.0, 97.0, 0.1, key="sla")
        st.caption(i18n.tr("outages.sla_caption", lang))
        yearly = ds.availability("YE")
        monthly = state.filter_df(ds.availability("ME"))
        left, right = st.columns(2)
        with left:
            ui.show(
                outage_charts.availability_bars(
                    yearly, sla, i18n.tr("outages.avail_year_title", lang), "%Y", lang=lang
                ),
                "outages_avail_year",
            )
        with right:
            ui.show(
                outage_charts.availability_bars(
                    monthly, sla, i18n.tr("outages.avail_month_title", lang), "%m/%Y", lang=lang
                ),
                "outages_avail_month",
            )
        if len(yearly):
            ui.table(_availability_table(yearly, sla, lang))
        st.subheader(i18n.tr("outages.top10", lang))
        top = out.nlargest(10, "duration") if len(out) else out
        col_begin = i18n.tr("outages.col_begin", lang)
        col_end = i18n.tr("outages.col_end", lang)
        col_dur = i18n.tr("outages.col_duration", lang)
        dt_fmt = i18n.ST_DATETIME_FMT[lang]
        ui.table(
            pd.DataFrame(
                {
                    col_begin: top["begin"].to_numpy() if len(top) else [],
                    col_end: top["end"].to_numpy() if len(top) else [],
                    col_dur: [ui.fmt_duration(d) for d in top["duration"]] if len(top) else [],
                }
            ),
            column_config={
                col_begin: st.column_config.DatetimeColumn(col_begin, format=dt_fmt),
                col_end: st.column_config.DatetimeColumn(col_end, format=dt_fmt),
            },
        )
    with t_cause:
        st.caption(i18n.tr("outages.causes_caption", lang))
        ui.show(outage_charts.cause_breakdown(state.filter_df(ds.events), lang=lang), "outages_causes")
