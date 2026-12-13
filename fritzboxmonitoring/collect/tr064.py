"""TR-064 connection helpers and full read-only FritzBox query."""

from collections.abc import Callable, Iterator
import datetime
import functools
import json
import re
from typing import Any
from xml.etree.ElementTree import ParseError
from xml.parsers.expat import ExpatError

from fritzconnection import FritzConnection
from fritzconnection.core.exceptions import (
    FritzActionError,
    FritzConnectionException,
    FritzServiceError,
)
from loguru import logger
import requests
from xml_to_dict import XMLtoDict

from fritzboxmonitoring.core.settings import DEFAULT_TIMEOUT, Settings


def get_connection(settings: Settings) -> FritzConnection:
    """Create a FritzConnection from the settings."""
    return FritzConnection(
        address=settings.address,
        user=settings.user,
        password=settings.password.get_secret_value(),
        use_tls=settings.use_tls,
        timeout=settings.timeout,
    )


def now_iso() -> str:
    """Return the current local time as ISO-8601 string with UTC offset."""
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# TR-064 getters only; anything else (Reboot, Reset, Set*, Add*, Delete*, Dial*, ...) is refused.
_READ_ONLY_ACTION_RE = re.compile(r"(?:X_AVM[-_]DE_|X_)?Get[A-Z]\w*")


def is_read_only_action(action: str) -> bool:
    """Return True if the TR-064 action name is a getter (the FritzBox must never be modified)."""
    return _READ_ONLY_ACTION_RE.fullmatch(action) is not None


# FritzBox answers that merely mean "not available here": invalid action, array index invalid, no such entry
_BENIGN_UPNP_CODES = frozenset({401, 713, 714})
_UPNP_CODE_RE = re.compile(r"errorCode:\s*(\d+)")


def _describe_error(ex: Exception, level: str) -> tuple[str, str]:
    """Return ``(level, one-line message)``; benign UPnP codes are lowered to DEBUG."""
    msg = " ".join(str(ex).split())
    match = _UPNP_CODE_RE.search(msg)
    if match and int(match.group(1)) in _BENIGN_UPNP_CODES:
        level = "DEBUG"
    return level, msg


def query_action(
    con,
    service: str,
    action: str,
    arguments: dict | None = None,
    *,
    mask: Callable[[dict], dict] | None = None,
    missing_level: str = "ERROR",
) -> dict:
    """Call a TR-064 action; log and return an empty dict on any failure.

    :param con: FritzConnection.
    :param service: TR-064 service name.
    :param action: TR-064 action name.
    :param arguments: optional action arguments.
    :param mask: optional function applied to the result (e.g. secret masking).
    :param missing_level: log level for missing services/actions.
    :return: action result (masked) or an empty dict.
    :raises ValueError: if the action is not a read-only getter.
    """
    if not is_read_only_action(action):
        raise ValueError(f"Refusing non-read-only TR-064 action {service}.{action!r}")
    try:
        data = con.call_action(service, action, arguments=arguments) if arguments else con.call_action(service, action)
        return mask(data) if mask else data
    except (FritzServiceError, FritzActionError) as ex:
        level, msg = _describe_error(ex, missing_level)
        logger.log(level, "No TR64 data for {}.{}: {}", service, action, msg)
    except FritzConnectionException as ex:
        # error reported by the FritzBox itself (e.g. no such entry, not authorized), not a network problem
        level, msg = _describe_error(ex, missing_level)
        logger.log(level, "TR64 error for {}.{}: {}", service, action, msg)
    except requests.RequestException as ex:
        logger.error("Network error for {}.{}: {}", service, action, ex)
    return {}


# "...PSK" is secret, "NewMaxCharsPSK" etc. only describe the allowed format
_SECRET_KEY_PATTERN = re.compile(r"key\d*$|(?<!chars)psk$")
_SECRET_SUBSTRINGS = ("passphrase", "password", "passwd", "pwd", "preshared", "secret", "token", "username")


# Actions are discovered dynamically from the FritzBox (SCPD descriptions), see _discover_queries().
# Safety: only argument-less getters are ever called (is_read_only_action); the FritzBox must
# never be modified.
# Services whose getters expose credentials / config exports
_EXCLUDED_SERVICES = frozenset({"LANConfigSecurity1", "DeviceConfig1"})
_EXCLUDED_ACTIONS = frozenset(
    {
        "GetSecurityKeys",
        "GetDeviceLog",  # full log, DeviceInfo1.GetInfo is handled separately
        "X_AVM-DE_GetClientByClientId",  # needs an ID, the SCPD does not declare it
    }
)
# Single (service, action) pairs that are skipped on purpose
_EXCLUDED_SERVICE_ACTIONS = frozenset(
    {
        # NAS file links are not used; the FritzBox answers 606 "Action Not Authorized" for the
        # monitoring user, which only produced a WARNING on every run. Ignore it deliberately.
        ("X_AVM-DE_Filelinks1", "GetNumberOfFilelinkEntries"),
    }
)
# Queried separately (path -> downloaded list), a plain call would only return the path
_LIST_ACTIONS = frozenset(
    {
        ("Hosts1", "X_AVM-DE_GetHostListPath"),
        ("Hosts1", "X_AVM-DE_GetMeshListPath"),
    }
)
_WLAN_DEVICE_LIST_ACTION = "X_AVM-DE_GetWLANDeviceListPath"
_DEVICE_INFO = ("DeviceInfo1", "GetInfo")
# Read-only getters that need input arguments
EXTRA_ARGUMENTS: dict[tuple[str, str], dict] = {
    ("WANCommonInterfaceConfig1", "X_AVM-DE_GetOnlineMonitor"): {"NewSyncGroupIndex": 0},
}
_SID_RE = re.compile(r"(?i)\bsid=[0-9a-f]{16}")


def _is_queryable(service: str, action: str, action_obj) -> bool:
    """Return True if the action may be called generically (read-only getter without input arguments)."""
    if not is_read_only_action(action):
        return False
    if service in _EXCLUDED_SERVICES or action in _EXCLUDED_ACTIONS or (service, action) in _EXCLUDED_SERVICE_ACTIONS:
        return False
    if (service, action) in _LIST_ACTIONS or (service, action) == _DEVICE_INFO:
        return False
    if action == _WLAN_DEVICE_LIST_ACTION:
        return False
    if (service, action) in EXTRA_ARGUMENTS:
        return True
    return not any(arg.direction == "in" for arg in action_obj.arguments.values())


def _discover_queries(con) -> Iterator[tuple[str, str, dict | None]]:
    """Yield ``(service, action, arguments)`` for all generically queryable actions, sorted."""
    for service_name in sorted(con.services):
        actions = con.services[service_name].actions
        for action_name in sorted(actions):
            if _is_queryable(service_name, action_name, actions[action_name]):
                yield service_name, action_name, EXTRA_ARGUMENTS.get((service_name, action_name))


class _NoService:
    actions: dict = {}  # noqa: RUF012


_NO_SERVICE = _NoService()


def _is_secret_key(key: str) -> bool:
    """Return True if the value of the given TR-064 key must not be printed."""
    lowered = key.lower()
    if any(part in lowered for part in _SECRET_SUBSTRINGS):
        return True
    return _SECRET_KEY_PATTERN.search(lowered) is not None


def _mask_secrets(data: dict) -> dict:
    """Replace values of secret keys by ``<HIDDEN>`` and session IDs embedded in strings."""
    for key, value in data.items():
        if _is_secret_key(str(key)):
            data[key] = "<HIDDEN>"
        elif isinstance(value, str):
            data[key] = _SID_RE.sub("sid=<HIDDEN>", value)
    return data


_query_tr64 = functools.partial(query_action, mask=_mask_secrets, missing_level="WARNING")
# unmasked: list paths contain the session ID that is needed for the download
_query_raw = functools.partial(query_action, missing_level="WARNING")


def _redact_sid(url: str) -> str:
    """Hide session IDs in URLs (for logging)."""
    return _SID_RE.sub("sid=<HIDDEN>", url)


def _build_url(con, path: str) -> str:
    """Build an HTTP(S) URL for the given path on the FritzBox."""
    scheme = "https" if getattr(con, "use_tls", False) else "http"
    host = re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", "", str(con.address)).rstrip("/")
    return f"{scheme}://{host}:{con.port}{path}"


def xmltext_to_dict(text, root: str = "List") -> list:
    """Convert XML text (with <root><Item>... entries) to a list of dictionaries."""
    parser = XMLtoDict()
    xmlasdict = parser.parse(text)
    items = (xmlasdict.get(root) or {}).get("Item") or []
    if isinstance(items, dict):
        items = [items]
    return items


def _fetch_xml_list(con, service: str, action: str, path_key: str, root: str, what: str) -> list:
    """Resolve a list path via TR-064, download the XML and parse it; empty list on any failure."""
    path = _query_raw(con, service, action).get(path_key)
    if not path:
        return []
    url = _build_url(con, path)
    try:
        response = con.session.get(url, timeout=getattr(con, "timeout", DEFAULT_TIMEOUT))
        response.raise_for_status()
        return xmltext_to_dict(response.text, root=root)
    except requests.RequestException as ex:
        logger.error("Could not get {} from {}: {}", what, _redact_sid(url), _redact_sid(str(ex)))
    except (ParseError, ExpatError) as ex:
        logger.error("Could not parse {} XML: {}", what, str(ex))
    return []


def _get_host_list(con) -> list:
    """Retrieve the host (DHCP client) list; empty list on any failure."""
    return _fetch_xml_list(con, "Hosts1", "X_AVM-DE_GetHostListPath", "NewX_AVM-DE_HostListPath", "List", "host list")


def _get_wlan_device_list(con, service: str) -> list:
    """Retrieve the associated WLAN devices of a WLANConfiguration; empty list on any failure."""
    return _fetch_xml_list(
        con,
        service,
        "X_AVM-DE_GetWLANDeviceListPath",
        "NewX_AVM-DE_WLANDeviceListPath",
        "WLANDeviceList",
        f"WLAN device list ({service})",
    )


def _get_mesh_list(con) -> dict:
    """Retrieve the mesh topology (JSON); empty dict on any failure."""
    path = _query_raw(con, "Hosts1", "X_AVM-DE_GetMeshListPath").get("NewX_AVM-DE_MeshListPath")
    if not path:
        return {}
    url = _build_url(con, path)
    try:
        response = con.session.get(url, timeout=getattr(con, "timeout", DEFAULT_TIMEOUT))
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as ex:
        logger.error("Could not get mesh list from {}: {}", _redact_sid(url), _redact_sid(str(ex)))
        return {}
    except ValueError as ex:
        logger.error("Could not parse mesh list JSON: {}", str(ex))
        return {}
    return data if isinstance(data, dict) else {}


def _json_default(value):
    """JSON serializer for non-JSON types (datetime as ISO-8601)."""
    if isinstance(value, datetime.datetime):
        return value.isoformat()
    return str(value)


def _emit(service_name: str, action_name: str, value) -> None:
    print(f"{service_name}>{action_name}: {json.dumps(value, default=_json_default)}")


def _iter_results(con, with_devicelog: bool = False, mask: bool = True) -> Iterator[tuple[str, str, Any]]:
    """Yield ``(service, action, value)`` tuples for all TR-064 queries."""
    query = _query_tr64 if mask else functools.partial(query_action, missing_level="WARNING")
    logger.info("Discovering and querying TR-064 getters (this may take a while)")
    for service, action, arguments in _discover_queries(con):
        yield service, action, query(con, service, action, arguments)

    # DHCP clients (here called hosts) and associated WLAN devices
    services = con.services
    if "X_AVM-DE_GetHostListPath" in services.get("Hosts1", _NO_SERVICE).actions:
        yield "Hosts1", "X_AVM-DE_GetHostListPath", _get_host_list(con)
    if "X_AVM-DE_GetMeshListPath" in services.get("Hosts1", _NO_SERVICE).actions:
        yield "Hosts1", "X_AVM-DE_GetMeshListPath", _get_mesh_list(con)
    for service in sorted(services):
        if _WLAN_DEVICE_LIST_ACTION in services[service].actions:
            yield service, _WLAN_DEVICE_LIST_ACTION, _get_wlan_device_list(con, service)

    # DeviceInfo1.GetInfo includes (full!) DeviceLog
    if _DEVICE_INFO[1] in services.get(_DEVICE_INFO[0], _NO_SERVICE).actions:
        data = query(con, *_DEVICE_INFO)
        if not with_devicelog:
            data["NewDeviceLog"] = "<REMOVED>"
        yield *_DEVICE_INFO, data


def collect(settings: Settings, with_devicelog: bool = False, mask: bool = True) -> dict[str, dict[str, Any]]:
    """Query FritzBox information via TR-064 and return ``{service: {action: value}}``."""
    con = get_connection(settings)
    result: dict[str, dict[str, Any]] = {}
    for service, action, value in _iter_results(con, with_devicelog=with_devicelog, mask=mask):
        result.setdefault(service, {})[action] = value
    return result


def to_compact_json(data: dict[str, Any]) -> str:
    """Serialize TR-064 data as compact JSON (no extra whitespace, datetimes as ISO-8601)."""
    return json.dumps(data, default=_json_default, separators=(",", ":"))


def run(settings: Settings, with_devicelog: bool = False) -> int:
    """Run the main job.

    :return: exit/return code (for the CLI)
    """
    t_begin = datetime.datetime.now()
    print(f"timestamp: {now_iso()}")

    con = get_connection(settings)
    for service, action, value in _iter_results(con, with_devicelog=with_devicelog):
        _emit(service, action, value)

    t_duration = datetime.datetime.now() - t_begin
    print(f"duration: {t_duration.total_seconds()} sec")
    print("")
    return 0
