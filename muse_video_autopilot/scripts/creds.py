"""Add an API key to a request without the script ever seeing the key.

On Muse: keys live in the Secure Vault as custom connectors (custom.ai33, custom.pexels,
custom.pixabay). Muse's helper `dynamic_credentials.add_surrogate_to_request` puts a
placeholder on the request and the runtime swaps the real key in on the way out, and
only to the connector's registered host.

Off Muse (local testing): the key comes from an environment variable instead
(AI33_API_KEY, PEXELS_API_KEY, PIXABAY_API_KEY).

INSTALL CHECK (SKILL.md, setup step): Muse opens dynamic_credentials.py, confirms the call
below matches its signature, and `selftest.py --live` proves it on each connector.
"""
import os
import sys
import urllib.parse
from pathlib import Path

MUSE_HELPER_DIR = Path("/opt/muse/skills/custom-connector-setup/bin")

# connector -> (hosts the key may go to, how the key is sent, local env var)
CONNECTORS = {
    "custom.ai33": (["api.ai33.pro"], ("header", "xi-api-key"), "AI33_API_KEY"),
    "custom.pexels": (["api.pexels.com"], ("header", "Authorization"), "PEXELS_API_KEY"),
    "custom.pixabay": (["pixabay.com"], ("query", "key"), "PIXABAY_API_KEY"),
}

_helper = None


def _muse_helper():
    global _helper
    if _helper is None:
        _helper = False
        if MUSE_HELPER_DIR.exists():
            sys.path.insert(0, str(MUSE_HELPER_DIR))
            try:
                import dynamic_credentials  # noqa: provided by the Muse runtime
                _helper = dynamic_credentials
            except Exception:
                _helper = False
    return _helper


def available(connector):
    """True if a key for this connector can be used here (Muse helper present, or local env var set)."""
    if connector not in CONNECTORS:
        return False
    return bool(_muse_helper()) or bool(os.environ.get(CONNECTORS[connector][2]))


def authorize(req, connector):
    from common import StepError
    if connector not in CONNECTORS:
        raise StepError("auth", f"unknown connector {connector}", retry=False)
    hosts, (where, name), env = CONNECTORS[connector]
    host = urllib.parse.urlsplit(req.full_url).hostname
    if host not in hosts:
        raise StepError("auth", f"refusing to send {connector} key to {host}", retry=False)

    helper = _muse_helper()
    if helper:
        try:
            if where == "query":   # key goes in the URL (Pixabay): the helper appends ?<param>=<surrogate>
                req.full_url = helper.url_with_surrogate_query_param(req.full_url, connector, allowed_hosts=hosts)
                return req
            r = helper.add_surrogate_to_request(req, connector, allowed_hosts=hosts)
            return r if r is not None else req
        except Exception as e:
            raise StepError("auth", f"Muse credential helper failed for {connector}: {e}. "
                                    f"Is the key saved in the Secure Vault as {connector}?", retry=False)

    key = os.environ.get(env)
    if not key:
        raise StepError("auth", f"no key for {connector}: save it in Muse's Secure Vault "
                                f"(or set {env} when testing locally)", retry=False)
    if where == "header":
        req.add_header(name, key)
    else:
        parts = urllib.parse.urlsplit(req.full_url)
        q = urllib.parse.parse_qsl(parts.query) + [(name, key)]
        req.full_url = urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(q)))
    return req
