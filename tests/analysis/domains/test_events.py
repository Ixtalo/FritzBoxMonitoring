"""Tests for analysis.events (classification, rates, IP history) and availability per period."""

import gzip

import pandas as pd
import pytest

from fritzboxmonitoring.analysis.domains.events import (
    CATEGORIES,
    classify_events,
    ip_changes,
    load_ip_history,
    resync_rates,
)
from fritzboxmonitoring.analysis.parsers.devicelog import DeviceLogAnalyzer


LINES = [
    "01.03.24 10:00:00 [fritzbox7490] DSL antwortet nicht (Keine DSL-Synchronisierung).",
    "01.03.24 10:00:20 DSL-Synchronisierung beginnt (Training).",
    "01.03.24 10:01:00 DSL ist verfügbar (DSL-Synchronisierung besteht mit 253106/45764 kbit/s).",
    "01.03.24 10:01:30 Internetverbindung wurde erfolgreich hergestellt. IP-Adresse: 1.2.3.4, DNS-Server: x",
    "01.03.24 11:00:00 Internetverbindung wurde getrennt.",
    "01.03.24 11:00:05 Die Internetverbindung wird kurz unterbrochen, um der Zwangstrennung durch den Anbieter zuvorzukommen.",
    "01.03.24 11:01:00 Zeitüberschreitung bei der PPP-Aushandlung.",
    "01.03.24 11:02:00 PPPoE-Fehler: Zeitüberschreitung. pads: no srvname",
    "01.03.24 11:03:00 Anmeldung beim Internetanbieter ist fehlgeschlagen. 0014 X bad form",
    "01.03.24 11:04:00 IPv6-Präfix wurde erfolgreich bezogen. Neues Präfix: 2003::/56",
    "01.03.24 11:04:10 Internetverbindung IPv6 wurde erfolgreich hergestellt. IP-Adresse: 2003::1",
    "01.03.24 12:00:00 WLAN-Autokanal: Aktuelle Erfassung der WLAN-Umgebung (5 GHz) zur Optimierung läuft",
    "01.03.24 12:01:00 RADAR wurde auf Kanal 124 (Frequenz 5.620 GHz) erkannt, automatischer Kanalwechsel",
    "01.03.24 12:02:00 Temporärer Kanalwechsel auf Kanal 44 (Zero Wait DFS).",
    "01.03.24 12:03:00 WLAN-Übertragungsqualität durch reduzierte Kanalbandbreite erhöht (2,4 GHz).",
    "01.03.24 12:04:00 Internettelefonie mit abc über 192.168.1.5 war nicht erfolgreich. Ursache: Decline (603)",
    "01.03.24 12:05:00 Anmeldung der Internetrufnummer 123 war nicht erfolgreich. Ursache: DNS-Fehler",
    "01.03.24 12:06:00 Anmeldung an der FRITZ!Box Benutzeroberfläche von 192.168.1.9",
    "01.03.24 12:07:00 Der Dienstanbieter hat erfolgreich Einstellungen an dieses Gerät übertragen.",
]


@pytest.fixture
def events():
    return classify_events(DeviceLogAnalyzer(LINES).to_dataframe())


class TestClassify:
    def test_categories(self, events):
        cats = events["category"].tolist()
        assert cats == [
            "DSL-Sync verloren",
            "DSL-Training",
            "DSL verfügbar",
            "Internet verbunden",
            "Internet getrennt",
            "Zwangstrennung",
            "PPP-Timeout/PPPoE-Fehler",
            "PPP-Timeout/PPPoE-Fehler",
            "Anmeldung Anbieter fehlgeschlagen",
            "IPv6-Präfix",
            "IPv6-Präfix",
            "WLAN-Autokanal",
            "DFS/Radar",
            "DFS/Radar",
            "WLAN sonstig",
            "Telefonie-Fehler",
            "Telefonie-Fehler",
            "Anmeldung Benutzeroberfläche",
            "Sonstiges",
        ]
        assert set(cats) <= set(CATEGORIES)

    def test_source_prefix_stripped(self, events):
        assert events["source"].iloc[0] == "fritzbox7490"
        assert events["source"].iloc[1] == ""
        assert not events["message"].iloc[0].startswith("[")

    def test_severity(self, events):
        assert events["severity"].iloc[0] == "error"
        assert events["severity"].iloc[1] == "warning"
        assert events["severity"].iloc[2] == "info"
        assert set(events["severity"]) <= {"info", "warning", "error"}

    def test_empty(self):
        out = classify_events(pd.DataFrame(columns=["message"]))
        assert out.empty
        assert {"category", "severity", "source"} <= set(out.columns)

    def test_resync_rates(self, events):
        rates = resync_rates(events)
        assert len(rates) == 1
        assert rates["ds_kbit"].iloc[0] == 253106
        assert rates["us_kbit"].iloc[0] == 45764

    def test_resync_rates_empty(self):
        assert resync_rates(classify_events(pd.DataFrame(columns=["message"]))).empty


class TestIpHistory:
    @staticmethod
    def _gz(*members: bytes) -> bytes:
        return b"".join(gzip.compress(m) for m in members)

    def test_parse_mixed_formats(self, tmp_path):
        p = tmp_path / "myip.log.gz"
        p.write_bytes(
            self._gz(
                b'2020-05-21 22:44:31,806 INFO     {"external_ip": "1.1.1.1", "external_ip": \'1.1.1.1\', '
                b"\"external_ipv6\": '2003::1'}\n",
                b'2024-05-06 08:00:07 INFO     {"external_ip": "2.2.2.2", "external_ipv6": "2003::2"}\n'
                b"2024-05-06 08:00:08 ERROR    something unrelated\n",
                b'{"external_ip": "2.2.2.2", "external_ipv6": "2003::2"}\n{"external_ip": "3.3.3.3"}\n',
                b"garbage without ip\n",
            )
        )
        df = load_ip_history(p)
        assert df["external_ip"].tolist() == ["1.1.1.1", "2.2.2.2", "2.2.2.2", "3.3.3.3"]
        assert df["timestamp"].iloc[0] == pd.Timestamp("2020-05-21 22:44:31")
        assert pd.isna(df["timestamp"].iloc[2])
        assert df["seq"].tolist() == [0, 1, 2, 3]

    def test_parse_jsonl_with_iso_timestamps(self, tmp_path):
        p = tmp_path / "myip.log.gz"
        p.write_bytes(
            self._gz(
                b'{"timestamp": "2025-08-23T12:15:03+02:00", "external_ip": "1.1.1.1", "external_ipv6": "2003::1"}\n'
                b'{"timestamp": "2026-12-08T12:10:38+01:00", "external_ip": "2.2.2.2", "external_ipv6": "2003::2"}\n'
                b'{"timestamp": "2024-06-14T03:20:32+02:00", "external_ip": null, "external_ipv6": "2003::3"}\n'
                b'{"timestamp": "not-a-date", "external_ip": "3.3.3.3", "external_ipv6": null}\n'
                b'{"timestamp": "2026-12-09T12:10:38+01:00", "external_ip": null, "external_ipv6": null}\n'
            )
        )
        df = load_ip_history(p)
        assert df["external_ip"].tolist() == ["1.1.1.1", "2.2.2.2", "", "3.3.3.3"]
        assert df["external_ipv6"].tolist() == ["2003::1", "2003::2", "2003::3", ""]
        assert df["timestamp"].iloc[0] == pd.Timestamp("2025-08-23 12:15:03")
        assert df["timestamp"].iloc[1] == pd.Timestamp("2026-12-08 12:10:38")
        assert df["timestamp"].iloc[2] == pd.Timestamp("2024-06-14 03:20:32")
        assert pd.isna(df["timestamp"].iloc[3])
        assert df["seq"].tolist() == [0, 1, 2, 3]

    def test_changes_only(self, tmp_path):
        p = tmp_path / "myip.log.gz"
        p.write_bytes(
            self._gz(
                b'{"external_ip": "1.1.1.1", "external_ipv6": "a"}\n{"external_ip": "1.1.1.1", "external_ipv6": "a"}\n'
                b'{"external_ip": "1.1.1.1", "external_ipv6": "b"}\n{"external_ip": "2.2.2.2", "external_ipv6": "b"}\n'
            )
        )
        ch = ip_changes(load_ip_history(p))
        assert ch["seq"].tolist() == [0, 2, 3]

    def test_missing_file(self, tmp_path):
        assert load_ip_history(tmp_path / "nope.gz").empty

    def test_corrupt_file(self, tmp_path):
        p = tmp_path / "x.gz"
        p.write_bytes(b"not gzip")
        assert load_ip_history(p).empty
