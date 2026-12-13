"""Global sidebar (language, period, aggregation, freshness) and its session state."""

import pandas as pd
import streamlit as st

from fritzboxmonitoring.webapp import data, i18n


PRESETS = ["7 Tage", "30 Tage", "90 Tage", "1 Jahr", "Alles", "Benutzerdefiniert"]
DEFAULT_PRESET = "90 Tage"
_PRESET_DAYS = {"7 Tage": 7, "30 Tage": 30, "90 Tage": 90, "1 Jahr": 365}
_PRESET_KEYS = {
    "7 Tage": "preset.7d",
    "30 Tage": "preset.30d",
    "90 Tage": "preset.90d",
    "1 Jahr": "preset.1y",
    "Alles": "preset.all",
    "Benutzerdefiniert": "preset.custom",
}
AGGREGATIONS = ["Automatisch", "Roh", "1 h", "6 h", "1 Tag"]
_AGG_RULES = {"1 h": "1h", "6 h": "6h", "1 Tag": "1D"}
_AGG_KEYS = {
    "Automatisch": "agg.auto",
    "Roh": "agg.raw",
    "1 h": "agg.1h",
    "6 h": "agg.6h",
    "1 Tag": "agg.1d",
}
_DAY_END = pd.Timedelta(days=1) - pd.Timedelta(1, "ns")


def _context_locale() -> tuple[str | None, str | None]:
    """Read browser locale and Accept-Language from ``st.context`` safely."""
    try:
        locale = st.context.locale
        headers = st.context.headers
        accept = headers.get("Accept-Language") if headers else None
        return locale, accept
    except Exception:
        return None, None


def init_lang() -> str:
    """Initialize and return the active UI language (``'de'`` or ``'en'``).

    Priority: existing ``st.session_state['lang']`` -> ``?lang=`` query parameter ->
    browser locale auto-detection.

    :return: Active language code.
    """
    current = st.session_state.get("lang")
    if current in i18n.SUPPORTED_LANGS:
        return current
    try:
        qp = i18n.normalize_lang(st.query_params.get("lang"))
    except Exception:
        qp = None
    lang = qp if qp is not None else i18n.detect_lang(*_context_locale())
    st.session_state["lang"] = lang
    return lang


def get_lang() -> str:
    """Return the active UI language from session state (initializing if needed).

    :return: ``'de'`` or ``'en'``.
    """
    lang = st.session_state.get("lang")
    if lang in i18n.SUPPORTED_LANGS:
        return lang
    return init_lang()


def data_bounds(ds) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Return the time of the first and newest snapshot.

    :param ds: Dataset.
    :return: (first, last); both now if there is no data.
    """
    for frame in (ds.metadata, ds.dsl_connection):
        if frame is not None and len(frame):
            return frame.index.min(), frame.index.max()
    now = pd.Timestamp.now()
    return now, now


def preset_range(
    preset: str,
    first: pd.Timestamp,
    last: pd.Timestamp,
    custom: tuple[pd.Timestamp, pd.Timestamp] | None = None,
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Translate a preset into a closed time range (whole days, relative to the newest snapshot).

    :param preset: One of :data:`PRESETS`.
    :param first: First snapshot.
    :param last: Newest snapshot.
    :param custom: (start, end) days for the custom preset.
    :return: (start at 00:00, end at 23:59:59.999999999).
    """
    if preset == "Alles":
        return first.normalize(), last.normalize() + _DAY_END
    if preset == "Benutzerdefiniert" and custom is not None:
        return pd.Timestamp(custom[0]).normalize(), pd.Timestamp(custom[1]).normalize() + _DAY_END
    days = _PRESET_DAYS.get(preset, _PRESET_DAYS[DEFAULT_PRESET])
    return last.normalize() - pd.Timedelta(days=days - 1), last.normalize() + _DAY_END


def get_range() -> tuple[pd.Timestamp, pd.Timestamp] | None:
    """Return the period selected in the sidebar.

    :return: (start, end) or None before the sidebar was rendered.
    """
    return st.session_state.get("date_range")


def get_agg() -> str:
    """Return the aggregation chosen in the sidebar.

    :return: One of :data:`AGGREGATIONS`.
    """
    return st.session_state.get("agg", AGGREGATIONS[0])


def resolve_freq(choice: str, start: pd.Timestamp, end: pd.Timestamp, raw: str = "1h") -> str:
    """Translate the aggregation choice into a pandas resample rule.

    :param choice: Sidebar label.
    :param start: Period start.
    :param end: Period end.
    :param raw: Rule used for "Roh" (finest sensible resolution).
    :return: Pandas rule.
    """
    if choice == "Roh":
        return raw
    if choice in _AGG_RULES:
        return _AGG_RULES[choice]
    days = (end - start).days
    if days <= 14:
        return "1h"
    return "6h" if days <= 120 else "1D"


def filter_df(df, rng: tuple[pd.Timestamp, pd.Timestamp] | None = None):
    """Restrict a time-indexed frame/series to the selected period.

    :param df: Frame or series (frames without DatetimeIndex are returned unchanged).
    :param rng: (start, end) inclusive; default: the sidebar selection.
    :return: Filtered object.
    """
    rng = rng if rng is not None else get_range()
    if rng is None or df is None or not isinstance(df.index, pd.DatetimeIndex) or df.empty:
        return df
    return df[(df.index >= rng[0]) & (df.index <= rng[1])]


def _on_demo_toggle() -> None:
    """Drop custom date picks when switching between real and demo data bounds."""
    st.session_state.pop("custom_range", None)


def _on_demo_seed_change() -> None:
    """Persist the chosen demo seed independently of the widget key lifecycle."""
    val = st.session_state.get("demo_seed_input")
    if val is not None:
        st.session_state["demo_seed"] = int(val)


def render_sidebar(ds) -> None:
    """Render the global sidebar and store the selection in the session state.

    :param ds: Dataset.
    """
    lang = init_lang()
    date_fmt = i18n.DATE_FMT[lang]
    dt_fmt = i18n.DATETIME_FMT[lang]
    first, last = data_bounds(ds)
    with st.sidebar:
        st.radio(
            i18n.tr("sidebar.language", lang),
            list(i18n.SUPPORTED_LANGS),
            format_func=lambda code: i18n.LANG_OPTIONS.get(code, code),
            horizontal=True,
            key="lang",
        )
        lang = get_lang()
        date_fmt = i18n.DATE_FMT[lang]
        dt_fmt = i18n.DATETIME_FMT[lang]
        if data.is_demo_env():
            demo_active = True
        else:
            st.session_state.setdefault("demo_mode", False)
            demo_active = st.toggle(
                i18n.tr("sidebar.demo_toggle", lang),
                key="demo_mode",
                on_change=_on_demo_toggle,
                help=i18n.tr("sidebar.demo_toggle_help", lang),
            )
        if demo_active:
            st.warning(i18n.tr("sidebar.demo_warning_short", lang))
            seed = data.get_demo_seed()
            st.session_state["demo_seed"] = seed
            st.number_input(
                i18n.tr("sidebar.demo_seed", lang),
                min_value=0,
                value=seed,
                step=1,
                key="demo_seed_input",
                on_change=_on_demo_seed_change,
                help=i18n.tr("sidebar.demo_seed_help", lang),
            )
        st.header(i18n.tr("sidebar.period", lang))
        preset = st.selectbox(
            i18n.tr("sidebar.period", lang),
            PRESETS,
            index=PRESETS.index(DEFAULT_PRESET),
            format_func=lambda p: i18n.tr(_PRESET_KEYS[p], lang),
            key="preset",
        )
        custom = None
        if preset == "Benutzerdefiniert":
            default = (max(first, last - pd.Timedelta(days=89)).date(), last.date())
            picked = st.date_input(
                i18n.tr("sidebar.from_to", lang),
                value=default,
                min_value=first.date(),
                max_value=last.date(),
                key="custom_range",
            )
            if isinstance(picked, tuple | list) and len(picked) == 2:
                custom = (pd.Timestamp(picked[0]), pd.Timestamp(picked[1]))
        st.session_state["date_range"] = preset_range(preset, first, last, custom)
        st.selectbox(
            i18n.tr("sidebar.aggregation", lang),
            AGGREGATIONS,
            format_func=lambda a: i18n.tr(_AGG_KEYS[a], lang),
            key="agg",
            help=i18n.tr("sidebar.aggregation_help", lang),
        )
        start, end = st.session_state["date_range"]
        st.caption(i18n.tr("sidebar.shown_range", lang, start=f"{start:{date_fmt}}", end=f"{end:{date_fmt}}"))
        st.divider()
        st.subheader(i18n.tr("sidebar.data_status", lang))
        age = pd.Timestamp.now() - last
        st.caption(i18n.tr("sidebar.newest_snapshot", lang, ts=f"{last:{dt_fmt}}", age=metrics_age(age, lang)))
        label_sources = i18n.tr("sidebar.sources_demo" if demo_active else "sidebar.sources_real", lang)
        st.caption(f"{ds.n_sources} {label_sources}")
        if age > pd.Timedelta(hours=24):
            st.warning(i18n.tr("sidebar.stale_24h", lang))
        if st.button(i18n.tr("sidebar.reload", lang), width="stretch"):
            data.reload()
            st.rerun()
    if demo_active:
        st.warning(i18n.tr("sidebar.demo_warning_main", lang), icon="🧪")


def metrics_age(age: pd.Timedelta, lang: str = i18n.DEFAULT_LANG) -> str:
    """Format an age for the freshness info.

    :param age: Time since the newest snapshot.
    :param lang: Target language (``'de'`` or ``'en'``).
    :return: Localized text.
    """
    hours = age.total_seconds() / 3600
    if hours < 1:
        return f"{int(age.total_seconds() // 60)} min"
    if hours < 48:
        return f"{hours:.0f} h"
    return i18n.tr("sidebar.age_days", lang, days=age.days)
