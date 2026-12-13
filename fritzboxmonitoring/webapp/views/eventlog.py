"""Page "Ereignislog" / "Event Log": filterable device log events and IP changes."""

import pandas as pd
import streamlit as st

from fritzboxmonitoring.webapp import data, i18n, state, ui
from fritzboxmonitoring.webapp.charts import events as event_charts


MAX_ROWS = 20_000


def _date_range(ds, ev: pd.DataFrame) -> tuple[pd.Timestamp, pd.Timestamp]:
    span = ds.log_span
    if span is not None:
        return span
    if len(ev):
        return ev.index.min(), ev.index.max()
    now = pd.Timestamp.now()
    return now, now


def render() -> None:
    """Render the event log page."""
    lang = state.get_lang()
    ds = data.get_dataset()
    st.title(i18n.tr("eventlog.title", lang))
    st.caption(i18n.tr("eventlog.caption", lang))
    ev = ds.events
    first, last = _date_range(ds, ev)
    c1, c2, c3, c4 = st.columns([2, 2, 2, 2])
    categories = c1.multiselect(
        i18n.tr("eventlog.filter_category", lang),
        sorted(ev["category"].dropna().unique()) if len(ev) else [],
        format_func=lambda c: i18n.translate_event_category(c, lang),
        key="events_categories",
    )
    severities = c2.multiselect(
        i18n.tr("eventlog.filter_severity", lang),
        ["error", "warning", "info"],
        format_func=lambda s: i18n.translate_severity(s, lang),
        key="events_severity",
    )
    query = c3.text_input(i18n.tr("eventlog.filter_search", lang), key="events_search")
    picked = c4.date_input(
        i18n.tr("eventlog.filter_range", lang),
        value=(first.date(), last.date()),
        min_value=first.date(),
        max_value=last.date(),
        key="events_range",
    )
    filtered = ev
    if len(ev):
        if isinstance(picked, tuple | list) and len(picked) == 2:
            lo, hi = pd.Timestamp(picked[0]), pd.Timestamp(picked[1]) + pd.Timedelta(days=1)
            filtered = filtered[(filtered.index >= lo) & (filtered.index < hi)]
        if categories:
            filtered = filtered[filtered["category"].isin(categories)]
        if severities:
            filtered = filtered[filtered["severity"].isin(severities)]
        if query:
            filtered = filtered[filtered["message"].str.contains(query, case=False, regex=False)]
    col_time = i18n.tr("overview.col_time", lang)
    table = pd.DataFrame(
        {
            col_time: filtered.index,
            i18n.tr("overview.col_severity", lang): filtered["severity"]
            .map(lambda s: i18n.translate_severity(s, lang))
            .to_numpy(),
            i18n.tr("overview.col_category", lang): filtered["category"]
            .map(lambda c: i18n.translate_event_category(c, lang))
            .to_numpy(),
            i18n.tr("eventlog.col_source", lang): filtered["source"].to_numpy(),
            i18n.tr("overview.col_message", lang): filtered["message"].to_numpy(),
        }
    ).iloc[::-1]
    count_key = "eventlog.count_capped" if len(table) > MAX_ROWS else "eventlog.count"
    st.caption(i18n.tr(count_key, lang, count=len(table), max_rows=MAX_ROWS))
    ui.table(
        table.head(MAX_ROWS),
        column_config={col_time: st.column_config.DatetimeColumn(col_time, format=i18n.ST_DATETIME_SEC_FMT[lang])},
    )
    st.download_button(
        i18n.tr("eventlog.download", lang),
        table.to_csv(index=False, sep=";" if lang == "de" else ",", decimal="," if lang == "de" else ".").encode(
            "utf-8-sig"
        ),
        file_name=i18n.tr("eventlog.download_file", lang),
        mime="text/csv",
        key="events_download",
    )
    ui.show(event_charts.category_per_week(filtered, lang=lang), "events_category")
    ui.show(event_charts.severity_over_time(filtered, lang=lang), "events_severity_chart")

    st.subheader(i18n.tr("eventlog.ip_subheader", lang))
    ip = ds.ip_history
    ui.table(
        pd.DataFrame(
            {
                col_time: ip["timestamp"].to_numpy() if len(ip) else [],
                "IPv4": ip["external_ip"].to_numpy() if len(ip) else [],
                "IPv6": ip["external_ipv6"].to_numpy() if len(ip) else [],
            }
        ).iloc[::-1],
        column_config={col_time: st.column_config.DatetimeColumn(col_time, format=i18n.ST_DATETIME_FMT[lang])},
    )
    st.caption(i18n.tr("eventlog.ip_caption", lang))
