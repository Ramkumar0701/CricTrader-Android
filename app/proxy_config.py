"""Optional outbound proxy configuration for CricTrader network clients."""
import os


def proxy_server():
    """Return the configured HTTP(S) proxy URL, or an empty string."""
    return os.getenv("CRICTRADER_PROXY", "").strip()


def playwright_proxy():
    """Playwright launch option; None means use the normal direct connection."""
    server = proxy_server()
    return {"server": server} if server else None


def requests_proxies():
    """Requests-compatible proxy mapping for both HTTP and HTTPS."""
    server = proxy_server()
    return {"http": server, "https": server} if server else {}
