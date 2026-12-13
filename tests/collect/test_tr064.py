"""Unit tests for tr064_info (no network access)."""

import datetime
import json
from typing import ClassVar

from fritzconnection.core.exceptions import (
    FritzActionError,
    FritzConnectionException,
    FritzServiceError,
)
import pytest
import requests

from fritzboxmonitoring.collect import tr064 as tr064_info


class FakeResponse:
    """Minimal fake for requests.Response."""

    def __init__(self, text="", json_data=None, json_error=False):
        self.text = text
        self._json = json_data
        self._json_error = json_error

    def raise_for_status(self):
        """Do nothing."""

    def json(self):
        """Return JSON data or raise."""
        if self._json_error:
            raise ValueError("invalid json")
        return self._json


class FakeSession:
    """Fake requests session."""

    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.urls = []
        self.kwargs = []

    def get(self, url, **kwargs):
        """Record the call and return/raise."""
        self.urls.append(url)
        self.kwargs.append(kwargs)
        if self.error:
            raise self.error
        return self.response


class FakeArgument:
    """Fake TR-064 argument."""

    def __init__(self, direction):
        self.direction = direction


class FakeAction:
    """Fake TR-064 action; ``args`` maps argument name to direction."""

    def __init__(self, args=None):
        self.arguments = {n: FakeArgument(d) for n, d in (args or {}).items()}


class FakeService:
    """Fake TR-064 service; ``actions`` maps action name to argument dict."""

    def __init__(self, actions):
        self.actions = {n: FakeAction(a) for n, a in actions.items()}


DEFAULT_SERVICES = {
    "LANHostConfigManagement1": {"GetInfo": {}},
    "WANPPPConnection1": {"GetInfo": {}},
    "Hosts1": {"X_AVM-DE_GetHostListPath": {}, "X_AVM-DE_GetMeshListPath": {}},
    "DeviceInfo1": {"GetInfo": {}, "GetDeviceLog": {}},
    **{f"WLANConfiguration{n}": {"GetStatistics": {}, "X_AVM-DE_GetWLANDeviceListPath": {}} for n in (1, 2, 3)},
}


def fake_services(spec=None):
    """Build a ``services`` mapping from ``{service: {action: {arg: direction}}}``."""
    return {n: FakeService(a) for n, a in (DEFAULT_SERVICES if spec is None else spec).items()}


class FakeConnection:
    """Fake FritzConnection."""

    def __init__(
        self, result=None, error=None, session=None, address="192.168.1.1", port=49000, use_tls=False, services=None
    ):
        self.services = fake_services(services)
        self.calls = []
        self.result = result if result is not None else {}
        self.error = error
        self.session = session
        self.address = address
        self.port = port
        self.use_tls = use_tls

    def call_action(self, service, action, arguments=None):
        """Return result or raise."""
        self.calls.append((service, action, arguments))
        if self.error:
            raise self.error
        return dict(self.result)


class TestQueryTr64:
    """Tests for _query_tr64."""

    def test_success(self):
        con = FakeConnection(result={"NewA": 1})
        assert tr064_info._query_tr64(con, "S", "GetA") == {"NewA": 1}

    def test_masks_secrets(self):
        con = FakeConnection(result={"NewPreSharedKey": "x", "NewA": 1})
        assert tr064_info._query_tr64(con, "S", "GetA") == {"NewPreSharedKey": "<HIDDEN>", "NewA": 1}

    @pytest.mark.parametrize(
        ("error", "level"),
        [
            (FritzServiceError("svc"), "WARNING"),
            (FritzActionError("act"), "WARNING"),
            (FritzConnectionException("conn"), "WARNING"),
            (requests.ConnectionError("net"), "ERROR"),
        ],
    )
    def test_errors_return_empty(self, error, level, caplog):
        con = FakeConnection(error=error)
        assert tr064_info._query_tr64(con, "S", "GetA") == {}
        assert caplog.records[-1].levelname == level


class TestSecrets:
    """Tests for secret masking."""

    @pytest.mark.parametrize(
        ("key", "expected"),
        [
            ("NewX_AVM-DE_Passphrase", True),
            ("NewPassword", True),
            ("NewPreSharedKey", True),
            ("NewSecret", True),
            ("NewUserName", True),
            ("NewUsername", True),
            ("NewConnectionRequestUsername", True),
            ("NewX_AVM-DE_Passwd", True),
            ("NewPwd", True),
            ("NewX_AVM-DE_PSK", True),
            ("NewX_AVM-DE_Token", True),
            ("NewPrivateKey", True),
            ("NewMaxCharsPSK", False),
            ("NewMinCharsPSK", False),
            ("NewAllowedCharsPSK", False),
            ("NewWEPKey0", True),
            ("NewWEPKey3", True),
            ("NewX_AVM-DE_SomethingKey", True),
            ("NewKeyIndex", False),
            ("NewWLANKeyIndex", False),
            ("NewX_AVM-DE_KeyType", False),
            ("NewSSID", False),
        ],
    )
    def test_is_secret_key(self, key, expected):
        assert tr064_info._is_secret_key(key) is expected

    def test_mask_secrets(self):
        data = {"NewPassword": "p", "NewSSID": "s", "NewWEPKey0": "k"}
        assert tr064_info._mask_secrets(data) == {
            "NewPassword": "<HIDDEN>",
            "NewSSID": "s",
            "NewWEPKey0": "<HIDDEN>",
        }


class TestBuildUrl:
    """Tests for _build_url."""

    @pytest.mark.parametrize(
        ("address", "use_tls", "expected"),
        [
            ("192.168.1.1", False, "http://192.168.1.1:49000/hostlist.xml"),
            ("fritz.box", False, "http://fritz.box:49000/hostlist.xml"),
            ("http://192.168.178.1", False, "http://192.168.178.1:49000/hostlist.xml"),
            ("https://192.168.178.1", False, "http://192.168.178.1:49000/hostlist.xml"),
            ("http://192.168.178.1", True, "https://192.168.178.1:49000/hostlist.xml"),
        ],
    )
    def test_build_url(self, address, use_tls, expected):
        con = FakeConnection(address=address, use_tls=use_tls)
        assert tr064_info._build_url(con, "/hostlist.xml") == expected

    def test_missing_use_tls_attribute(self):
        class Bare:
            address = "fritz.box"
            port = 49000

        assert tr064_info._build_url(Bare(), "/x") == "http://fritz.box:49000/x"


class TestXmlTextToDict:
    """Tests for xmltext_to_dict."""

    def test_multiple_items(self):
        text = "<List><Item><a>1</a></Item><Item><a>2</a></Item></List>"
        assert tr064_info.xmltext_to_dict(text) == [{"a": "1"}, {"a": "2"}]

    def test_single_item_wrapped(self):
        text = "<List><Item><a>1</a></Item></List>"
        assert tr064_info.xmltext_to_dict(text) == [{"a": "1"}]

    @pytest.mark.parametrize("text", ["<List></List>", "<Other/>", "<List><Item/></List>"])
    def test_empty(self, text):
        assert tr064_info.xmltext_to_dict(text) == []

    def test_custom_root(self):
        text = "<WLANDeviceList><Item><a>1</a></Item><Item><a>2</a></Item></WLANDeviceList>"
        assert tr064_info.xmltext_to_dict(text, root="WLANDeviceList") == [{"a": "1"}, {"a": "2"}]

    def test_custom_root_ignores_other_root(self):
        assert tr064_info.xmltext_to_dict("<List><Item><a>1</a></Item></List>", root="WLANDeviceList") == []


class TestHostList:
    """Tests for _get_host_list."""

    PATH: ClassVar[dict] = {"NewX_AVM-DE_HostListPath": "/hostlist.xml"}

    def test_success(self, monkeypatch):
        session = FakeSession(FakeResponse("<List><Item><a>1</a></Item></List>"))
        con = FakeConnection(result=self.PATH, session=session)
        assert tr064_info._get_host_list(con) == [{"a": "1"}]
        assert session.urls == ["http://192.168.1.1:49000/hostlist.xml"]
        assert "timeout" in session.kwargs[0]

    def test_missing_path(self):
        con = FakeConnection(error=FritzServiceError("x"), session=FakeSession())
        assert tr064_info._get_host_list(con) == []

    def test_network_error(self):
        con = FakeConnection(result=self.PATH, session=FakeSession(error=requests.Timeout("t")))
        assert tr064_info._get_host_list(con) == []

    def test_parse_error(self):
        con = FakeConnection(result=self.PATH, session=FakeSession(FakeResponse("<broken")))
        assert tr064_info._get_host_list(con) == []


class TestWlanDeviceList:
    """Tests for _get_wlan_device_list."""

    PATH: ClassVar[dict] = {"NewX_AVM-DE_WLANDeviceListPath": "/wlan1.xml"}
    XML = "<WLANDeviceList><Item><AssociatedDeviceMACAddress>AA</AssociatedDeviceMACAddress></Item></WLANDeviceList>"

    def test_success(self):
        session = FakeSession(FakeResponse(self.XML))
        con = FakeConnection(result=self.PATH, session=session)
        assert tr064_info._get_wlan_device_list(con, "WLANConfiguration1") == [{"AssociatedDeviceMACAddress": "AA"}]
        assert session.urls == ["http://192.168.1.1:49000/wlan1.xml"]
        assert "timeout" in session.kwargs[0]

    def test_missing_path(self):
        con = FakeConnection(error=FritzServiceError("x"), session=FakeSession())
        assert tr064_info._get_wlan_device_list(con, "WLANConfiguration1") == []

    def test_network_error(self, caplog):
        con = FakeConnection(result=self.PATH, session=FakeSession(error=requests.Timeout("t")))
        assert tr064_info._get_wlan_device_list(con, "WLANConfiguration1") == []
        assert caplog.records[-1].levelname == "ERROR"

    def test_parse_error(self):
        con = FakeConnection(result=self.PATH, session=FakeSession(FakeResponse("<broken")))
        assert tr064_info._get_wlan_device_list(con, "WLANConfiguration1") == []


class TestMeshList:
    """Tests for _get_mesh_list."""

    PATH: ClassVar[dict] = {"NewX_AVM-DE_MeshListPath": "/meshlist.json"}

    def test_success(self):
        session = FakeSession(FakeResponse(json_data={"nodes": []}))
        con = FakeConnection(result=self.PATH, session=session)
        assert tr064_info._get_mesh_list(con) == {"nodes": []}
        assert session.urls == ["http://192.168.1.1:49000/meshlist.json"]

    def test_missing_path(self):
        con = FakeConnection(error=FritzActionError("x"), session=FakeSession())
        assert tr064_info._get_mesh_list(con) == {}

    def test_network_error(self):
        con = FakeConnection(result=self.PATH, session=FakeSession(error=requests.ConnectionError()))
        assert tr064_info._get_mesh_list(con) == {}

    def test_invalid_json(self):
        con = FakeConnection(result=self.PATH, session=FakeSession(FakeResponse(json_error=True)))
        assert tr064_info._get_mesh_list(con) == {}

    def test_non_dict_json(self):
        con = FakeConnection(result=self.PATH, session=FakeSession(FakeResponse(json_data=[1])))
        assert tr064_info._get_mesh_list(con) == {}


class TestRun:
    """Tests for run() with a fake connection."""

    def test_run(self, monkeypatch, capsys, make_settings):
        con = FakeConnection(
            result={"NewTime": datetime.datetime(2026, 1, 1, 12, 0), "NewX_AVM-DE_HostListPath": "/h.xml"},
            session=FakeSession(FakeResponse("<List></List>", json_data={})),
        )
        monkeypatch.setattr(tr064_info, "get_connection", lambda settings: con)
        monkeypatch.setattr(tr064_info, "now_iso", lambda: "2026-02-03T04:05:06+01:00")
        assert tr064_info.run(make_settings()) == 0
        captured = capsys.readouterr()
        out = captured.out
        assert out.startswith("timestamp: 2026-02-03T04:05:06+01:00\n")
        assert "\nduration: " in out
        assert captured.err == ""
        assert "LANHostConfigManagement1>GetInfo" in out
        assert "WLANConfiguration3>GetStatistics" in out
        assert "WANPPPConnection1>GetInfo" in out
        for n in (1, 2, 3):
            assert f"WLANConfiguration{n}>X_AVM-DE_GetWLANDeviceListPath: []" in out
        assert out.index("Hosts1>X_AVM-DE_GetMeshListPath") < out.index(
            "WLANConfiguration1>X_AVM-DE_GetWLANDeviceListPath"
        )
        assert "2026-01-01T12:00:00" in out
        for line in out.splitlines():
            if ">" in line and ": " in line and not line.startswith(("duration", "timestamp")):
                json.loads(line.split(": ", 1)[1])


class TestCollect:
    """Tests for collect() and to_compact_json()."""

    def test_collect_returns_nested_dict(self, monkeypatch, make_settings):
        con = FakeConnection(
            result={
                "NewTime": datetime.datetime(2026, 1, 1, 12, 0),
                "NewPassword": "secret",
                "NewX_AVM-DE_HostListPath": "/h.xml",
                "NewX_AVM-DE_MeshListPath": "/m.json",
                "NewX_AVM-DE_WLANDeviceListPath": "/w.xml",
            },
            session=FakeSession(FakeResponse("<List><Item><a>1</a></Item></List>", json_data={"nodes": []})),
        )
        monkeypatch.setattr(tr064_info, "get_connection", lambda settings: con)
        data = tr064_info.collect(make_settings())
        assert data["LANHostConfigManagement1"]["GetInfo"]["NewPassword"] == "<HIDDEN>"
        assert data["Hosts1"]["X_AVM-DE_GetHostListPath"] == [{"a": "1"}]
        assert data["Hosts1"]["X_AVM-DE_GetMeshListPath"] == {"nodes": []}
        assert data["DeviceInfo1"]["GetInfo"]["NewDeviceLog"] == "<REMOVED>"
        for n in (1, 2, 3):
            assert f"WLANConfiguration{n}" in data
            assert "X_AVM-DE_GetWLANDeviceListPath" in data[f"WLANConfiguration{n}"]

    def test_collect_no_mask(self, monkeypatch, make_settings):
        con = FakeConnection(
            result={"NewPassword": "secret"}, session=FakeSession(FakeResponse("<List/>", json_data={}))
        )
        monkeypatch.setattr(tr064_info, "get_connection", lambda settings: con)
        data = tr064_info.collect(make_settings(), mask=False)
        assert data["WANPPPConnection1"]["GetInfo"]["NewPassword"] == "secret"

    def test_to_compact_json(self):
        raw = tr064_info.to_compact_json({"S": {"A": {"t": datetime.datetime(2026, 1, 1, 12, 0), "n": [1, 2]}}})
        assert ": " not in raw
        assert ", " not in raw
        assert json.loads(raw) == {"S": {"A": {"t": "2026-01-01T12:00:00", "n": [1, 2]}}}


class TestIsQueryable:
    """Tests for the read-only action filter."""

    @pytest.mark.parametrize(
        ("service", "action", "args", "expected"),
        [
            ("WANIPConn1", "GetStatusInfo", {}, True),
            ("WANIPConn1", "X_AVM_DE_GetIPv6Prefix", {}, True),
            ("WANCommonIFC1", "X_AVM-DE_GetDSLInfo", {}, True),
            ("WANPPPConnection1", "X_GetDNSServers", {}, True),
            ("WANIPConn1", "GetOut", {"NewOut": "out"}, True),
            ("WANIPConn1", "GetGenericPortMappingEntry", {"NewPortMappingIndex": "in"}, False),
            ("WANIPConn1", "ForceTermination", {}, False),
            ("DeviceConfig1", "Reboot", {}, False),
            ("DeviceConfig1", "FactoryReset", {}, False),
            ("DeviceConfig1", "X_AVM-DE_GetConfigFile", {}, False),
            ("WLANConfiguration1", "SetEnable", {}, False),
            ("WLANConfiguration1", "GetSecurityKeys", {}, False),
            ("LANConfigSecurity1", "GetInfo", {}, False),
            ("DeviceInfo1", "GetDeviceLog", {}, False),
            ("DeviceInfo1", "GetInfo", {}, False),
            ("Hosts1", "X_AVM-DE_GetHostListPath", {}, False),
            ("Hosts1", "X_AVM-DE_GetMeshListPath", {}, False),
            ("WLANConfiguration2", "X_AVM-DE_GetWLANDeviceListPath", {}, False),
            ("X_VoIP1", "X_AVM-DE_DialNumber", {}, False),
            ("S", "getinfo", {}, False),
            ("S", "Getaway", {}, False),
            ("X_AVM-DE_Filelinks1", "GetNumberOfFilelinkEntries", {}, False),
            ("X_AVM-DE_Filelinks1", "GetInfo", {}, True),
        ],
    )
    def test_is_queryable(self, service, action, args, expected):
        action_obj = FakeAction(args)
        assert tr064_info._is_queryable(service, action, action_obj) is expected


class TestDiscovery:
    """Tests for dynamic action discovery."""

    def test_discovers_services_and_actions(self):
        con = FakeConnection(
            services={"B1": {"GetInfo": {}, "SetX": {}}, "A1": {"GetStatistics": {}, "GetIdx": {"NewI": "in"}}}
        )
        assert list(tr064_info._discover_queries(con)) == [
            ("A1", "GetStatistics", None),
            ("B1", "GetInfo", None),
        ]

    def test_extra_arguments(self):
        con = FakeConnection(
            services={"WANCommonInterfaceConfig1": {"X_AVM-DE_GetOnlineMonitor": {"NewSyncGroupIndex": "in"}}}
        )
        assert list(tr064_info._discover_queries(con)) == [
            ("WANCommonInterfaceConfig1", "X_AVM-DE_GetOnlineMonitor", {"NewSyncGroupIndex": 0})
        ]

    def test_extra_arguments_still_read_only(self):
        for _service, action in tr064_info.EXTRA_ARGUMENTS:
            assert tr064_info.is_read_only_action(action)

    def test_never_calls_write_actions(self):
        spec = {
            "DeviceConfig1": {"Reboot": {}, "FactoryReset": {}, "X_AVM-DE_GetConfigFile": {}},
            "WANIPConn1": {"ForceTermination": {}, "RequestConnection": {}, "GetStatusInfo": {}},
            "WLANConfiguration1": {"SetEnable": {"NewEnable": "in"}, "GetSecurityKeys": {}},
        }
        con = FakeConnection(services=spec)
        list(tr064_info._iter_results(con))
        called = {(s, a) for s, a, _ in con.calls}
        assert called == {("WANIPConn1", "GetStatusInfo")}

    def test_uses_discovered_instances(self):
        con = FakeConnection(services={"WLANConfiguration4": {"GetInfo": {}, "X_AVM-DE_GetWLANDeviceListPath": {}}})
        results = [(s, a) for s, a, _ in tr064_info._iter_results(con)]
        assert ("WLANConfiguration4", "GetInfo") in results
        assert ("WLANConfiguration4", "X_AVM-DE_GetWLANDeviceListPath") in results

    def test_no_hardcoded_query_table(self):
        assert not hasattr(tr064_info, "QUERIES")


class TestSidScrub:
    """Session IDs embedded in returned URLs must not be kept."""

    def test_sid_in_url_masked(self):
        data = {"NewCallListURL": "http://fritz.box:49000/calllist.lua?sid=0123456789abcdef&max=999"}
        assert tr064_info._mask_secrets(data) == {
            "NewCallListURL": "http://fritz.box:49000/calllist.lua?sid=<HIDDEN>&max=999"
        }


class TestRegressions:
    """Issues seen on a real FritzBox."""

    def test_list_download_keeps_session_id(self):
        """The sid in the returned path is needed for the download and must not be masked."""
        path = {"NewX_AVM-DE_HostListPath": "/devicehostlist.lua?sid=0123456789abcdef"}
        session = FakeSession(FakeResponse("<List><Item><a>1</a></Item></List>"))
        con = FakeConnection(result=path, session=session)
        assert tr064_info._get_host_list(con) == [{"a": "1"}]
        assert session.urls == ["http://192.168.1.1:49000/devicehostlist.lua?sid=0123456789abcdef"]

    def test_mesh_download_keeps_session_id(self):
        path = {"NewX_AVM-DE_MeshListPath": "/meshlist.lua?sid=0123456789abcdef"}
        session = FakeSession(FakeResponse(json_data={"nodes": []}))
        con = FakeConnection(result=path, session=session)
        assert tr064_info._get_mesh_list(con) == {"nodes": []}
        assert session.urls == ["http://192.168.1.1:49000/meshlist.lua?sid=0123456789abcdef"]

    def test_session_id_not_logged(self):
        import requests as rq  # noqa: PLC0415

        path = {"NewX_AVM-DE_HostListPath": "/h.lua?sid=0123456789abcdef"}
        con = FakeConnection(
            result=path,
            session=FakeSession(error=rq.ConnectionError("404 for url: http://x/h.lua?sid=0123456789abcdef")),
        )
        msgs = []
        hid = tr064_info.logger.add(lambda m: msgs.append(str(m)))
        try:
            tr064_info._get_host_list(con)
        finally:
            tr064_info.logger.remove(hid)
        assert msgs
        assert not any("0123456789abcdef" in m for m in msgs)

    def test_by_id_getter_not_queried(self):
        action = FakeAction()
        assert tr064_info._is_queryable("X_VoIP1", "X_AVM-DE_GetClientByClientId", action) is False

    def test_upnp_errors_are_warnings(self):
        msgs = []
        hid = tr064_info.logger.add(lambda m: msgs.append(m.record["level"].name))
        try:
            tr064_info._query_tr64(FakeConnection(error=FritzConnectionException("714")), "S", "GetA")
        finally:
            tr064_info.logger.remove(hid)
        assert msgs == ["WARNING"]
