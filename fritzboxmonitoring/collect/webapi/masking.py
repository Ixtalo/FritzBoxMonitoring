"""Secret masking for FritzBox Web-API JSON payloads."""

import json
import re


MASK_PLACEHOLDER = "<HIDDEN>"
# Keys whose values must never be stored (credentials, account names, session ids,
# WireGuard configs that may embed private keys)
_SECRET_KEY_RE = re.compile(
    r"passphrase|password|passwd|pwd|preshared|secret|psk|token|username|accountname"
    r"|pin(?:code)?\d*$|key\d*$|^sid$|^wg_\w*config$",
    re.IGNORECASE,
)


def mask_secrets(obj):
    """Recursively mask values of secret-looking keys in parsed JSON."""
    if isinstance(obj, dict):
        # flags and empty values hold no secret; keep them so "set / not set" stays visible
        return {
            k: (
                MASK_PLACEHOLDER
                if isinstance(k, str)
                and _SECRET_KEY_RE.search(k)
                and v is not None
                and v != ""
                and not isinstance(v, bool)
                else mask_secrets(v)
            )
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [mask_secrets(v) for v in obj]
    return obj


def mask_text(text: str, mask: bool = True) -> str:
    """Mask secrets in JSON text; non-JSON text is returned unchanged."""
    if not mask:
        return text
    try:
        parsed = json.loads(text)
    except ValueError:
        return text
    return json.dumps(mask_secrets(parsed))
