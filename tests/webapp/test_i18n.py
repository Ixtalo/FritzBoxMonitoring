"""Unit tests for the i18n module, locale auto-detection, and value translators."""

import pytest

from fritzboxmonitoring.webapp import i18n


class TestLocaleDetection:
    @pytest.mark.parametrize(
        ("locale", "accept_language", "expected"),
        [
            ("de-DE", None, "de"),
            ("de", None, "de"),
            ("de_AT", None, "de"),
            ("en-US", None, "en"),
            ("en", None, "en"),
            ("en_GB", None, "en"),
            ("fr-FR", None, "en"),
            (None, "de-DE,de;q=0.9,en;q=0.8", "de"),
            (None, "en-US,en;q=0.9", "en"),
            (None, "es-ES,es;q=0.9", "en"),
            (None, None, "de"),
            ("", "", "de"),
        ],
    )
    def test_detect_lang(self, locale, accept_language, expected):
        assert i18n.detect_lang(locale, accept_language) == expected

    def test_normalize_lang(self):
        assert i18n.normalize_lang("de") == "de"
        assert i18n.normalize_lang("EN") == "en"
        assert i18n.normalize_lang("de-DE") == "de"
        assert i18n.normalize_lang("fr") is None
        assert i18n.normalize_lang(None) is None


class TestTranslations:
    def test_all_de_keys_have_en_translation(self):
        de_keys = set(i18n.TRANSLATIONS["de"])
        en_keys = set(i18n.TRANSLATIONS["en"])
        assert de_keys == en_keys

    def test_tr_formats_placeholders(self):
        assert i18n.tr("common.no_data", "de") == "Keine Daten"
        assert i18n.tr("common.no_data", "en") == "No data"

    def test_tr_unknown_key_returns_key(self):
        assert i18n.tr("nonexistent.key", "en") == "nonexistent.key"

    def test_event_category_translation(self):
        assert i18n.translate_event_category("DSL-Sync verloren", "de") == "DSL-Sync verloren"
        assert i18n.translate_event_category("DSL-Sync verloren", "en") == "DSL sync lost"
        assert i18n.translate_event_category("Unknown Category", "en") == "Unknown Category"

    def test_severity_translation(self):
        assert i18n.translate_severity("error", "de") == "Fehler"
        assert i18n.translate_severity("error", "en") == "Error"

    def test_call_type_translation(self):
        assert i18n.translate_call_type("verpasst", "de") == "Verpasst"
        assert i18n.translate_call_type("verpasst", "en") == "Missed"

    def test_energy_component_translation(self):
        assert i18n.translate_energy_component("Hauptprozessor", "de") == "Hauptprozessor"
        assert i18n.translate_energy_component("Hauptprozessor", "en") == "Main processor"
        assert i18n.translate_energy_component("WLAN", "en") == "Wi-Fi"
