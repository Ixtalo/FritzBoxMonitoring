"""Page "Telefonie" / "Telephony": call statistics (aggregates only, no phone numbers)."""

import streamlit as st

from fritzboxmonitoring.webapp import data, i18n, state, ui
from fritzboxmonitoring.webapp.charts import telephony as call_charts


def render() -> None:
    """Render the telephony page."""
    lang = state.get_lang()
    ds = data.get_dataset()
    st.title(i18n.tr("telephony.title", lang))
    st.caption(i18n.tr("telephony.caption", lang))
    calls = state.filter_df(ds.calls)
    cols = st.columns(4)
    missed = int((calls["call_type_label"] == "verpasst").sum()) if len(calls) else 0
    answered = calls["duration"][calls["duration"].dt.total_seconds() > 0] if len(calls) else calls
    cols[0].metric(i18n.tr("telephony.kpi_calls", lang), str(len(calls)))
    cols[1].metric(i18n.tr("telephony.kpi_missed", lang), str(missed))
    cols[2].metric(i18n.tr("telephony.kpi_total_dur", lang), ui.fmt_duration(answered.sum() if len(answered) else None))
    cols[3].metric(i18n.tr("telephony.kpi_avg_dur", lang), ui.fmt_duration(answered.mean() if len(answered) else None))
    ui.show(call_charts.per_day(calls, lang=lang), "calls_day")
    left, right = st.columns(2)
    with left:
        ui.show(call_charts.weekday_hour(calls, lang=lang), "calls_heat")
    with right:
        ui.show(call_charts.duration_histogram(calls, lang=lang), "calls_duration")
