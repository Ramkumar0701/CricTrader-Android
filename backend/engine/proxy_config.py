"""Optional outbound proxy configuration for CricTrader network clients."""
import os
from urllib.parse import quote, unquote, urlsplit, urlunsplit


def proxy_server():
    """Return the configured HTTP(S) proxy URL, or an empty string."""
    return os.getenv("CRICTRADER_PROXY", "").strip()


def _split_proxy():
    raw = proxy_server()
    if not raw:
        return None
    normalized = raw if "://" in raw else f"http://{raw}"
    parsed = urlsplit(normalized)
    if not parsed.hostname:
        return {"server": raw, "username": "", "password": "", "scheme": "http", "netloc": ""}
    host = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
    netloc = f"{host}:{parsed.port}" if parsed.port else host
    server_url = urlunsplit((parsed.scheme, netloc, "", "", ""))
    username = (
        unquote(parsed.username)
        if parsed.username is not None
        else os.getenv("CRICTRADER_PROXY_USERNAME", "").strip()
    )
    password = (
        unquote(parsed.password)
        if parsed.password is not None
        else os.getenv("CRICTRADER_PROXY_PASSWORD", "").strip()
    )
    return {
        "server": server_url,
        "username": username,
        "password": password,
        "scheme": parsed.scheme,
        "netloc": netloc,
    }


def playwright_proxy():
    """Playwright launch option; None means use the normal direct connection.

    Playwright/Chromium requires proxy credentials in separate `username` and
    `password` fields rather than embedded in `server` (http://user:pass@host:port).
    """
    info = _split_proxy()
    if not info:
        return None
    option = {"server": info["server"]}
    if info["username"]:
        option["username"] = info["username"]
    if info["password"]:
        option["password"] = info["password"]
    bypass = os.getenv("CRICTRADER_PROXY_BYPASS", "").strip()
    if bypass:
        option["bypass"] = bypass
    return option


def requests_proxies():
    """Requests-compatible proxy mapping for both HTTP and HTTPS."""
    info = _split_proxy()
    if not info:
        return {}
    if info["netloc"] and (info["username"] or info["password"]):
        auth = f"{quote(info['username'], safe='')}:{quote(info['password'], safe='')}@"
        url = urlunsplit((info["scheme"], f"{auth}{info['netloc']}", "", "", ""))
    else:
        url = info["server"]
    return {"http": url, "https": url}
