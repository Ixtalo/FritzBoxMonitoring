"""Print the external IP address and related data of the FritzBox as JSON to STDOUT."""

import json
from socket import gaierror, gethostbyaddr, herror

from loguru import logger

from fritzboxmonitoring.collect import tr064
from fritzboxmonitoring.core.settings import Settings


# dig @208.67.222.220 myip.opendns.com
# curl -s http://ifconfig.me/all


def _resolve(ip: str | None) -> str | None:
    """Reverse DNS lookup; None on empty IP or any failure."""
    if not ip or not ip.strip():
        return None
    try:
        # Return a triple (hostname, aliaslist, ipaddrlist)
        res = gethostbyaddr(ip)
    except (herror, gaierror, UnicodeError, OSError) as ex:
        logger.error("Could not resolve IP '{}': {}: {}", ip, type(ex), ex)
        return None
    return res[0] if res and res[0] else None


def run(settings: Settings) -> int:
    """Run the main job.

    :return: exit/return code (for the CLI)
    """
    data: dict = {"timestamp": tr064.now_iso()}

    con = tr064.get_connection(settings)
    # e.g. "{'NewExternalIPAddress': '198.51.100.42'}"
    data["external_ip"] = tr064.query_action(con, "WANIPConn1", "GetExternalIPAddress").get("NewExternalIPAddress")
    # e.g. "{'NewExternalIPv6Address': '2001:db8::1', 'NewPrefixLength': 64, ...}"
    data["external_ipv6"] = tr064.query_action(con, "WANIPConn1", "X_AVM_DE_GetExternalIPv6Address").get(
        "NewExternalIPv6Address"
    )
    # e.g. "{'NewIPv6Prefix': '2001:db8:4200::', 'NewPrefixLength': 56, ...}"
    data["external_ipv6_prefix"] = tr064.query_action(con, "WANIPConn1", "X_AVM_DE_GetIPv6Prefix")
    # e.g. "{'NewIPv4DNSServer1': '198.51.100.1', 'NewIPv4DNSServer2': '198.51.100.2'}"
    data["dns"] = tr064.query_action(con, "WANIPConn1", "X_AVM_DE_GetDNSServer")
    # e.g. "{'NewIPv6DNSServer1': '2001:db8::53', 'NewValidLifetime1': 14265, ...}"
    data["dns_ipv6"] = tr064.query_action(con, "WANIPConn1", "X_AVM_DE_GetIPv6DNSServer")

    # resolve IP to hostname
    data["hostname"] = _resolve(data["external_ip"])
    data["hostname_ipv6"] = _resolve(data["external_ipv6"])

    print(json.dumps(data, default=str))
    return 0
