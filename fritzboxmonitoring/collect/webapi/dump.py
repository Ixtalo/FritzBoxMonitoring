"""Acquire FritzBox information via its internal Web-API and store it as ZIP on disk.

For documentation purposes, get various FritzBox information data,
basically the JSON data from the FRITZ!OS backend component.
Supports FRITZ!OS 8.x (tested with FRITZ!OS 8.51 on a FRITZ!Box 7590).
"""

import hashlib
from importlib.metadata import version as _pkg_version
import io
import json
from pathlib import Path
import re
import time
from time import strftime
import xml.etree.ElementTree as ET
import zipfile

from fritzconnection.core.exceptions import FritzConnectionException
from loguru import logger
import requests

from fritzboxmonitoring.collect import tr064
from fritzboxmonitoring.collect.webapi.client import (
    check_fritzos_version,
    create_session,
    get_session_id,
    logout,
)
from fritzboxmonitoring.collect.webapi.masking import mask_text
from fritzboxmonitoring.core.settings import DEFAULT_TIMEOUT, Settings


def _fetch(session, method: str, url: str, failures: list, **kwargs):
    """Perform one HTTP request; on failure record it in `failures` and return None."""
    response = None
    kwargs.setdefault("timeout", DEFAULT_TIMEOUT)
    try:
        response = getattr(session, method.lower())(url, **kwargs)
        response.raise_for_status()
    except requests.RequestException as ex:
        resp = response if response is not None else getattr(ex, "response", None)
        status = getattr(resp, "status_code", None)
        logger.warning("Request failed: {} {} (status={}): {}", method, url, status, ex)
        failures.append({"url": url, "status_code": status, "error": str(ex)})
        return None
    return response


def store_data_zip(zipf: zipfile.ZipFile, entry_name: str, data: str):
    """Store data into an open ZIP file.

    Arguments:
        zipf: Open ZipFile
        entry_name: Name of the entry in the ZIP file
        data: Data to store (string)

    """
    logger.debug("Storing data ({} bytes) as '{}' ...", len(data), entry_name)
    zipf.writestr(entry_name, data)


def _fetch_generic(session, fb_url: str, elements: tuple, failures: list, timeout: float = DEFAULT_TIMEOUT) -> str:
    """Query generic/multi in one call; on failure query each element individually.

    Returns:
        JSON text to store as generic.json

    """
    combined_failures: list = []
    response = _fetch(
        session, "GET", f"{fb_url}/api/v0/generic/multi?ui={','.join(elements)}", combined_failures, timeout=timeout
    )
    if response is not None:
        return response.text
    logger.warning("Combined generic/multi call failed, falling back to individual element queries.")
    result = {}
    for element in elements:
        response = _fetch(session, "GET", f"{fb_url}/api/v0/generic/multi?ui={element}", failures, timeout=timeout)
        if response is None:
            continue
        try:
            result[element] = response.json()
        except ValueError:
            result[element] = response.text
    return json.dumps(result)


def _store_response(zipf: zipfile.ZipFile, name: str, response, mask: bool = True) -> None:
    """Store a response text into the ZIP if the request succeeded."""
    if response is not None:
        store_data_zip(zipf, f"{name}.json", mask_text(response.text, mask))


def _collect(
    session,
    fb_url: str,
    sid: str,
    zipf: zipfile.ZipFile,
    failures: list,
    flags: tuple,
    mask: bool = True,
    timeout: float = DEFAULT_TIMEOUT,
) -> None:
    """Query all enabled endpoints and store the results."""
    disable_data, disable_api, disable_generic = flags

    # Generic data, as one single query
    if not disable_generic:
        # Observed using the FritzBox Web UI
        elements = (
            "aura",
            "box",
            "boxusers",
            "budget",
            "connections",
            "cpu",
            "ddns",
            "dect",
            "dnscfg",
            "dnsserver",
            "emailnotify",
            "eth_ports",
            "forwardrules",
            "hybridcfg",
            "igdforwardrules",
            "inetstat",
            "interfaces",
            "ipv6",
            "ipv6firewall",
            "jasonii",
            "landevice",
            "mobiled",
            "myfritzdevice",
            "nexus",
            "nexusfon",
            "pcp",
            "plc",
            "power",
            "providerlist",
            "remoteman",
            "sip",
            "tam",
            "telcfg",
            "time",
            "tr064",
            "tr069",
            "trafficprio",
            "uimodlogic",
            "umts",
            "updatecheck",
            "updatecheck/state",
            "user",
            "userglobal",
            "vpn",
            "webdavclient",
            "webui",
            "wlan_light",
        )
        store_data_zip(
            zipf, "generic.json", mask_text(_fetch_generic(session, fb_url, elements, failures, timeout), mask)
        )

    # API endpoints
    # (Observed using the FritzBox Web UI)
    if not disable_api:
        api_endpoints = (
            "dino/boxnotifications",
            "dino/configflags",
            "dino/eventlog",
            "dino/misc/handsets",
            "dino/misc/updateStatus",
            "dino/misc/wanStatus",
            "dino/phonebook/books",
            "dino/phonebook/configuration",
            "dino/phonecalls",
            "dino/timermix/WLANTimer",
            "dino/webusb",
            "media",
            "monitor/online",
            ####### 'monitor/online/subnets',
            "smarthome/overview",
            "storage",
            "usb",
        )
        for endpoint in api_endpoints:
            response = _fetch(session, "GET", f"{fb_url}/api/v0/{endpoint}", failures, timeout=timeout)
            # make path safe for filesystem
            _store_response(zipf, re.sub(r"[^a-zA-Z0-9]", "_", endpoint), response, mask)

    # data.lua
    if not disable_data:
        # Common, catch-all data
        response = _fetch(session, "POST", f"{fb_url}/data.lua", failures, data={"sid": sid}, timeout=timeout)
        _store_response(zipf, "data", response, mask)

        # Specialized data pages from "data.lua"
        # (Observed using the FritzBox Web UI.)
        # curl -k 'https://fritz.box/data.lua' -X POST --data-raw "xhr=1&sid=$AVM_SID"
        data_pages = (
            # DSL
            "dslOv",
            "dslStat",
            "dslSpectrum",
            "dslGraph2",
            # Smart Home / HomeAutomation
            "sh_dev",
            "sh_control",
            # WLAN / WiFi
            "wSet",
            # DECT
            "dectMoni",
            "dectMoniEx",
            # Unclear
            "dpm",
        )
        for page in data_pages:
            response = _fetch(
                session, "POST", f"{fb_url}/data.lua", failures, data={"sid": sid, "page": page}, timeout=timeout
            )
            _store_response(zipf, re.sub(r"[^a-zA-Z0-9]", "_", page), response, mask)

        # switch WLAN/WiFi to last 24 hours
        # (otherwise the default is 1 minute)
        _fetch(
            session,
            "POST",
            f"{fb_url}/data.lua",
            failures,
            data={"sid": sid, "page": "chan", "xhrId": "setairtime", "slot": "3"},  # 24 h
            timeout=timeout,
        )
        # special call for WiFi environment scanning
        # this also includes "scanlist" and more complete data than just the call to "chan"
        response = _fetch(
            session,
            "POST",
            f"{fb_url}/data.lua",
            failures,
            data={"sid": sid, "page": "chan", "xhrId": "environment"},
            timeout=timeout,
        )
        _store_response(zipf, "chan_environment", response, mask)


def dump_fingerprint(zip_bytes: bytes) -> str:
    """Return a SHA-256 over all ZIP entries (name and content), excluding metadata.json."""
    digest = hashlib.sha256()
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zipf:
        for name in sorted(zipf.namelist()):
            if name == "metadata.json":
                continue
            content = zipf.read(name)
            digest.update(f"{len(name.encode())}:".encode() + name.encode())
            digest.update(f"{len(content)}:".encode() + content)
    return digest.hexdigest()


def latest_dump(output_path: Path) -> Path | None:
    """Return the newest dump ZIP in output_path (by timestamp in name), or None."""
    if not output_path.is_dir():
        return None
    dumps = sorted(output_path.glob("*_fritzbox-data.zip"), key=lambda p: p.name)
    return dumps[-1] if dumps else None


def _unchanged_since_latest(output_path: Path, zip_bytes: bytes) -> Path | None:
    """Return the latest dump if its fingerprint equals the new one, else None."""
    latest = latest_dump(output_path)
    if latest is None:
        return None
    try:
        if dump_fingerprint(latest.read_bytes()) == dump_fingerprint(zip_bytes):
            return latest
    except (zipfile.BadZipFile, OSError) as ex:
        logger.warning("Cannot compare with previous dump {}: {}", latest.name, ex)
    return None


def _collect_tr064(
    zipf: zipfile.ZipFile,
    settings: Settings,
    failures: list,
    mask: bool = True,
    with_devicelog: bool = False,
) -> tuple[bool, str | None]:
    """Collect TR-064 data as compact ``tr064.json`` inside ``zipf``; return ``(ok, firmware_version)``."""
    try:
        data = tr064.collect(settings, with_devicelog=with_devicelog, mask=mask)
    except (FritzConnectionException, requests.RequestException, OSError) as ex:
        logger.error("TR-064 collection failed: {}", ex)
        failures.append({"url": f"tr064://{settings.address}", "status_code": None, "error": str(ex)})
        return False, None
    store_data_zip(zipf, "tr064.json", tr064.to_compact_json(data))
    version = (data.get("DeviceInfo1") or {}).get("GetInfo", {}).get("NewSoftwareVersion")
    return True, version


def run(
    fb_url: str,
    username: str,
    password: str,
    output_path: Path,
    disable_data: bool = False,
    disable_api: bool = False,
    disable_generic: bool = False,
    mask: bool = True,
    session=None,
    always_write: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
    tr064_settings: Settings | None = None,
) -> int:
    """Run the program."""
    filepath_zip = output_path / f"{strftime('%Y-%m-%d_%H%M%S')}_fritzbox-data.zip"
    failures: list = []
    webapi_ok = False
    tr064_ok = False
    version_text: str | None = None

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zipf:
        sid = None
        try:
            if session is None:
                session = create_session()
            sid = get_session_id(fb_url, username, password, session=session, timeout=timeout)
            logger.debug("SID: {}", sid)
            session.headers.update({"AUTHORIZATION": f"AVM-SID {sid}"})

            # FritzOS version check
            response = session.get(f"{fb_url}/api/v0/dino/configflags", timeout=timeout)
            response.raise_for_status()
            version_text = response.json().get("CONFIG_VERSION")
            check_fritzos_version(version_text)

            _collect(session, fb_url, sid, zipf, failures, (disable_data, disable_api, disable_generic), mask, timeout)
            webapi_ok = True
        except (RuntimeError, requests.RequestException, ET.ParseError, ValueError) as ex:
            if tr064_settings is None:
                raise
            logger.error("Web-API dump failed, falling back to TR-064: {}", ex)
            failures.append({"url": fb_url, "status_code": None, "error": str(ex)})
        finally:
            if sid is not None:
                logout(fb_url, sid, session=session, timeout=timeout)

        if tr064_settings is not None:
            tr064_ok, tr064_version = _collect_tr064(
                zipf,
                tr064_settings,
                failures,
                mask=mask,
                with_devicelog="dino_eventlog.json" not in zipf.namelist(),
            )
            if version_text is None:
                version_text = tr064_version

        if webapi_ok or tr064_ok:
            # metadata is written last, so that it includes all failed endpoints
            metadata = {
                "timestamp": time.time(),
                "ctime": time.ctime(),
                "url": fb_url,
                "username": username,
                "program": {"name": "fbmon", "version": _pkg_version("fritzboxmonitoring")},
                "fritzbox": {"version": version_text},
                "failed_endpoints": failures,
            }
            store_data_zip(zipf, "metadata.json", json.dumps(metadata))

    if webapi_ok or tr064_ok:
        zip_bytes = buf.getvalue()
        previous = None if always_write else _unchanged_since_latest(output_path, zip_bytes)
        if previous is not None:
            logger.info("Dump unchanged since {}, not written", previous.name)
        else:
            output_path.mkdir(parents=True, exist_ok=True)
            filepath_zip.write_bytes(zip_bytes)
            logger.info("Output ZIP: {}", filepath_zip.resolve())
    if failures:
        logger.warning("{} request(s) failed, see metadata.json", len(failures))
    return 0 if webapi_ok and (tr064_settings is None or tr064_ok) else 1
