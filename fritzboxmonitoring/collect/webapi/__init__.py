"""FritzBox Web-API client, secret masking, and ZIP dump."""

from fritzboxmonitoring.collect.webapi.client import (
    BLANK_SID,
    SUPPORTED_MAJOR,
    SUPPORTED_MINOR_MAX,
    SUPPORTED_MINOR_MIN,
    TLS_CERT_NAME,
    check_fritzos_version,
    check_tls_cert,
    create_session,
    get_md5_hash,
    get_pbkdf2_hash,
    get_session_id,
    logout,
    resolve_tls_cert,
)
from fritzboxmonitoring.collect.webapi.dump import (
    dump_fingerprint,
    latest_dump,
    run,
    store_data_zip,
)
from fritzboxmonitoring.collect.webapi.masking import (
    MASK_PLACEHOLDER,
    mask_secrets,
    mask_text,
)


__all__ = [
    "BLANK_SID",
    "MASK_PLACEHOLDER",
    "SUPPORTED_MAJOR",
    "SUPPORTED_MINOR_MAX",
    "SUPPORTED_MINOR_MIN",
    "TLS_CERT_NAME",
    "check_fritzos_version",
    "check_tls_cert",
    "create_session",
    "dump_fingerprint",
    "get_md5_hash",
    "get_pbkdf2_hash",
    "get_session_id",
    "latest_dump",
    "logout",
    "mask_secrets",
    "mask_text",
    "resolve_tls_cert",
    "run",
    "store_data_zip",
]
