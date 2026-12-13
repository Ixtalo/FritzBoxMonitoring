#!pytest
# pylint: disable=missing-module-docstring,invalid-name,missing-function-docstring
import json
from socket import herror

from fritzconnection.core.exceptions import FritzActionError, FritzConnectionException, FritzServiceError
import pytest
import requests

from fritzboxmonitoring.collect import myip
from fritzboxmonitoring.collect import tr064 as common


KNOWN_HOSTS = {
    "127.0.0.1": "localhost",
    "8.8.8.8": "dns.google",
}


@pytest.mark.parametrize(
    ("ip", "expected"),
    [
        ("127.0.0.1", "localhost"),
        ("8.8.8.8", "dns.google"),
        ("192.168.200.200", None),  # not resolvable -> herror
        ("1", None),  # invalid address -> herror
        ("", None),
        (None, None),
    ],
)
def test_resolve(monkeypatch, ip, expected):
    def fake_gethostbyaddr(addr):
        assert addr, "_resolve must not look up empty addresses"
        if addr not in KNOWN_HOSTS:
            raise herror(f"unknown host {addr}")
        return (KNOWN_HOSTS[addr], [], [addr])

    monkeypatch.setattr(myip, "gethostbyaddr", fake_gethostbyaddr)
    assert myip._resolve(ip) == expected


def test_query_tr64():

    class MockFritzConnection:
        def call_action(self, service_name, action_name):
            return {service_name: action_name}

    fc = MockFritzConnection()

    # pylint: disable=protected-access
    result = common.query_action(fc, "WANIPConn1", "GetExternalIPAddress")
    assert result == {"WANIPConn1": "GetExternalIPAddress"}


class TestQueryErrors:
    """_query_tr64 must swallow connection-type errors."""

    @pytest.mark.parametrize(
        "error",
        [FritzServiceError("s"), FritzActionError("a"), FritzConnectionException("c"), requests.ConnectionError("n")],
    )
    def test_errors_return_empty(self, error):
        class Con:
            def call_action(self, *_):
                raise error

        assert common.query_action(Con(), "S", "GetA") == {}


class TestRun:
    """Tests for run()."""

    def test_run(self, capsys, monkeypatch, make_settings):
        class Con:
            def call_action(self, *_):
                return {"foo": "bar"}

        monkeypatch.setattr(myip.tr064, "get_connection", lambda settings: Con())
        monkeypatch.setattr(myip.tr064, "now_iso", lambda: "2026-01-01T00:00:00+01:00")

        settings = make_settings()
        assert myip.run(settings) == 0

        out = json.loads(capsys.readouterr().out)
        assert next(iter(out)) == "timestamp"
        assert out == {
            "timestamp": "2026-01-01T00:00:00+01:00",
            "external_ip": None,
            "external_ipv6": None,
            "external_ipv6_prefix": {"foo": "bar"},
            "dns": {"foo": "bar"},
            "dns_ipv6": {"foo": "bar"},
            "hostname": None,
            "hostname_ipv6": None,
        }
