"""Internationalization (DE/EN) helpers and translation tables for the web app and charts."""

from __future__ import annotations

from fritzboxmonitoring.webapp.i18n.de import MESSAGES as _DE
from fritzboxmonitoring.webapp.i18n.en import MESSAGES as _EN


SUPPORTED_LANGS: tuple[str, ...] = ("de", "en")
DEFAULT_LANG = "de"

LANG_OPTIONS: dict[str, str] = {"de": "DE", "en": "EN"}

WEEKDAYS: dict[str, list[str]] = {
    "de": ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"],
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
}

DATE_FMT: dict[str, str] = {"de": "%d.%m.%Y", "en": "%Y-%m-%d"}
DATETIME_FMT: dict[str, str] = {"de": "%d.%m.%Y %H:%M", "en": "%Y-%m-%d %H:%M"}
DATETIME_SEC_FMT: dict[str, str] = {"de": "%d.%m.%Y %H:%M:%S", "en": "%Y-%m-%d %H:%M:%S"}
ST_DATETIME_FMT: dict[str, str] = {"de": "DD.MM.YYYY HH:mm", "en": "YYYY-MM-DD HH:mm"}
ST_DATETIME_SEC_FMT: dict[str, str] = {"de": "DD.MM.YYYY HH:mm:ss", "en": "YYYY-MM-DD HH:mm:ss"}
PLOTLY_SEPARATORS: dict[str, str] = {"de": ",.", "en": ".,"}

EVENT_CATEGORY_EN: dict[str, str] = {
    "DSL-Sync verloren": "DSL sync lost",
    "DSL-Training": "DSL training",
    "DSL verfügbar": "DSL available",
    "DSL-Datenrate angepasst": "DSL data rate adjusted",
    "Zwangstrennung": "Forced disconnect",
    "IPv6-Präfix": "IPv6 prefix",
    "Internet verbunden": "Internet connected",
    "Internet getrennt": "Internet disconnected",
    "PPP-Timeout/PPPoE-Fehler": "PPP timeout / PPPoE error",
    "Anmeldung Anbieter fehlgeschlagen": "ISP login failed",
    "WLAN-Autokanal": "Wi-Fi auto-channel",
    "DFS/Radar": "DFS / Radar",
    "WLAN sonstig": "Wi-Fi other",
    "Telefonie-Fehler": "Telephony error",
    "Anmeldung Benutzeroberfläche": "Web UI login",
    "Sonstiges": "Other",
}

SEVERITY_LABELS: dict[str, dict[str, str]] = {
    "de": {"error": "Fehler", "warning": "Warnung", "info": "Info"},
    "en": {"error": "Error", "warning": "Warning", "info": "Info"},
}

CALL_TYPE_LABELS: dict[str, dict[str, str]] = {
    "de": {"eingehend": "Eingehend", "verpasst": "Verpasst", "abgewiesen": "Abgewiesen", "ausgehend": "Ausgehend"},
    "en": {"eingehend": "Incoming", "verpasst": "Missed", "abgewiesen": "Rejected", "ausgehend": "Outgoing"},
}

ENERGY_COMPONENT_EN: dict[str, str] = {
    "Hauptprozessor": "Main processor",
    "WLAN": "Wi-Fi",
    "DSL": "DSL",
    "USB": "USB",
    "FON": "FON",
}


def normalize_lang(raw: str | None) -> str | None:
    """Normalize a language or locale string to ``'de'`` or ``'en'`` if supported.

    :param raw: Raw language/locale string (e.g. ``'de-DE'``, ``'en_US'``).
    :return: ``'de'``, ``'en'``, or ``None`` if not recognized.
    """
    if not raw:
        return None
    primary = raw.strip().split(",")[0].split(";")[0].strip().lower()
    if not primary:
        return None
    base = primary.replace("_", "-").split("-")[0]
    if base in SUPPORTED_LANGS:
        return base
    return None


def detect_lang(locale: str | None = None, accept_language: str | None = None) -> str:
    """Detect the initial UI language from browser locale or Accept-Language header.

    Returns ``'de'`` for German locales, ``'en'`` for English or any other non-German
    locale, and ``DEFAULT_LANG`` when no locale information is available.

    :param locale: Browser locale string (e.g. from ``st.context.locale``).
    :param accept_language: ``Accept-Language`` HTTP header value.
    :return: ``'de'`` or ``'en'``.
    """
    for candidate in (locale, accept_language):
        if not candidate or not candidate.strip():
            continue
        norm = normalize_lang(candidate)
        return norm if norm is not None else "en"
    return DEFAULT_LANG


TRANSLATIONS: dict[str, dict[str, str]] = {
    "de": _DE,
    "en": _EN,
}


def tr(key: str, lang: str = DEFAULT_LANG, **kwargs) -> str:
    """Translate ``key`` into ``lang`` and format optional placeholders.

    :param key: Translation key.
    :param lang: Target language (``'de'`` or ``'en'``).
    :param kwargs: Placeholder arguments for ``str.format``.
    :return: Translated string, or ``key`` if unknown.
    """
    table = TRANSLATIONS.get(lang, TRANSLATIONS[DEFAULT_LANG])
    text = table.get(key) or TRANSLATIONS[DEFAULT_LANG].get(key) or key
    return text.format(**kwargs) if kwargs else text


def translate_event_category(category: str, lang: str = DEFAULT_LANG) -> str:
    """Translate a canonical German event category to ``lang``."""
    if lang == "de":
        return category
    return EVENT_CATEGORY_EN.get(category, category)


def translate_severity(severity: str, lang: str = DEFAULT_LANG) -> str:
    """Translate a canonical severity (``error``, ``warning``, ``info``) to ``lang``."""
    labels = SEVERITY_LABELS.get(lang, SEVERITY_LABELS[DEFAULT_LANG])
    return labels.get(severity, severity)


def translate_call_type(call_type: str, lang: str = DEFAULT_LANG) -> str:
    """Translate a canonical call type label to ``lang``."""
    labels = CALL_TYPE_LABELS.get(lang, CALL_TYPE_LABELS[DEFAULT_LANG])
    return labels.get(call_type, call_type.capitalize())


def translate_energy_component(component: str, lang: str = DEFAULT_LANG) -> str:
    """Translate a canonical energy component column name to ``lang``."""
    if lang == "de":
        return component
    return ENERGY_COMPONENT_EN.get(component, component)


def weekdays(lang: str = DEFAULT_LANG) -> list[str]:
    """Return weekday abbreviations (Mon..Sun) in ``lang``."""
    return WEEKDAYS.get(lang, WEEKDAYS[DEFAULT_LANG])


def separators(lang: str = DEFAULT_LANG) -> str:
    """Return Plotly decimal/thousands separator config for ``lang``."""
    return PLOTLY_SEPARATORS.get(lang, PLOTLY_SEPARATORS[DEFAULT_LANG])


def hover_time(lang: str = DEFAULT_LANG) -> str:
    """Return Plotly strftime hover format for timestamps."""
    return DATETIME_FMT.get(lang, DATETIME_FMT[DEFAULT_LANG])


def hover_date(lang: str = DEFAULT_LANG) -> str:
    """Return Plotly strftime hover format for dates."""
    return DATE_FMT.get(lang, DATE_FMT[DEFAULT_LANG])
