"""Unit tests for common helpers."""

from datetime import datetime

from loguru import logger
import pytest

from fritzboxmonitoring.collect import tr064 as common


class TestGetConnection:
    """Tests for get_connection."""

    @pytest.fixture
    def created(self, monkeypatch):
        kwargs = {}
        monkeypatch.setattr(common, "FritzConnection", lambda **kw: kwargs.update(kw) or "con")
        return kwargs

    def test_defaults(self, created, make_settings):
        settings = make_settings(address="fritz.box")
        assert common.get_connection(settings) == "con"
        assert created == {"address": "fritz.box", "user": "u", "password": "p", "use_tls": False, "timeout": 30.0}

    def test_options(self, created, make_settings):
        settings = make_settings(address="a", use_tls=True, timeout=5)
        common.get_connection(settings)
        assert created["use_tls"] is True
        assert created["timeout"] == 5.0

    def test_removed_helpers(self):
        for name in ("env_bool", "require_env", "setup_logging"):
            assert not hasattr(common, name)


def test_now_iso():
    value = common.now_iso()
    parsed = datetime.fromisoformat(value)
    assert parsed.tzinfo is not None
    assert "." not in value


class TestQueryAction:
    """Tests for query_action."""

    class Con:
        def __init__(self, result=None, exc=None):
            self.result, self.exc, self.calls = result, exc, []

        def call_action(self, service, action, **kwargs):
            self.calls.append((service, action, kwargs))
            if self.exc:
                raise self.exc
            return self.result

    def test_result_without_arguments(self):
        con = self.Con({"NewA": 1})
        assert common.query_action(con, "S", "GetA") == {"NewA": 1}
        assert con.calls == [("S", "GetA", {})]

    def test_arguments_passed(self):
        con = self.Con({})
        common.query_action(con, "S", "GetA", {"X": 0})
        assert con.calls == [("S", "GetA", {"arguments": {"X": 0}})]

    def test_mask_applied(self):
        con = self.Con({"k": "v"})
        assert common.query_action(con, "S", "GetA", mask=lambda d: {"m": 1}) == {"m": 1}

    @pytest.mark.parametrize(
        ("exc", "level"),
        [
            (common.FritzServiceError("x"), "ERROR"),
            (common.FritzActionError("x"), "ERROR"),
            (common.FritzConnectionException("x"), "ERROR"),
            (common.requests.ConnectionError("x"), "ERROR"),
        ],
    )
    def test_errors_return_empty(self, exc, level):
        assert common.query_action(self.Con(exc=exc), "S", "GetA") == {}

    def test_missing_level_parameter(self):
        msgs = []
        hid = logger.add(lambda m: msgs.append(m.record["level"].name))
        try:
            common.query_action(self.Con(exc=common.FritzServiceError("x")), "S", "GetA", missing_level="WARNING")
            common.query_action(self.Con(exc=common.FritzServiceError("x")), "S", "GetA")
        finally:
            logger.remove(hid)
        assert msgs == ["WARNING", "ERROR"]


class TestReadOnlyGuard:
    """query_action must refuse everything that is not a TR-064 getter."""

    class Con:
        def __init__(self):
            self.calls = []

        def call_action(self, *args, **kwargs):
            self.calls.append(args)
            return {}

    @pytest.mark.parametrize(
        "action",
        [
            "Reboot",
            "Reset",
            "FactoryReset",
            "SetEnable",
            "ForceTermination",
            "X_AVM-DE_DialNumber",
            "getInfo",
            "Getaway",
            "",
        ],
    )
    def test_blocked(self, action):
        con = self.Con()
        with pytest.raises(ValueError, match="read-only"):
            common.query_action(con, "S", action)
        assert con.calls == []

    @pytest.mark.parametrize("action", ["GetInfo", "X_AVM_DE_GetIPv6Prefix", "X_AVM-DE_GetDSLInfo", "X_GetDNSServers"])
    def test_allowed(self, action):
        assert common.is_read_only_action(action)
        assert common.query_action(self.Con(), "S", action) == {}


class TestUpnpErrorLogging:
    """Benign UPnP codes are logged at DEBUG, messages stay on one line."""

    class Con:
        def __init__(self, exc):
            self.exc = exc

        def call_action(self, service, action, **kwargs):
            raise self.exc

    @staticmethod
    def _log(exc):
        recs = []
        hid = logger.add(lambda m: recs.append((m.record["level"].name, m.record["message"])))
        try:
            common.query_action(TestUpnpErrorLogging.Con(exc), "S", "GetA", missing_level="WARNING")
        finally:
            logger.remove(hid)
        return recs

    @pytest.mark.parametrize("code", [401, 713, 714])
    @pytest.mark.parametrize("exc_cls", [common.FritzActionError, common.FritzConnectionException])
    def test_benign_codes_debug(self, code, exc_cls):
        recs = self._log(exc_cls(f"UPnPError: \nerrorCode: {code}\nerrorDescription: Some Text"))
        assert [lvl for lvl, _ in recs] == ["DEBUG"]

    def test_not_authorized_stays_warning(self):
        recs = self._log(
            common.FritzConnectionException("UPnPError: \nerrorCode: 606\nerrorDescription: Action Not Authorized")
        )
        assert [lvl for lvl, _ in recs] == ["WARNING"]

    def test_message_single_line(self):
        recs = self._log(
            common.FritzConnectionException("UPnPError: \nerrorCode: 606\nerrorDescription: Action Not Authorized")
        )
        assert "\n" not in recs[0][1]
        assert "errorCode: 606 errorDescription: Action Not Authorized" in recs[0][1]
