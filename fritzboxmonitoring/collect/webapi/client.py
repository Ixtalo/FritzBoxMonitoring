"""FritzBox Web-API TLS session, authentication (PBKDF2/MD5), and version checks."""

import hashlib
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from loguru import logger
import requests
from requests import Session

from fritzboxmonitoring.core import settings as settings_mod
from fritzboxmonitoring.core.settings import DEFAULT_TIMEOUT


# Supported FRITZ!OS version (major must match, minor outside the range only warns)
SUPPORTED_MAJOR = 8
SUPPORTED_MINOR_MIN = 20
SUPPORTED_MINOR_MAX = 51
BLANK_SID = "0000000000000000"

# HTTPS/TLS verification
TLS_CERT_NAME = "fritz_box_certificate.pem"


def resolve_tls_cert(tls_cert: Path | None = None) -> Path:
    """Resolve the TLS certificate path (given path or <project root>/fritz_box_certificate.pem)."""
    if tls_cert:
        return settings_mod.resolve_project_path(Path(tls_cert))
    return settings_mod.PROJECT_ROOT / TLS_CERT_NAME


def check_tls_cert(cert: Path) -> Path:
    """Exit with a clear message if the certificate file does not exist."""
    if not cert.is_file():
        msg = f"TLS certificate not found: {cert} (set FB_TLS_CERT to override)"
        logger.error(msg)
        raise SystemExit(msg)
    return cert


def create_session(cert=None) -> Session:
    """Create the HTTP session (verify=certificate)."""
    session = Session()
    session.verify = str(cert if cert is not None else resolve_tls_cert())
    return session


def get_md5_hash(challenge, password):
    """Get MD5 hash for FritzBox login.

    Arguments:
        challenge: Challenge string from FritzBox
        password: FritzBox password
    returns:
        MD5 hash string

    """
    hash_me = (challenge + "-" + password).encode("UTF-16LE")
    hashed = hashlib.md5(hash_me).hexdigest()
    return challenge + "-" + hashed


def get_pbkdf2_hash(challenge: str, password: str) -> str:
    """Get PBKDF2 login response for FRITZ!OS (challenge version 2).

    The challenge has the form "2$<iter1>$<salt1>$<iter2>$<salt2>".

    Arguments:
        challenge: Challenge string from FritzBox
        password: FritzBox password
    returns:
        Response string "<salt2>$<hash2>"

    """
    parts = challenge.split("$")
    if len(parts) != 5 or parts[0] != "2":
        raise RuntimeError(f"Malformed PBKDF2 challenge: {challenge!r}")
    _, iter1, salt1, iter2, salt2 = parts
    hash1 = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt1), int(iter1))
    hash2 = hashlib.pbkdf2_hmac("sha256", hash1, bytes.fromhex(salt2), int(iter2))
    return f"{salt2}${hash2.hex()}"


def get_session_id(fb_url, username, password, session=None, timeout: float = DEFAULT_TIMEOUT):
    """FritzBox login and get session ID.

    Uses PBKDF2 if offered by the FritzBox, otherwise falls back to MD5.

    Arguments:
        fb_url: FritzBox URL
        username: FritzBox username
        password: FritzBox password
        session: HTTP session to use (created if None)
        timeout: HTTP timeout in seconds
    returns:
        session ID (SID)

    """
    if session is None:
        session = create_session()

    login_url = f"{fb_url}/login_sid.lua"
    response = session.get(login_url, params={"version": "2"}, timeout=timeout)
    tree = ET.fromstring(response.text)
    sid = tree.findtext("SID")
    if sid == BLANK_SID:
        challenge = tree.findtext("Challenge") or ""
        if challenge.startswith("2$"):
            login_response = get_pbkdf2_hash(challenge, password)
        else:
            login_response = get_md5_hash(challenge, password)
        ret = session.get(
            login_url,
            params={"version": "2", "username": username, "response": login_response},
            timeout=timeout,
        )
        tree = ET.fromstring(ret.text)
        sid = tree.findtext("SID")
        if sid == BLANK_SID:
            block_time = tree.findtext("BlockTime")
            raise RuntimeError(f"Could not login to FritzBox! (error getting SID, BlockTime={block_time}s)")
    return sid


def logout(fb_url: str, sid: str, session=None, timeout: float = DEFAULT_TIMEOUT) -> None:
    """Invalidate the session on the FritzBox. Errors are logged only."""
    try:
        if session is None:
            session = create_session()
        response = session.get(f"{fb_url}/login_sid.lua", params={"logout": "1", "sid": sid}, timeout=timeout)
        response.raise_for_status()
        logger.debug("Logged out.")
    except requests.RequestException as ex:
        logger.warning("Logout failed: {}", ex)


def check_fritzos_version(version_text: str) -> tuple[int, int]:
    """Check the FRITZ!OS version string (e.g. "8.51").

    Raises RuntimeError if malformed or major version is unsupported;
    logs a warning if the minor version is outside the tested range.
    """
    if not version_text or not isinstance(version_text, str):
        raise RuntimeError(f"Could not determine FRITZ!OS version! (got {version_text!r})")
    match = re.fullmatch(r"(\d+)\.(\d+)", version_text.strip())
    if not match:
        raise RuntimeError(f"Malformed FRITZ!OS version: {version_text!r}")
    major, minor = int(match.group(1)), int(match.group(2))
    logger.info("FRITZ!OS version: {}.{}", major, minor)
    if major != SUPPORTED_MAJOR:
        raise RuntimeError(f"Unsupported FRITZ!OS version! (is {version_text}, expected {SUPPORTED_MAJOR}.x)")
    if not SUPPORTED_MINOR_MIN <= minor <= SUPPORTED_MINOR_MAX:
        logger.warning(
            "Unsupported FRITZ!OS minor version {} (tested {}-{})! Unexpected results could happen!",
            minor,
            SUPPORTED_MINOR_MIN,
            SUPPORTED_MINOR_MAX,
        )
    return major, minor
