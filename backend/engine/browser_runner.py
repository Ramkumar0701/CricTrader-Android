"""Visible ProTrader247 browser workflow for scheduled BACK entry and LAY exit."""
import os
import re, time, traceback, argparse, json
from collections import Counter
from pathlib import Path
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright
from engine.match_names import split_fixture_teams, normalize_team, fixture_tokens, row_matches_fixture
from engine.database import update_trade_progress, get_trade_progress, get_selected
from engine.paths import get_data_dir
from engine.proxy_config import playwright_proxy, requests_proxies

BASE = Path(__file__).resolve().parents[1]
load_dotenv(BASE / ".env")
LOG = get_data_dir() / "browser_login.log"


def _safe_debug_name(value):
    """Return a filesystem-safe short label for a debug-session directory."""
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "match")).strip("._-")
    return (value or "match")[:64]


def _start_debug_capture(page, match_name):
    """Capture privacy-conscious browser/network diagnostics for one match.

    Captures request lifecycle events and CORS preflight metadata without
    recording request/response bodies, cookies, authorization values, or form
    contents. A separate JSONL file makes OPTIONS vs POST behavior explicit.
    """
    from datetime import datetime
    from urllib.parse import urlsplit
    import platform
    debug_root = get_data_dir() / "debug_sessions"
    debug_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir = debug_root / f"{stamp}_{_safe_debug_name(match_name)}"
    session_dir.mkdir(parents=True, exist_ok=True)
    event_file = session_dir / "browser_debug.log"
    network_file = session_dir / "network_events.jsonl"

    def record(message):
        line = time.strftime("%Y-%m-%d %H:%M:%S") + " | " + str(message)
        try:
            with event_file.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except Exception:
            pass
        log(f"DEBUG | {message}")

    def network_event(event):
        try:
            with network_file.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
        except Exception as exc:
            record(f"NETWORK DIAGNOSTIC WRITE FAILED: {type(exc).__name__}")

    def safe_url(raw_url):
        try:
            parsed = urlsplit(raw_url)
            return f"{parsed.scheme}://{parsed.netloc}{parsed.path[:240]}"
        except Exception:
            return "<unavailable-url>"

    safe_request_headers = {
        "origin", "referer", "accept", "content-type", "access-control-request-method",
        "access-control-request-headers", "sec-fetch-mode", "sec-fetch-site", "sec-fetch-dest",
        "user-agent", "tenant-id", "x-sourcetype", "x-timezone"
    }
    safe_response_headers = {
        "access-control-allow-origin", "access-control-allow-methods",
        "access-control-allow-headers", "access-control-allow-credentials",
        "access-control-max-age", "vary", "content-type", "content-length",
        "server", "via", "x-cache", "x-amz-cf-pop", "x-amz-cf-id", "cf-ray",
        "x-content-type-options"
    }

    def selected_headers(headers, allowed):
        clean = {}
        try:
            for key, value in (headers or {}).items():
                key_l = str(key).lower()
                if key_l in allowed:
                    clean[key_l] = str(value)[:500]
        except Exception:
            pass
        return clean

    def is_relevant(raw_url):
        try:
            host = (urlsplit(raw_url).hostname or "").lower()
            return host == "api.iceexchange.com" or host.endswith("iceexchange.com")
        except Exception:
            return False

    def on_console(message):
        try:
            if message.type in ("error", "warning"):
                record(f"CONSOLE {message.type.upper()}: {message.text[:1000]}")
        except Exception:
            pass

    def on_page_error(error):
        record(f"PAGE ERROR: {type(error).__name__}: {str(error)[:1500]}")

    def on_request(request):
        try:
            if not is_relevant(request.url):
                return
            method = request.method.upper()
            event = {
                "event": "request", "time": time.time(), "method": method,
                "url": safe_url(request.url), "resource_type": request.resource_type,
                "is_navigation": bool(request.is_navigation_request()),
                "request_headers": selected_headers(request.headers, safe_request_headers),
                "redirected_from": safe_url(request.redirected_from.url) if request.redirected_from else None,
            }
            network_event(event)
            record(f"API REQUEST: {method} {safe_url(request.url)} resource={request.resource_type}")
            if method == "OPTIONS":
                record("CORS PREFLIGHT REQUEST: " + json.dumps(event["request_headers"], ensure_ascii=False))
        except Exception as exc:
            record(f"API REQUEST CAPTURE ERROR: {type(exc).__name__}: {str(exc)[:250]}")

    def on_response(response):
        try:
            if not is_relevant(response.url):
                return
            req = response.request
            try:
                headers = response.all_headers()
            except Exception:
                headers = response.headers
            event = {
                "event": "response", "time": time.time(), "method": req.method.upper(),
                "url": safe_url(response.url), "status": response.status,
                "status_text": response.status_text[:100],
                "response_headers": selected_headers(headers, safe_response_headers),
                "from_service_worker": bool(response.from_service_worker),
            }
            network_event(event)
            record(f"API RESPONSE: {req.method.upper()} {safe_url(response.url)} status={response.status}")
            if req.method.upper() == "OPTIONS":
                record("CORS PREFLIGHT RESPONSE: " + json.dumps(event["response_headers"], ensure_ascii=False))
        except Exception as exc:
            record(f"API RESPONSE CAPTURE ERROR: {type(exc).__name__}: {str(exc)[:250]}")

    def on_request_failed(request):
        try:
            if not is_relevant(request.url):
                failure = request.failure or "unknown"
                network_event({
                    "event": "external_requestfailed", "time": time.time(),
                    "method": request.method.upper(), "url": safe_url(request.url),
                    "failure": str(failure)[:500], "resource_type": request.resource_type,
                })
                record(f"EXTERNAL REQUEST FAILED: {request.method.upper()} {safe_url(request.url)} failure={str(failure)[:300]}")
                return
            failure = request.failure or "unknown"
            event = {
                "event": "requestfailed", "time": time.time(),
                "method": request.method.upper(), "url": safe_url(request.url),
                "failure": str(failure)[:500], "resource_type": request.resource_type,
                "request_headers": selected_headers(request.headers, safe_request_headers),
            }
            network_event(event)
            record(f"API REQUEST FAILED: {request.method.upper()} {safe_url(request.url)} failure={str(failure)[:500]}")
            if request.method.upper() == "OPTIONS":
                record("CORS PREFLIGHT FAILED — browser did not receive a usable OPTIONS response")
        except Exception as exc:
            record(f"API REQUEST FAILURE CAPTURE ERROR: {type(exc).__name__}: {str(exc)[:250]}")

    def on_request_finished(request):
        try:
            if is_relevant(request.url):
                network_event({
                    "event": "requestfinished", "time": time.time(),
                    "method": request.method.upper(), "url": safe_url(request.url),
                    "resource_type": request.resource_type,
                })
        except Exception:
            pass

    page.on("console", on_console)
    page.on("pageerror", on_page_error)
    page.on("request", on_request)
    page.on("response", on_response)
    page.on("requestfailed", on_request_failed)
    page.on("requestfinished", on_request_finished)

    try:
        browser = page.context.browser
        env = {
            "captured_at": datetime.now().astimezone().isoformat(),
            "match": str(match_name),
            "page_url_at_capture": safe_url(page.url) if page.url else None,
            "browser_name": "chromium",
            "browser_version": browser.version if browser else None,
            "headless_configured": _headless_mode(),
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "viewport": page.viewport_size,
            "process_timezone": time.tzname,
            "process_timezone_offset_seconds": -time.timezone,
            "proxy_environment_present": any(os.getenv(k) for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")),
            "proxy_values_logged": False,
            "credential_values_logged": False,
            "request_response_bodies_captured": False,
            "deployment_metadata": {
                "northflank_deployment_sha_present": bool(os.getenv("NF_DEPLOYMENT_SHA")),
                "northflank_deployment_branch": os.getenv("NF_DEPLOYMENT_BRANCH", "")[:80],
                "northflank_deployment_repo_present": bool(os.getenv("NF_DEPLOYMENT_REPO")),
            },
            "runtime_variable_presence_only": {
                key: bool(os.getenv(key)) for key in (
                    "PROTRADER_USERNAME", "PROTRADER_PASSWORD", "PROTRADER_LOGIN_URL",
                    "PROTRADER_BASE_URL", "CRICTRADER_HEADLESS", "CRICTRADER_DATA_DIR",
                    "REFRESH_SECONDS", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"
                )
            },
        }
        try:
            env["browser_runtime"] = page.evaluate("""() => ({
                user_agent: navigator.userAgent,
                language: navigator.language,
                languages: navigator.languages,
                platform: navigator.platform,
                timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
                timezone_offset_minutes: new Date().getTimezoneOffset(),
                online: navigator.onLine,
                cookie_enabled: navigator.cookieEnabled,
                webdriver: navigator.webdriver,
                screen: {width: screen.width, height: screen.height, colorDepth: screen.colorDepth},
                viewport: {width: innerWidth, height: innerHeight},
            })""")
        except Exception as browser_exc:
            env["browser_runtime_error"] = f"{type(browser_exc).__name__}: {str(browser_exc)[:180]}"
        (session_dir / "environment.json").write_text(json.dumps(env, indent=2, ensure_ascii=False), encoding="utf-8")
        storage = {"data_dir": str(get_data_dir()), "session_dir": str(session_dir),
                   "data_dir_exists": get_data_dir().exists(), "data_dir_writable": False,
                   "free_bytes": None, "total_bytes": None}
        try:
            probe_file = session_dir / ".write_test"
            probe_file.write_text("ok", encoding="utf-8")
            probe_file.unlink(missing_ok=True)
            storage["data_dir_writable"] = True
            import shutil
            disk = shutil.disk_usage(str(get_data_dir()))
            storage["free_bytes"] = disk.free
            storage["total_bytes"] = disk.total
        except Exception as storage_exc:
            storage["write_error"] = f"{type(storage_exc).__name__}: {str(storage_exc)[:250]}"
        (session_dir / "storage_diagnostics.json").write_text(json.dumps(storage, indent=2), encoding="utf-8")
    except Exception as exc:
        record(f"ENVIRONMENT SNAPSHOT FAILED: {type(exc).__name__}: {str(exc)[:250]}")

    # Independent server-side DNS/TCP/TLS/HTTP checks. These do not send login
    # credentials and never call the authentication POST endpoint.
    def run_connectivity_probe():
        import socket, ssl
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError, URLError
        from datetime import datetime as _dt
        host = "api.iceexchange.com"
        probe = {"captured_at": _dt.now().astimezone().isoformat(), "host": host,
                 "credentials_sent": False, "auth_post_sent": False, "checks": []}
        try:
            addresses = sorted({item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})
            probe["dns"] = {"ok": True, "addresses": addresses}
        except Exception as exc:
            probe["dns"] = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:300]}"}
            addresses = []
        try:
            started = time.monotonic()
            with socket.create_connection((host, 443), timeout=7) as raw:
                with ssl.create_default_context().wrap_socket(raw, server_hostname=host) as tls:
                    cert = tls.getpeercert() or {}
                    probe["tls"] = {"ok": True, "seconds": round(time.monotonic()-started, 3),
                                    "version": tls.version(), "cipher": (tls.cipher() or [None])[0],
                                    "certificate_subject": str(cert.get("subject", ""))[:300],
                                    "certificate_expiry": cert.get("notAfter")}
        except Exception as exc:
            probe["tls"] = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:300]}"}
        checks = [
            ("OPTIONS", "https://api.iceexchange.com/api/auth/signin", {
                "Origin": "https://protrader247.com",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,tenant-id,x-sourcetype,x-timezone",
            }),
            ("GET", "https://api.iceexchange.com/exchange/v2/dashboard/getSiteProfile", {
                "Origin": "https://protrader247.com", "Referer": "https://protrader247.com/",
                "Accept": "application/json, text/plain, */*", "tenant-id": "20230897",
            }),
            ("GET", "https://api.iceexchange.com/exchange/v1/dashboard/getSignUpMaster", {
                "Origin": "https://protrader247.com", "Referer": "https://protrader247.com/",
                "Accept": "application/json, text/plain, */*", "tenant-id": "20230897",
            }),
        ]
        allow = {"access-control-allow-origin", "access-control-allow-methods",
                 "access-control-allow-headers", "access-control-allow-credentials",
                 "access-control-max-age", "vary", "content-type", "server", "via",
                 "x-cache", "x-amz-cf-pop", "cf-ray"}
        for method, url, headers in checks:
            item = {"method": method, "url": safe_url(url)}
            try:
                req = Request(url, headers=headers, method=method)
                started = time.monotonic()
                try:
                    with urlopen(req, timeout=8) as response:
                        item.update({"status": response.status, "seconds": round(time.monotonic()-started, 3),
                                     "headers": {k.lower(): str(v)[:500] for k,v in response.headers.items() if k.lower() in allow}})
                except HTTPError as response:
                    item.update({"status": response.code, "seconds": round(time.monotonic()-started, 3),
                                 "headers": {k.lower(): str(v)[:500] for k,v in response.headers.items() if k.lower() in allow}})
                item["transport_ok"] = True
            except Exception as exc:
                item.update({"transport_ok": False, "error": f"{type(exc).__name__}: {str(exc)[:350]}"})
            probe["checks"].append(item)
        (session_dir / "connectivity_probe.json").write_text(json.dumps(probe, indent=2, ensure_ascii=False), encoding="utf-8")
        record("SERVER CONNECTIVITY PROBE SAVED: DNS/TCP/TLS + OPTIONS and safe GET checks; no credentials or auth POST sent")

    record(f"DEBUG SESSION STARTED for {match_name}")
    record("NETWORK CAPTURE ENABLED: browser request/response/OPTIONS lifecycle; selected safe headers only; no bodies/secrets")
    try:
        run_connectivity_probe()
    except Exception as probe_exc:
        record(f"SERVER CONNECTIVITY PROBE FAILED: {type(probe_exc).__name__}: {str(probe_exc)[:300]}")
    return session_dir, record


def _save_debug_screenshot(page, session_dir, label, record):
    """Save a screenshot while masking form fields that may contain credentials."""
    try:
        if not page or page.is_closed():
            return
        masks = page.locator(
            "input, textarea, [contenteditable='true']"
        )
        target = session_dir / f"{_safe_debug_name(label)}.png"
        page.screenshot(
            path=str(target),
            full_page=True,
            animations="disabled",
            timeout=15000,
            mask=[masks],
            mask_color="#333333",
        )
        record(f"SCREENSHOT SAVED: {target.name}")
    except Exception as exc:
        record(f"SCREENSHOT FAILED ({label}): {type(exc).__name__}: {str(exc)[:500]}")


def _headless_mode():
    # Docker/Northflank containers have no X server. Force headless there even
    # if a mounted .env file contains CRICTRADER_HEADLESS=0. Keep local
    # Windows run.bat behavior visible unless the user explicitly opts in.
    if Path("/.dockerenv").exists():
        return True
    return os.getenv("CRICTRADER_HEADLESS", "0").strip().lower() in {"1", "true", "yes", "on"}

def progress(match_key, event, details=None):
    """Persist lifecycle milestones and email confirmed trade completion events."""
    if not match_key:
        return
    try:
        update_trade_progress(match_key, event, details or {})
    except Exception as exc:
        log(f"TRADE PROGRESS PERSIST ERROR — {event}: {type(exc).__name__}: {exc}")
        return
    if event in ("exit_taken", "match_completed"):
        try:
            from engine.reporting import send_event_report
            report_details = dict(details or {})
            report_details["match_key"] = match_key
            match_label = match_key
            try:
                for selected_match in get_selected():
                    if selected_match.get("match_key") == match_key:
                        match_label = selected_match.get("teams") or match_key
                        break
            except Exception:
                pass
            send_event_report(
                event="Trade exited successfully" if event == "exit_taken" else "Match completed",
                match_name=match_label,
                details=report_details,
                severity="SUCCESS" if event == "exit_taken" else "INFO",
            )
            log(f"EMAIL REPORT SENT — event={event}; match_key={match_key}")
        except Exception as exc:
            log(f"EMAIL REPORT FAILED — event={event}; {type(exc).__name__}: {exc}")

def log(message):
    """Write diagnostics to stdout only.

    On Windows the launcher redirects stdout/stderr to browser_login.log and
    keeps that file open. Re-opening the same file here can raise
    PermissionError [Errno 13] because of Windows file-sharing semantics.
    The CMD wrapper is the single owner of the log file; the dashboard reads it.
    """
    line = time.strftime("%Y-%m-%d %H:%M:%S") + " | " + str(message)
    try:
        print(line, flush=True)
    except Exception:
        # Diagnostics must never prevent the browser workflow from starting.
        pass

def first_visible(page, selectors):
    for selector in selectors:
        loc = page.locator(selector)
        try: count = min(loc.count(), 12)
        except Exception: continue
        for i in range(count):
            item = loc.nth(i)
            try:
                if item.is_visible() and item.is_enabled(): return item
            except Exception: pass
    return None

def dismiss_popups(page):
    """Dismiss visible announcement/bonus overlays without closing login forms."""
    # Prefer site-specific close controls first.
    selectors = [
        # Current ProTrader announcement markup shown in DevTools:
        # .modal-dialog > .modal-content > .modal-header > button.closeBTN
        ".modal-dialog button.closeBTN[aria-label='Close']",
        ".modal-dialog button.closeBTN",
        ".modal-dialog button[aria-label='Close']",
        ".modal-dialog .closeBTN",
        # Older site versions:
        "app-announcement-model button.closeBTN",
        "#bonusEnableTheme button.closeBTN",
        "app-announcement-model button[aria-label='Close']",
        "#bonusEnableTheme button[aria-label='Close']",
    ]
    for selector in selectors:
        try:
            loc = page.locator(selector)
            for i in range(min(loc.count(), 8)):
                item = loc.nth(i)
                if not (item.is_visible() and item.is_enabled()):
                    continue
                modal = item.locator("xpath=ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' modal-dialog ')][1]")
                # Never close the Welcome Back credential modal.
                if modal.count() and modal.locator("input[type='password'], input#username, input[autocomplete='username']").count():
                    continue
                item.click(timeout=2500)
                page.wait_for_timeout(500)
                if modal.count() and modal.is_visible():
                    log(f"Popup close button clicked but modal remains visible ({selector})")
                    continue
                log(f"POPUP CLOSED using {selector}")
                return True
        except Exception as exc:
            log(f"Site popup close attempt skipped ({selector}): {type(exc).__name__}: {exc}")

    # Generic fallback: only inspect visible modal/dialog containers that are
    # NOT the Welcome Back login dialog and contain no credential fields.
    containers = page.locator(".modal-dialog, .modal.show, .modal[style*='display: block'], [role='dialog'], .modal-content, app-announcement-model, #bonusEnableTheme")
    try:
        count = min(containers.count(), 20)
    except Exception:
        count = 0
    for i in range(count):
        box = containers.nth(i)
        try:
            if not box.is_visible():
                continue
            if box.locator("input[type='password'], input#username, input[autocomplete='username']").count():
                continue
            close_selectors = [
                "button.close", ".closeBTN", "button[aria-label='Close']",
                "[data-dismiss='modal']", "button:has-text('Close')",
                "button:has-text('Got it')", "button:has-text('OK')",
                "button:has-text('Skip')", "button:has-text('Maybe later')",
            ]
            closed = False
            for selector in close_selectors:
                buttons = box.locator(selector)
                for j in range(min(buttons.count(), 4)):
                    button = buttons.nth(j)
                    if button.is_visible() and button.is_enabled():
                        button.click(timeout=1500)
                        page.wait_for_timeout(300)
                        log(f"Closed popup/dialog with fallback selector {selector}")
                        closed = True
                        break
                if closed:
                    return True
        except Exception as exc:
            log(f"Generic popup scan item {i} failed: {type(exc).__name__}: {exc}")
    # Fast fallback: inspect only known dialog/overlay roots. Avoid scanning
    # hundreds of arbitrary DOM nodes; that delayed the selected-match workflow.
    try:
        overlays = page.locator("[role='dialog'], .modal.show, .modal-dialog, app-announcement-model, #bonusEnableTheme, [class*='announcement' i], [class*='promotion' i], [class*='popup' i]")
        for i in range(min(overlays.count(), 30)):
            box = overlays.nth(i)
            try:
                if not box.is_visible():
                    continue
                if box.locator("input[type='password'], input#username, input[autocomplete='username']").count():
                    continue
                close = box.locator(".closeBTN, button.close, button[aria-label*='close' i], [data-dismiss='modal'], .close, button:has-text('Close'), button:has-text('Got it'), button:has-text('OK'), button:has-text('Skip'), button:has-text('Maybe later')")
                for j in range(min(close.count(), 4)):
                    btn = close.nth(j)
                    if btn.is_visible() and btn.is_enabled():
                        btn.click(timeout=1200)
                        page.wait_for_timeout(250)
                        if not box.is_visible():
                            log("POPUP CLOSED using bounded overlay fallback")
                            return True
            except Exception:
                continue
    except Exception as exc:
        log(f"Bounded popup scan failed: {type(exc).__name__}: {exc}")
    log("No dismissible announcement popup found; no visible supported popup detected")
    return False


def _find_login_modal(page):
    """Select the actual Welcome Back login modal, not the phone/signup modal."""
    candidates = page.locator(".loginModal")
    try:
        count = min(candidates.count(), 20)
    except Exception:
        count = 0
    for i in range(count):
        modal = candidates.nth(i)
        try:
            if not modal.is_visible():
                continue
            text = (modal.inner_text(timeout=1500) or "").casefold()
            has_user = modal.locator("input#username, input[placeholder*='Username' i], input[autocomplete='username']").count() > 0
            has_password = modal.locator("input[type='password'], input[placeholder*='Password' i]").count() > 0
            if has_user and has_password and ("welcome back" in text or "forgot username" in text or "forgot password" in text):
                log(f"Selected login modal index={i}; visible modal candidates={count}")
                return modal
        except Exception as exc:
            log(f"Modal candidate {i} skipped: {type(exc).__name__}")
    return None


def _visible_modal_field(modal, kind):
    selectors = (
        ["input#username", "input[placeholder*='Username' i]", "input[autocomplete='username']", "input[type='email']", "input[type='text']"]
        if kind == "username" else
        ["input[placeholder*='Password' i]", "input[autocomplete='current-password']", "input[type='password']"]
    )
    for selector in selectors:
        try:
            loc = modal.locator(selector)
            for i in range(min(loc.count(), 10)):
                item = loc.nth(i)
                if item.is_visible() and item.is_enabled():
                    typ = (item.get_attribute("type") or "").lower()
                    if kind == "username" and typ == "password":
                        continue
                    if kind == "password" and typ != "password":
                        continue
                    return item, selector
        except Exception:
            pass
    return None, None


def _find_site_login_button(page):
    """Find ProTrader's login trigger across current and older page markup."""
    selectors = [
        "button.logInCol",
        "a.logInCol",
        "[class*='logInCol']",
        "button:has-text('LOGIN')",
        "a:has-text('LOGIN')",
        "[role='button']:has-text('LOGIN')",
        "button:has-text('LOG IN')",
        "a:has-text('LOG IN')",
        "[role='button']:has-text('LOG IN')",
        r"text=/^\s*LOG\s*IN\s*$/i",
    ]
    for selector in selectors:
        try:
            loc = page.locator(selector)
            for i in range(min(loc.count(), 15)):
                item = loc.nth(i)
                try:
                    if item.is_visible() and item.is_enabled():
                        return item, selector
                except Exception:
                    continue
        except Exception:
            continue

    # Last-resort DOM scan for clickable elements whose visible label is LOGIN.
    # This handles minor class/markup changes without clicking arbitrary controls.
    try:
        candidates = page.locator("button, a, [role='button'], [onclick], [class*='login' i]")
        for i in range(min(candidates.count(), 100)):
            item = candidates.nth(i)
            try:
                if not item.is_visible() or not item.is_enabled():
                    continue
                label = " ".join((item.inner_text(timeout=500) or "").split()).casefold()
                aria = (item.get_attribute("aria-label") or "").strip().casefold()
                title = (item.get_attribute("title") or "").strip().casefold()
                classes = (item.get_attribute("class") or "").casefold()
                if label in ("login", "log in") or aria in ("login", "log in") or title in ("login", "log in") or "login" in classes:
                    return item, "bounded clickable-element fallback"
            except Exception:
                continue
    except Exception:
        pass
    return None, None


def _login_success_signal(page, modal):
    """Return a conservative success signal without relying on a modal animation alone."""
    try:
        if modal is not None and not modal.is_visible():
            return "login modal closed"
    except Exception:
        return "login modal detached"

    # ProTrader may update the account header after authentication while keeping
    # the dialog mounted briefly. Only use explicit account/session controls.
    selectors = [
        "a:has-text('LOG OUT')",
        "button:has-text('LOG OUT')",
        "[aria-label*='log out' i]",
        "a:has-text('MY ACCOUNT')",
        "button:has-text('MY ACCOUNT')",
    ]
    for selector in selectors:
        try:
            loc = page.locator(selector)
            for i in range(min(loc.count(), 5)):
                item = loc.nth(i)
                if item.is_visible():
                    return f"authenticated account control visible: {selector}"
        except Exception:
            continue
    return None


def _login_validation_details(modal):
    """Collect safe form diagnostics; never read or log credential values."""
    details = {"text": "", "fields": []}
    if modal is None:
        return details
    try:
        details["text"] = " ".join((modal.inner_text(timeout=1500) or "").split())[:1200]
    except Exception:
        pass
    try:
        details["fields"] = modal.locator("input").evaluate_all(
            """els => els.filter(e => e.getClientRects().length).map(e => ({
                id: e.id || '',
                type: e.type || '',
                placeholder: e.placeholder || '',
                required: !!e.required,
                disabled: !!e.disabled,
                valuePresent: !!e.value,
                valid: typeof e.checkValidity === 'function' ? e.checkValidity() : null,
                validationMessage: e.validationMessage || ''
            }))"""
        )
    except Exception:
        pass
    return details



def _direct_protrader_login(page, username, password):
    """Authenticate server-side with a direct HTTP POST (no browser CORS preflight).

    Only the response status, safe headers, and JSON key names are logged.
    Credential values, response bodies, cookies, and tokens are never logged.
    """
    import requests
    from urllib.parse import urlparse

    endpoint = "https://api.iceexchange.com/api/auth/signin"
    page_url = "https://protrader247.com/"
    headers = {
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Origin": "https://protrader247.com",
        "Referer": page_url,
        "tenant-id": "20230897",
        "x-sourcetype": "player",
        "x-timezone": "Asia/Calcutta",
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36",
    }
    payload = {
        "usernameOrEmail": username,
        "password": password,
        "captchaId": "",
        "captchaValue": "",
        "loggedBy": "BROWSER",
    }
    log("DIRECT LOGIN: sending server-side POST; browser OPTIONS preflight is not used for this request")
    session = requests.Session()
    session.proxies.update(requests_proxies())
    try:
        response = session.post(endpoint, json=payload, headers=headers, timeout=(10, 25))
        safe_headers = {k.lower(): response.headers.get(k) for k in (
            "content-type", "server", "access-control-allow-origin", "set-cookie"
        ) if response.headers.get(k) is not None}
        # Never record Set-Cookie values.
        if "set-cookie" in safe_headers:
            safe_headers["set-cookie"] = "<present; value redacted>"
        log("DIRECT LOGIN RESPONSE: " + json.dumps({
            "status": response.status_code,
            "content_type": response.headers.get("content-type", ""),
            "safe_headers": safe_headers,
            "response_bytes": len(response.content or b""),
        }, ensure_ascii=False))
        try:
            body = response.json()
        except Exception:
            body = None
        if isinstance(body, dict):
            log("DIRECT LOGIN JSON TOP-LEVEL KEYS: " + json.dumps(sorted(str(k) for k in body.keys())))
        else:
            log("DIRECT LOGIN RESPONSE IS NOT JSON")

        if not response.ok:
            log(f"DIRECT LOGIN FAILED: HTTP {response.status_code}; response body intentionally not logged")
            return False

        # Transfer server-issued cookies into the Playwright browser context.
        parsed = urlparse(endpoint)
        browser_cookies = []
        for cookie in session.cookies:
            browser_cookies.append({
                "name": cookie.name, "value": cookie.value,
                "domain": cookie.domain or parsed.hostname,
                "path": cookie.path or "/",
                "secure": bool(cookie.secure),
                "httpOnly": bool(cookie.has_nonstandard_attr("HttpOnly")),
                "sameSite": "Lax",
            })
        if browser_cookies:
            page.context.add_cookies(browser_cookies)
            log(f"DIRECT LOGIN: transferred {len(browser_cookies)} session cookie(s) to browser context; values redacted")
        else:
            log("DIRECT LOGIN: response supplied no session cookies")

        # Preserve common top-level token fields when the API returns them.
        token_fields = {}
        if isinstance(body, dict):
            for key, value in body.items():
                key_text = str(key).casefold()
                if any(word in key_text for word in ("token", "jwt", "authorization")) and isinstance(value, (str, int, float)):
                    token_fields[str(key)] = str(value)
        if token_fields:
            page.evaluate("""items => { for (const [key, value] of Object.entries(items)) {
                try { localStorage.setItem(key, value); } catch (_) {}
                try { sessionStorage.setItem(key, value); } catch (_) {}
            }}""", token_fields)
            log("DIRECT LOGIN: copied token-like response fields to browser storage; keys=" + json.dumps(sorted(token_fields.keys())))
        else:
            log("DIRECT LOGIN: no top-level token-like JSON fields found")

        page.reload(wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2500)
        modal = _find_login_modal(page)
        success = _login_success_signal(page, modal)
        if success:
            log("DIRECT LOGIN SUCCESS: " + success)
            return True
        log("DIRECT LOGIN POST SUCCEEDED BUT BROWSER SESSION NOT CONFIRMED; login modal/account marker still inconclusive")
        return False
    except requests.RequestException as exc:
        log(f"DIRECT LOGIN TRANSPORT ERROR: {type(exc).__name__}: {str(exc)[:300]}")
        return False
    finally:
        session.close()

def login(page):
    username = os.getenv("PROTRADER_USERNAME", "").strip()
    password = os.getenv("PROTRADER_PASSWORD", "")
    if not username or not password:
        raise RuntimeError("PROTRADER_USERNAME / PROTRADER_PASSWORD missing in runtime environment")

    # ProTrader is a client-rendered page. Wait for its header/login controls to
    # hydrate before concluding that the login trigger is absent.
    modal = _find_login_modal(page)
    if modal is None:
        for wait_ms in (1200, 1800):
            page.wait_for_timeout(wait_ms)
            modal = _find_login_modal(page)
            if modal is not None:
                break

    if modal is None:
        login_button, button_source = _find_site_login_button(page)
        if login_button:
            log(f"Clicking site LOGIN control using {button_source}")
            login_button.click(timeout=7000)
            page.wait_for_timeout(1200)
            modal = _find_login_modal(page)
        else:
            log("Standard LOGIN selectors not found; checking rendered page controls after hydration")

    # A second bounded discovery pass handles delayed header rendering and
    # alternate LOGIN markup used by ProTrader deployments.
    if modal is None:
        page.wait_for_timeout(1800)
        login_button, button_source = _find_site_login_button(page)
        if login_button:
            log(f"Retrying site LOGIN control using {button_source}")
            login_button.click(timeout=7000)
            page.wait_for_timeout(1500)
            modal = _find_login_modal(page)

    if modal is None:
        details = page.locator("input").evaluate_all(
            "els => els.filter(e => e.getClientRects().length).map(e => ({id:e.id,type:e.type,placeholder:e.placeholder,readOnly:e.readOnly,disabled:e.disabled}))"
        )
        try:
            controls = page.locator("button, a, [role='button']").evaluate_all(
                "els => els.filter(e => e.getClientRects().length).slice(0,80).map(e => ({tag:e.tagName,text:(e.innerText||'').trim().slice(0,100),aria:e.getAttribute('aria-label'),title:e.title,cls:typeof e.className==='string'?e.className:''}))"
            )
        except Exception:
            controls = []
        try:
            body_sample = (page.locator("body").inner_text(timeout=2000) or "")[:1600]
        except Exception:
            body_sample = ""
        log("LOGIN MODAL NOT FOUND; visible inputs=" + json.dumps(details))
        log("LOGIN CONTROL DIAGNOSTIC=" + json.dumps(controls, ensure_ascii=False))
        log("LOGIN PAGE TEXT SAMPLE=" + body_sample.replace("\n", " | "))
        raise RuntimeError("Could not identify the Welcome Back login modal; see LOGIN CONTROL DIAGNOSTIC above")

    page.wait_for_timeout(350)
    user, user_selector = _visible_modal_field(modal, "username")
    pwd, pwd_selector = _visible_modal_field(modal, "password")
    if not user or not pwd:
        details = modal.locator("input").evaluate_all(
            "els => els.map(e => ({id:e.id,type:e.type,placeholder:e.placeholder,readOnly:e.readOnly,disabled:e.disabled,visible:!!e.getClientRects().length}))"
        )
        log("LOGIN INPUT DISCOVERY FAILED: " + json.dumps(details))
        raise RuntimeError("Username/password fields not found in selected Welcome Back modal")

    for label, field in (("username", user), ("password", pwd)):
        if field.get_attribute("readonly") is not None:
            log(f"{label} field is readonly; removing readonly from selected login modal field")
            field.evaluate("el => el.removeAttribute('readonly')")
        field.click(timeout=4000)
        field.fill(username if label == "username" else password, timeout=7000)
        log(f"Filled {label} field using {user_selector if label == 'username' else pwd_selector}")

    # Verify field population without ever writing credential contents to logs.
    for label, field, expected in (("username", user, username), ("password", pwd, password)):
        try:
            actual = field.input_value(timeout=3000)
            is_filled = bool(actual) and actual == expected
            is_visible = field.is_visible()
            is_enabled = field.is_enabled()
            log(
                f"LOGIN FIELD CHECK: {label} filled={is_filled} "
                f"visible={is_visible} enabled={is_enabled} "
                f"actual_length={len(actual)} expected_length={len(expected)}"
            )
            if not is_filled:
                raise RuntimeError(f"{label.title()} field verification failed before login submit")
        except RuntimeError:
            raise
        except Exception as exc:
            log(f"LOGIN FIELD CHECK FAILED: {label} {type(exc).__name__}: {str(exc)[:250]}")
            raise RuntimeError(f"Could not verify {label} field before login submit") from exc

    # Verify that the browser actually has both values before submitting. Values
    # are never logged, only presence/validity metadata.
    try:
        form_state = modal.evaluate("""el => ({
            forms: Array.from(el.querySelectorAll('form')).map(f => ({
                action: f.getAttribute('action') || '',
                method: (f.getAttribute('method') || 'get').toUpperCase(),
                valid: typeof f.checkValidity === 'function' ? f.checkValidity() : null
            }))
        })""")
        log("LOGIN FORM STRUCTURE=" + json.dumps(form_state, ensure_ascii=False))
    except Exception:
        pass

    # Submit through the actual website UI. Do not use Python requests for
    # authentication: Playwright clicks the site's own Login button and lets
    # the site's frontend handle its normal authentication flow. The browser
    # may still issue an automatic CORS OPTIONS preflight; page code cannot
    # safely suppress that browser security check.
    log("LOGIN MODE: Playwright UI submit; no server-side direct HTTP login")

    submit = None
    for selector in [
        "button.btn-light:has-text('LOG IN')",
        "button:has-text('LOG IN')",
        "input[type='submit']",
        "button[type='submit']",
    ]:
        try:
            loc = modal.locator(selector)
            for i in range(min(loc.count(), 8)):
                item = loc.nth(i)
                if item.is_visible() and item.is_enabled():
                    submit = item
                    break
            if submit:
                break
        except Exception:
            pass
    if not submit:
        raise RuntimeError("Login submit button not found inside selected Welcome Back modal")

    # Capture only safe metadata for POST responses during the login attempt.
    # This distinguishes a click handler that never submits from a rejected
    # authentication request, without exposing credentials or response bodies.
    login_responses = []
    request_failures = []
    login_requests = []

    def _on_request(request):
        try:
            from urllib.parse import urlsplit
            parsed = urlsplit(request.url)
            if "/auth/signin" in parsed.path.casefold():
                item = {
                    "method": request.method.upper(),
                    "host": parsed.netloc,
                    "path": parsed.path[:180],
                }
                login_requests.append(item)
                log("LOGIN SIGN-IN REQUEST STARTED: " + json.dumps(item, ensure_ascii=False))
        except Exception:
            pass

    def _on_response(response):
        try:
            req = response.request
            from urllib.parse import urlsplit
            parsed = urlsplit(response.url)
            if "/auth/signin" in parsed.path.casefold() and req.method.upper() == "POST":
                login_responses.append({
                    "method": req.method.upper(),
                    "host": parsed.netloc,
                    "path": parsed.path[:180],
                    "status": response.status,
                })
                log("LOGIN SIGN-IN RESPONSE: " + json.dumps(login_responses[-1], ensure_ascii=False))
        except Exception:
            pass

    def _on_request_failed(request):
        try:
            from urllib.parse import urlsplit
            parsed = urlsplit(request.url)
            method = request.method.upper()
            is_signin = "/auth/signin" in parsed.path.casefold()
            if is_signin and (method == "POST" or method == "OPTIONS"):
                item = {
                    "method": method,
                    "host": parsed.netloc,
                    "path": parsed.path[:180],
                    "failure": (request.failure or "unknown")[:180],
                }
                request_failures.append(item)
                log("LOGIN SIGN-IN REQUEST FAILED: " + json.dumps(item, ensure_ascii=False))
        except Exception:
            pass

    page.on("request", _on_request)
    page.on("response", _on_response)
    page.on("requestfailed", _on_request_failed)
    try:
        try:
            submit_meta = submit.evaluate("""el => ({
                tag: el.tagName,
                text: (el.innerText || el.value || '').trim().slice(0, 80),
                type: el.getAttribute('type') || '',
                className: typeof el.className === 'string' ? el.className : '',
                visible: !!el.getClientRects().length,
                disabled: !!el.disabled
            })""")
        except Exception as exc:
            submit_meta = {"inspection_error": f"{type(exc).__name__}: {str(exc)[:180]}"}
        log("LOGIN SUBMIT BUTTON SELECTED: " + json.dumps(submit_meta, ensure_ascii=False))

        success_signal = None
        click_errors = []
        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            success_signal = _login_success_signal(page, modal)
            if success_signal:
                break
            if login_requests or login_responses or request_failures:
                # A sign-in request has already left the browser. Never submit
                # again while it may still be processing (prevents duplicate POSTs).
                log(
                    f"LOGIN RETRY STOPPED: sign-in network activity already observed "
                    f"(requests={len(login_requests)}, responses={len(login_responses)}, "
                    f"failures={len(request_failures)}); waiting for that attempt only."
                )
                break
            try:
                if not modal.is_visible():
                    success_signal = _login_success_signal(page, modal)
                    if success_signal:
                        break
                    raise RuntimeError("Login modal is no longer visible")
                if not submit.is_visible() or not submit.is_enabled():
                    raise RuntimeError("Login button is hidden or disabled")
                log(f"LOGIN CLICK ATTEMPT {attempt}/{max_attempts}: clicking submit button")
                submit.click(timeout=10000)
                log(f"LOGIN CLICK ATTEMPT {attempt}: Playwright click() returned")
            except Exception as exc:
                error = f"{type(exc).__name__}: {str(exc)[:250]}"
                click_errors.append(error)
                log(f"LOGIN CLICK ATTEMPT {attempt} FAILED: {error}")

            # Give the click handler time to issue its request and the site time
            # to update the modal. Retry only if absolutely no sign-in request
            # or network failure was observed.
            wait_seconds = 10.0 if attempt < max_attempts else 20.0
            deadline = time.monotonic() + wait_seconds
            while time.monotonic() < deadline:
                success_signal = _login_success_signal(page, modal)
                if success_signal:
                    break
                if login_requests or login_responses or request_failures:
                    break
                page.wait_for_timeout(300)
            if success_signal:
                break
            if login_requests or login_responses or request_failures:
                log(
                    f"LOGIN RETRY STOPPED after attempt {attempt}: sign-in request/network "
                    "activity detected; will not send a duplicate login request."
                )
                break
            if attempt < max_attempts:
                log(f"LOGIN RETRY: no sign-in request detected after attempt {attempt}; preparing next click")
                page.wait_for_timeout(1000)

        if success_signal:
            log(f"LOGIN SUCCESS — {success_signal}")
            return

        # If a request was sent, allow a longer response window but never click
        # again. This distinguishes slow cloud responses from a dead button.
        if login_requests and not login_responses and not request_failures:
            log("LOGIN REQUEST IS PENDING: waiting up to another 15 seconds; no duplicate submit will be sent")
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                success_signal = _login_success_signal(page, modal)
                if success_signal:
                    break
                page.wait_for_timeout(300)
            if success_signal:
                log(f"LOGIN SUCCESS — {success_signal}")
                return

        details = _login_validation_details(modal)
        log("LOGIN DID NOT COMPLETE after retry policy; modal remains visible.")
        log("LOGIN CLICK ERRORS=" + json.dumps(click_errors, ensure_ascii=False))
        log("LOGIN VALIDATION DIAGNOSTIC=" + json.dumps(details, ensure_ascii=False))
        log("LOGIN SIGN-IN REQUESTS=" + json.dumps(login_requests, ensure_ascii=False))
        log("LOGIN POST RESPONSES=" + json.dumps(login_responses, ensure_ascii=False))
        log("LOGIN REQUEST FAILURES=" + json.dumps(request_failures, ensure_ascii=False))

        summary = details.get("text") or "No visible validation text was rendered."
        if login_responses:
            status_summary = ", ".join(f"{r['method']} {r['path']} -> HTTP {r['status']}" for r in login_responses[-6:])
            reason = f"Login request received response(s): {status_summary}. Modal validation: {summary}"
        elif request_failures:
            failure_details = "; ".join(str(item) for item in request_failures[-3:])
            reason = f"Login request failed at network level: {failure_details}. Modal validation: {summary}"
        elif login_requests:
            reason = f"Login request was started but no response/failure was observed. Modal validation: {summary}"
        else:
            reason = f"No login POST was observed after {max_attempts} click attempts. Modal validation: {summary}"
        raise RuntimeError("Login form is still open after adaptive retry policy. " + reason)
    finally:
        try:
            page.remove_listener("request", _on_request)
            page.remove_listener("response", _on_response)
            page.remove_listener("requestfailed", _on_request_failed)
        except Exception:
            pass


def _odds_tick_size(price: float, direction: int) -> float:
    """Return the exchange odds-ladder step at price (direction: -1 or +1)."""
    if price < 2.0 or (direction < 0 and abs(price - 2.0) < 1e-9): return 0.01
    if price < 3.0 or (direction < 0 and abs(price - 3.0) < 1e-9): return 0.02
    if price < 4.0 or (direction < 0 and abs(price - 4.0) < 1e-9): return 0.05
    if price < 6.0 or (direction < 0 and abs(price - 6.0) < 1e-9): return 0.10
    if price < 10.0 or (direction < 0 and abs(price - 10.0) < 1e-9): return 0.20
    if price < 20.0 or (direction < 0 and abs(price - 20.0) < 1e-9): return 0.50
    if price < 30.0 or (direction < 0 and abs(price - 30.0) < 1e-9): return 1.00
    if price < 50.0 or (direction < 0 and abs(price - 50.0) < 1e-9): return 2.00
    if price < 100.0 or (direction < 0 and abs(price - 100.0) < 1e-9): return 5.00
    return 10.00


def adjust_odds_by_ticks(price: float, ticks: int, direction: int) -> float:
    """Move an odds quote by valid exchange ticks, not by decimal subtraction."""
    value = float(price)
    if value <= 1.0 or ticks < 0 or direction not in (-1, 1):
        raise ValueError("Odds must exceed 1.00; ticks must be non-negative; direction must be -1 or +1")
    for _ in range(ticks):
        value = round(value + direction * _odds_tick_size(value, direction), 2)
        if value <= 1.0:
            raise ValueError("Adjusted odds would be at or below 1.00")
    return value


def odds_ticks_to_boundary(price: float, boundary: float, direction_to_boundary: int, limit: int = 6) -> int:
    """Count valid exchange ticks from price toward a range/trigger boundary.

    direction_to_boundary is -1 when price is above the boundary, +1 when
    below it. Returns limit+1 once the quote is farther away than the limit.
    """
    value = float(price)
    boundary = float(boundary)
    if direction_to_boundary not in (-1, 1):
        raise ValueError("direction_to_boundary must be -1 or +1")
    if (direction_to_boundary < 0 and value <= boundary) or (direction_to_boundary > 0 and value >= boundary):
        return 0
    for ticks in range(1, limit + 2):
        value = round(value + direction_to_boundary * _odds_tick_size(value, direction_to_boundary), 2)
        if (direction_to_boundary < 0 and value <= boundary) or (direction_to_boundary > 0 and value >= boundary):
            return ticks
    return limit + 1


def adaptive_poll_seconds(price: float, low: float, high: float | None = None, near_ticks: int = 5) -> int:
    """Use 40s far away, 20s within ten ticks, and 10s within five ticks."""
    price = float(price)
    low = float(low)
    if high is None:
        distance = odds_ticks_to_boundary(price, low, -1, max(near_ticks, 10)) if price > low else 0
    elif price > float(high):
        distance = odds_ticks_to_boundary(price, float(high), -1, max(near_ticks, 10))
    elif price < low:
        distance = odds_ticks_to_boundary(price, low, +1, max(near_ticks, 10))
    else:
        return 0
    if distance <= near_ticks:
        return 10
    if distance <= 10:
        return 20
    return 40


def _cancel_entry_slip(page) -> bool:
    """Cancel only the currently visible bet-slip selection before a retry."""
    try:
        panels = page.locator('.betSlipBox').filter(has=page.locator('#bet-slip-0'))
        if panels.count() == 1:
            buttons = panels.locator('button, input[type="button"], input[type="submit"]').filter(has_text=re.compile(r'cancel', re.I))
            if buttons.count() == 1 and buttons.is_visible() and buttons.is_enabled():
                buttons.click(timeout=2500)
                page.wait_for_timeout(150)
                return True
        # Screenshot-confirmed fallback: visible button labelled CANCEL, scoped
        # to the bet-slip area rather than clicking an arbitrary page control.
        candidates = page.locator('.betSlipBox button, .betSlipBox input[type="button"], .betSlipBox input[type="submit"]')
        for i in range(min(candidates.count(), 8)):
            item = candidates.nth(i)
            label = ((item.inner_text() if item.evaluate("el => el.tagName !== 'INPUT'") else item.get_attribute('value')) or '').strip()
            if label.casefold() == 'cancel' and item.is_visible() and item.is_enabled():
                item.click(timeout=2500)
                page.wait_for_timeout(150)
                return True
    except Exception as exc:
        log(f"ENTRY RETRY — could not safely cancel previous slip: {type(exc).__name__}: {exc}")
    return False


def _bet_slip_form_open(page) -> bool:
    """Whether the currently selected BACK/LAY form still has visible inputs."""
    try:
        return (page.locator('#bet-slip-0').count() == 1
                and page.locator('#bet-stake-0').count() == 1
                and page.locator('#bet-slip-0').is_visible()
                and page.locator('#bet-stake-0').is_visible())
    except Exception:
        return False


def _read_bet_slip_status_text(page) -> str:
    """Read only the bet-slip panel for rejection text, not unrelated suspended markets."""
    try:
        panels = page.locator('.betSlipBox')
        snippets = []
        for index in range(min(panels.count(), 4)):
            panel = panels.nth(index)
            if panel.is_visible():
                value = (panel.inner_text(timeout=1000) or '').strip()
                if value:
                    snippets.append(value)
        if snippets:
            return '\n'.join(snippets)[-3500:]
    except Exception as exc:
        log(f"BET SLIP RESPONSE READ — {type(exc).__name__}: {exc}")
    return ''


def _is_order_rejection_text(value: str) -> bool:
    """Recognize explicit bet-slip rejections, including ProTrader SUSPENDED responses."""
    return bool(re.search(
        r"(?:odds|price)\s*(?:has\s*)?(?:changed|moved|altered)|"
        r"(?:changed|moved)\s*(?:odds|price)|odds\s*mismatch|"
        r"price\s*is\s*no\s*longer\s*available|bet\s*not\s*accepted|"
        r"please\s*reselect|\bsuspended\b|market\s*closed|"
        r"unable\s*to\s*place\s*bet|invalid\s*(?:odds|price|stake)",
        str(value or ''), re.I,
    ))


def _new_lay_matched_confirmation(before_text: str, after_text: str, entry_team: str, stake: float) -> dict | None:
    """Recognize a NEW ProTrader 'Bet Matched LAY' toast for this runner/stake."""
    pattern = re.compile(
        r"Bet\s*Matched\s*LAY\s*(.+?)\s+(\d+(?:\.\d+)?)\s+at\s+odds\s+(\d+(?:\.\d+)?)",
        re.I,
    )
    before_matches = list(pattern.finditer(str(before_text or "")))
    after_matches = list(pattern.finditer(str(after_text or "")))
    if len(after_matches) <= len(before_matches):
        return None
    team_key = re.sub(r"[^a-z0-9]", "", str(entry_team or "").casefold())
    for match in after_matches[len(before_matches):]:
        runner = match.group(1).strip()
        try:
            matched_stake = float(match.group(2))
            matched_odds = float(match.group(3))
        except (TypeError, ValueError):
            continue
        runner_key = re.sub(r"[^a-z0-9]", "", runner.casefold())
        if (team_key and (runner_key == team_key or runner_key.startswith(team_key) or team_key.startswith(runner_key))
                and abs(matched_stake - float(stake)) <= 0.011 and matched_odds > 1.0):
            return {"runner": runner, "stake": matched_stake, "odds": matched_odds,
                    "confirmation": match.group(0)}
    return None


def _exit_lay_order_price(best_back: float, exit_odds: float) -> float:
    """Never submit an exit LAY above the user's configured maximum exit odds."""
    if best_back <= 1.0 or exit_odds <= 1.0:
        raise ValueError("A valid executable BACK quote and exit threshold are required")
    return round(min(float(best_back), float(exit_odds)), 2)


def _new_bet_matched_confirmation(before_text: str, after_text: str, entry_team: str, stake: float) -> dict | None:
    """Recognize a NEW ProTrader 'Bet Matched BACK ...' confirmation toast.

    The toast is an explicit exchange acceptance signal. Compare occurrences
    against the pre-submit page text so an old notification cannot confirm a
    new order. Team and stake must also match the requested BACK order.
    """
    pattern = re.compile(
        r"Bet\s*Matched\s*BACK\s+(.+?)\s+(\d+(?:\.\d+)?)\s+at\s+odds\s+(\d+(?:\.\d+)?)",
        re.I,
    )
    before_matches = list(pattern.finditer(str(before_text or "")))
    after_matches = list(pattern.finditer(str(after_text or "")))
    if len(after_matches) <= len(before_matches):
        return None
    team_key = re.sub(r"[^a-z0-9]", "", str(entry_team or "").casefold())
    for match in after_matches[len(before_matches):]:
        runner = match.group(1).strip()
        try:
            matched_stake = float(match.group(2))
            matched_odds = float(match.group(3))
        except (TypeError, ValueError):
            continue
        runner_key = re.sub(r"[^a-z0-9]", "", runner.casefold())
        if (team_key and (runner_key == team_key or runner_key.startswith(team_key) or team_key.startswith(runner_key))
                and abs(matched_stake - float(stake)) <= 0.011 and matched_odds > 1.0):
            return {"runner": runner, "stake": matched_stake, "odds": matched_odds,
                    "confirmation": match.group(0)}
    return None


def choose_back_and_fill_stake(page, strategy, teams):
    """Browser-side BACK entry loop with a five-valid-tick price buffer.

    The configured range is checked against the fresh third visible BACK quote.
    If in range, click that quote, set the slip price five valid ticks lower,
    fill the stake and submit. Only an explicit price/odds rejection is retried;
    the prior slip must first be safely cancelled. Ambiguous outcomes stop to
    avoid duplicate real-money orders.
    """
    low = float(strategy.get("entry_min_odds", 0))
    high = float(strategy.get("entry_max_odds", 0))
    stake = float(strategy.get("stake", 0))
    entry_team = str(strategy.get("entry_team", "")).strip()
    # Retry batches are bounded for diagnostics, but the caller immediately
    # starts another batch while the configured entry range remains valid.
    max_attempts = max(1, min(int(strategy.get("entry_retry_attempts", 30) or 30), 100))
    if not entry_team: raise RuntimeError("Entry team is not configured")
    favorites_mode = entry_team.casefold() == "favorites"
    if stake <= 0: raise RuntimeError("Stake must be greater than zero")
    if low <= 0 or high < low: raise RuntimeError(f"Invalid entry odds range: {low}-{high}")

    log(f"ENTRY CONFIG — runner={entry_team!r}; mode={'FAVORITES' if favorites_mode else 'EXPLICIT TEAM'}; inclusive BACK range={low:.2f}-{high:.2f}; stake=₹{stake:.2f}; required quote=third visible NUMERIC BACK")

    # Verify that the selected match-odds runner has a unique row and a valid
    # third visible BACK quote. This selector is re-run on every retry.
    for attempt in range(1, max_attempts + 1):
        info = page.evaluate(r"""(({low, high, entryTeam, favorites}) => {
          const norm=s=>(s||'').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]/g,'');
          const wanted=norm(entryTeam);
          const visible=el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);return r.width>0&&r.height>0&&st.display!=='none'&&st.visibility!=='hidden';};
          const section=document.querySelector('#fullMarketBetsWrap')||[...document.querySelectorAll('.sportsCardRow')].find(x=>/match\s*odds/i.test(x.querySelector('.sportName')?.innerText||''));
          const markets=section?[...section.querySelectorAll('.marketOdd')].filter(visible):[];
          const marketCandidates=markets.map(m=>({market:m,labels:[...m.querySelectorAll('.runnerName')].filter(visible)}))
            .filter(x=>x.labels.length===2);
          const market=marketCandidates.length===1?marketCandidates[0].market:null;
          if(!market)return {ok:false,reason:'Could not uniquely identify a Match Odds market with exactly two runners'};
          const labels=[...market.querySelectorAll('.runnerName')].filter(visible);
          const priceOf=el=>{const t=(el.innerText||el.textContent||'').trim();const m=t.match(/(?:^|\s)([1-9]\d{0,2}(?:\.\d{1,3})?)(?:\s|$)/);if(!m)return null;const n=Number(m[1]);return Number.isFinite(n)&&n>1?n:null;};
          const readRunner=label=>{
            let row=label.closest('.oddsListing')?.querySelector('ul.oddsRow.runnerOdds, .oddsRow.runnerOdds');
            if(!row){for(let par=label,d=0;d<8&&par;d++,par=par.parentElement){const rows=par.querySelectorAll('ul.oddsRow.runnerOdds, .oddsRow.runnerOdds');if(rows.length===1){row=rows[0];break;}}}
            if(!row)return null;
            const backs=[...row.querySelectorAll('li.back')].filter(visible).map(el=>({el,price:priceOf(el)})).filter(x=>x.price!==null);
            return backs.length>=3?{label,runner:(label.innerText||'').trim(),price:backs[2].price,el:backs[2].el}:null;
          };
          const runners=labels.map(readRunner).filter(Boolean);
          if(favorites){
            if(runners.length!==2)return {ok:false,reason:'Favorite comparison requires exactly two uniquely readable runner BACK prices',runners:runners.map(x=>({runner:x.runner,price:x.price}))};
            // Lower BACK odds identify the current favorite. Never fall back to the underdog.
            const favorite=runners.reduce((a,b)=>a.price<=b.price?a:b);
            if(favorite.price<low||favorite.price>high)return {ok:false,outside:true,price:favorite.price,runner:favorite.runner,favorite:true,runners:runners.map(x=>({runner:x.runner,price:x.price})),reason:`Current favorite ${favorite.runner} BACK ${favorite.price.toFixed(2)} outside configured range ${low.toFixed(2)}-${high.toFixed(2)}; underdog will not be selected`};
            favorite.el.click();
            return {ok:true,runner:favorite.runner,price:favorite.price,position:3,favorite:true,runners:runners.map(x=>({runner:x.runner,price:x.price}))};
          }
          const matches=runners.filter(x=>{const n=norm(x.runner.split(/\n|\r/)[0]);return n===wanted||(wanted.length>=4&&n.startsWith(wanted));});
          if(matches.length!==1)return {ok:false,reason:'Selected runner missing or ambiguous'};
          const selected=matches[0];
          if(selected.price<low||selected.price>high)return {ok:false,outside:true,price:selected.price,runner:selected.runner,reason:`Third numeric BACK ${selected.price.toFixed(2)} outside configured range ${low.toFixed(2)}-${high.toFixed(2)}`};
          selected.el.click();
          return {ok:true,runner:selected.runner,price:selected.price,position:3};
        })""", {"low":low,"high":high,"entryTeam":entry_team,"favorites":favorites_mode})
        log(f"ENTRY ATTEMPT {attempt}/{max_attempts} — fresh third BACK quote: " + json.dumps(info, ensure_ascii=False))
        if info.get("ok") and favorites_mode:
            entry_team = str(info.get("runner") or "").strip()
            if not entry_team:
                return "ENTRY NOT PREPARED — favorite runner name was empty; no order submitted."
            log(f"FAVORITE RESOLVED AT ENTRY — {entry_team} selected from current third-BACK comparison.")
        if not info.get("ok"):
            if info.get("outside"):
                current = float(info.get("price") or 0)
                poll = adaptive_poll_seconds(current, low, high, 5) if current > 1 else 40
                return f"ENTRY OUTSIDE RANGE|poll={poll}|" + str(info.get("reason"))
            if any(x in str(info.get("reason", "")).lower() for x in (
                "not found", "unavailable", "not parseable",
                "fewer than three visible numeric back quotes",
                "all are empty or suspended",
            )):
                page.wait_for_timeout(1000)
                continue
            return "ENTRY NOT PREPARED — " + str(info.get("reason", "Selected runner could not be verified"))

        market_price=float(info["price"])
        buffered_price=adjust_odds_by_ticks(market_price, 5, -1)
        submit_clicked = False
        matched_before = []
        reject = None
        try:
            stake_input=page.locator('#bet-stake-0')
            stake_input.wait_for(state='visible',timeout=5000)
            odds_input=page.locator('#bet-slip-0')
            if odds_input.count()!=1: raise RuntimeError('Bet Slip odds input #bet-slip-0 was not uniquely identified')
            # Preserve the original BACK execution rule: selected BACK quote minus five valid exchange ticks.
            odds_input.fill(f"{buffered_price:.2f}")
            page.wait_for_timeout(120)
            typed=float((odds_input.input_value() or '0').strip())
            if abs(typed-buffered_price)>0.0001:
                raise RuntimeError(f"Buffered BACK odds verification failed: expected {buffered_price:.2f}, input shows {typed:.2f}")
            stake_input.fill(f"{stake:.2f}")
            page.wait_for_timeout(120)
            filled=float((stake_input.input_value() or '0').strip())
            if abs(filled-stake)>0.0001: raise RuntimeError(f"Stake verification failed: expected {stake:.2f}, input shows {filled:.2f}")
            place_btn=page.locator('#oddBets')
            if place_btn.count()!=1 or not place_btn.is_visible() or not place_btn.is_enabled():
                raise RuntimeError('Place Bet button is not uniquely visible and enabled')
            # Snapshot the inspected outcome P&L matrix before submit. The
            # user's DOM exposes .betTableData > h3.matchName and tbody.bb-4.back.
            exposure_before = _read_exposure_records(page, str(teams), side="back")
            existing_position = _find_exposure_position(exposure_before, entry_team, filled)
            if existing_position:
                strategy['_entry_odds']=float(existing_position.get('odds') or market_price)
                strategy['_entry_buffered_odds']=buffered_price
                strategy['_entry_stake']=float(existing_position.get('stake') or filled)
                strategy['_entry_runner']=existing_position.get('runner') or info.get('runner',entry_team)
                log(f"ENTRY ALREADY CONFIRMED BY GREEN/RED P&L MATRIX — runner={strategy['_entry_runner']} | odds={strategy['_entry_odds']:.2f} | stake=₹{strategy['_entry_stake']:.2f} | P&L={existing_position.get('pnlText','')!r}")
                return f"PLACE BET CONFIRMED — existing P&L position for {entry_team} @ {strategy['_entry_odds']:.2f}; stake ₹{strategy['_entry_stake']:.2f}"
            log(f"ENTRY PRE-SUBMIT SNAPSHOT — inspected BACK P&L rows for fixture={len(exposure_before)}")
            try:
                body_before_submit = page.locator('body').inner_text(timeout=2500)
            except Exception:
                body_before_submit = ""
            log(f"ENTRY SUBMIT — current BACK={market_price:.2f}; typed buffered BACK={buffered_price:.2f}; stake=₹{filled:.2f}")
            place_btn.click()
            submit_clicked = True
            log('ENTRY SUBMIT CLICK COMPLETED — checking the inspected green/red outcome P&L matrix for this fixture, runner, and stake.')
            verify_deadline=time.monotonic()+15.0
            body=""
            while time.monotonic()<verify_deadline and not page.is_closed():
                page.wait_for_timeout(500)
                try:
                    body_after_submit = page.locator('body').inner_text(timeout=2500)
                except Exception:
                    body_after_submit = ""
                toast_confirmation = _new_bet_matched_confirmation(
                    body_before_submit, body_after_submit, entry_team, filled
                )
                if toast_confirmation:
                    strategy['_entry_odds'] = float(toast_confirmation['odds'])
                    strategy['_entry_buffered_odds'] = buffered_price
                    strategy['_entry_stake'] = float(toast_confirmation['stake'])
                    strategy['_entry_runner'] = toast_confirmation['runner']
                    log("ENTRY BACK CONFIRMED BY NEW PROTRADER BET-MATCHED TOAST — " + json.dumps(toast_confirmation, ensure_ascii=False))
                    return (f"PLACE BET CONFIRMED — {entry_team} | matched BACK {strategy['_entry_odds']:.2f} | stake ₹{strategy['_entry_stake']:.2f}")
                exposure_after=_read_exposure_records(page, str(teams), side="back")
                matched_record=_new_exposure_position(exposure_before, exposure_after, entry_team, filled)
                if matched_record:
                    matched_price=float(matched_record.get("odds") or market_price)
                    matched_stake=float(matched_record.get("stake") or filled)
                    strategy['_entry_odds']=matched_price
                    strategy['_entry_buffered_odds']=buffered_price
                    strategy['_entry_stake']=matched_stake
                    strategy['_entry_runner']=matched_record.get('runner') or info.get('runner',entry_team)
                    log(f"ENTRY BACK CONFIRMED BY GREEN/RED P&L MATRIX — runner={strategy['_entry_runner']} | odds={matched_price:.2f} | stake=₹{matched_stake:.2f} | P&L={matched_record.get('pnlText','')!r} | class={matched_record.get('pnlClass','')!r}")
                    return (f"PLACE BET CONFIRMED — {entry_team} | matched BACK {matched_price:.2f} | requested odds {buffered_price:.2f} | stake ₹{matched_stake:.2f}")
                body=(page.locator('body').inner_text(timeout=2500) or '')[-7000:]
                slip_message=_read_bet_slip_status_text(page)
                reject=_is_order_rejection_text(slip_message)
                if reject:
                    break
            if reject:
                slip_still_open=_bet_slip_form_open(page)
                log(f"ENTRY REJECTED BY BET-SLIP RESPONSE — attempt {attempt}; slip_open={slip_still_open}; response={slip_message[-500:]!r}")
                if slip_still_open and not _cancel_entry_slip(page):
                    return "ENTRY RETRY STOPPED — rejected bet slip could not be safely cancelled; inspect browser before retrying."
                if not slip_still_open:
                    log("ENTRY RETRY — rejected slip already cleared; no matching BACK row was found, so re-reading fresh odds without a cancel click.")
                # A delayed Matched Bets refresh must win over a retry.
                late_deadline=time.monotonic()+2.0
                while time.monotonic()<late_deadline and not page.is_closed():
                    page.wait_for_timeout(250)
                    late_after=_read_exposure_records(page, str(teams), side="back")
                    late_record=_new_exposure_position(exposure_before, late_after, entry_team, filled)
                    if late_record:
                        strategy['_entry_odds']=float(late_record.get('odds') or market_price)
                        strategy['_entry_buffered_odds']=buffered_price
                        strategy['_entry_stake']=float(late_record.get('stake') or filled)
                        strategy['_entry_runner']=late_record.get('runner') or info.get('runner',entry_team)
                        log(f"ENTRY LATE MATCH CONFIRMATION — accepted BACK found after rejection/slip clear; duplicate retry blocked: {late_record.get('signature','')}")
                        return f"PLACE BET CONFIRMED — {entry_team} | matched BACK {strategy['_entry_odds']:.2f} | stake ₹{strategy['_entry_stake']:.2f}"
                if attempt < max_attempts:
                    page.wait_for_timeout(300)
                    continue
                return f"ENTRY RETRY LIMIT REACHED ({max_attempts}); rejected slip resolved but no matched BACK row was found."
            try:
                slip_still_open=stake_input.is_visible() and odds_input.is_visible()
                current_stake=(stake_input.input_value() or '').strip() if slip_still_open else ''
            except Exception:
                slip_still_open=False; current_stake=''
            slip_message=_read_bet_slip_status_text(page)
            log(f"ENTRY NOT MATCHED — no new BACK row after 15s; slip_open={slip_still_open}; current_stake={current_stake!r}; bet_slip_response={slip_message[-500:]!r}; page_tail={body[-350:]!r}")
            if slip_still_open:
                # ProTrader can reject a stale price without exposing a stable
                # textual toast in body.innerText. An open, still-filled slip
                # together with NO new P&L exposure is the safe retry state:
                # cancel that unaccepted slip, then re-read the live third BACK
                # quote on the next loop iteration. Never retry if the slip has
                # cleared, because that can mean the order was accepted while
                # the P&L panel is still refreshing.
                log(f"ENTRY RETRY — no matching P&L position and bet slip is still open after submit; treating as unaccepted/stale-price slip. Cancelling before fresh quote retry {attempt + 1}/{max_attempts}.")
                if not _cancel_entry_slip(page):
                    return "ENTRY RETRY STOPPED — no P&L confirmation and stale bet slip could not be safely cancelled; inspect ProTrader before any further order."
                # Give the outcome matrix one final short refresh window after
                # cancellation, to catch a delayed accepted position and avoid
                # placing a duplicate BACK.
                late_deadline=time.monotonic()+2.0
                while time.monotonic()<late_deadline and not page.is_closed():
                    page.wait_for_timeout(250)
                    try:
                        late_after=_read_exposure_records(page, str(teams), side="back")
                        late_record=_new_exposure_position(exposure_before, late_after, entry_team, filled)
                    except Exception:
                        late_record=None
                    if late_record:
                        matched_price=float(late_record.get("odds") or market_price)
                        matched_stake=float(late_record.get("stake") or filled)
                        strategy['_entry_odds']=matched_price
                        strategy['_entry_buffered_odds']=buffered_price
                        strategy['_entry_stake']=matched_stake
                        strategy['_entry_runner']=late_record.get('runner') or info.get('runner',entry_team)
                        log(f"ENTRY LATE P&L CONFIRMATION — accepted BACK found after slip cancellation; stopping retry to prevent duplicate: {late_record.get('signature','')}")
                        return f"PLACE BET CONFIRMED — {entry_team} | matched BACK {matched_price:.2f} | stake ₹{matched_stake:.2f}"
                if attempt < max_attempts:
                    continue
                return f"ENTRY RETRY LIMIT REACHED ({max_attempts}); stale slip cancelled but no matching BACK P&L position was confirmed."
            return (f"ENTRY SUBMISSION UNCERTAIN — no new matching green/red P&L exposure appeared after submit; slip_open={slip_still_open}. Exit watcher was NOT started without a confirmed BACK position.")
        except Exception as exc:
            log(f"ENTRY ATTEMPT ERROR {attempt}/{max_attempts} — {type(exc).__name__}: {exc}")
            if submit_clicked:
                # A timeout while reading the response can happen after ProTrader
                # accepted the click. Inspect the slip; never silently classify a
                # post-click exception as if no order was attempted.
                try:
                    slip_open = stake_input.is_visible() and odds_input.is_visible()
                    current_stake = (stake_input.input_value() or '').strip() if slip_open else ''
                except Exception:
                    slip_open = False
                    current_stake = ''
                # A cleared slip is not proof of a matched BACK. Re-read the
                # inspected Matched Bets table before allowing the exit watcher.
                try:
                    exposure_after=_read_exposure_records(page, str(teams), side="back")
                    matched_record=_new_exposure_position(exposure_before, exposure_after, entry_team, filled)
                except Exception:
                    matched_record=None
                if matched_record:
                    strategy['_entry_odds']=float(matched_record.get('odds') or market_price)
                    strategy['_entry_buffered_odds']=buffered_price
                    strategy['_entry_stake']=float(matched_record.get('stake') or filled)
                    strategy['_entry_runner']=matched_record.get('runner') or info.get('runner', entry_team)
                    log(f"ENTRY POST-CLICK EXCEPTION — green/red P&L matrix independently confirmed BACK: {matched_record.get('signature','')}")
                    return f"PLACE BET CONFIRMED — {entry_team} | matched BACK {strategy['_entry_odds']:.2f} | stake ₹{strategy['_entry_stake']:.2f}"
                log(f"ENTRY POST-CLICK STATE UNCERTAIN — {type(exc).__name__}: {exc}; slip_open={slip_open}; no new green/red P&L exposure; exit watcher will not start.")
                return f"ENTRY SUBMISSION UNCERTAIN — post-click error {type(exc).__name__}: {exc}; no matching P&L exposure confirmed."
            return f"ENTRY NOT CONFIRMED — {type(exc).__name__}: {exc}"
    return f"ENTRY RETRY LIMIT REACHED ({max_attempts}); no confirmed matched entry. Browser remains open for inspection."

def _calculate_hedge_lay_stake(back_stake: float, back_odds: float, lay_odds: float) -> float:
    """Equalise gross returns for a matched BACK followed by a LAY (commission excluded)."""
    if back_stake <= 0 or back_odds <= 1 or lay_odds <= 1:
        raise ValueError("BACK stake and both odds must be positive; odds must exceed 1.00")
    return round((back_stake * back_odds) / lay_odds, 2)



def _read_exposure_records(page, match_name: str, side: str | None = None) -> list[dict]:
    """Read the exact Matched Bets rows exposed by ProTrader's inspected DOM.

    DOM confirmed by the user:
      .betTableData > h3.matchName
      table.table > tbody.bb-4.back / tbody.bb-4.lay
      tr > td: runner, matched odds, matched stake, P&L

    A single matching row on the requested side is sufficient evidence of a
    matched order. Do NOT require a green and red row to share the same stake:
    they are separate orders and may have different stakes. P&L is captured
    for diagnostics and is not used as a second, unrelated confirmation gate.
    """
    script = r"""(({matchName, side}) => {
      const norm=s=>(s||'').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]/g,'');
      const visible=el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);return r.width>0&&r.height>0&&st.display!=='none'&&st.visibility!=='hidden'&&Number(st.opacity||1)>0;};
      // Match Bets headings show only the fixture, while callers may pass a
      // sport/competition breadcrumb. Compare only the final fixture segment.
      const fixturePart=String(matchName||'').split(/[\\/|]/).pop().trim();
      const fixtureTeams=fixturePart.split(/\s+(?:v\s*\/\s*s|vs?\.?)\s+/i).map(norm).filter(Boolean);
      const matchMatches=s=>{
        if(!matchName)return true;
        const n=norm(s);
        if(fixtureTeams.length===2)return fixtureTeams.every(t=>t.length>0&&n.includes(t));
        const fallback=norm(fixturePart);
        return fallback ? n.includes(fallback) : true;
      };
      const number=s=>{const t=(s||'').replace(/,/g,'').replace(/₹/g,'').trim();const m=t.match(/[+-]?\s*\d+(?:\.\d+)?/);return m?Number(m[0].replace(/\s/g,'')):null;};
      const records=[];
      for(const panel of [...document.querySelectorAll('.betTableData')].filter(visible)){
        const heading=panel.querySelector('h3.matchName');
        const headingText=(heading?.innerText||heading?.textContent||'').trim();
        if(!matchMatches(headingText))continue;
        for(const body of [...panel.querySelectorAll('table.table tbody')]){
          const classes=String(body.className||'').toLowerCase().split(/\s+/);
          const rowSide=classes.includes('back')?'back':(classes.includes('lay')?'lay':'');
          if(!rowSide || (side&&rowSide!==side))continue;
          for(const tr of [...body.querySelectorAll(':scope > tr')]){
            if(!visible(tr))continue;
            const cells=[...tr.querySelectorAll(':scope > td')];
            if(cells.length<4)continue;
            const runner=(cells[0].innerText||cells[0].textContent||'').trim();
            const odds=number(cells[1].innerText||cells[1].textContent||'');
            const stake=number(cells[2].innerText||cells[2].textContent||'');
            const pnlCell=cells[3];
            const pnlNode=pnlCell.querySelector('span.tgreen,span.tred,.tgreen,.tred,span.text-green,span.text-red');
            const pnlText=((pnlNode?.innerText||pnlNode?.textContent)||(pnlCell.innerText||pnlCell.textContent)||'').trim();
            const pnlRaw=number(pnlText);
            const pnlClass=[String(pnlCell.className||''),String(pnlNode?.className||'')].join(' ').trim();
            const effectiveClass=String(pnlNode?.className||pnlCell.className||'').toLowerCase();
            let pnl=pnlRaw;
            if(pnl!==null){
              if(/tred|negative|text-red/.test(effectiveClass))pnl=-Math.abs(pnl);
              else if(/tgreen|positive|text-green/.test(effectiveClass))pnl=Math.abs(pnl);
            }
            const color=getComputedStyle(pnlNode||pnlCell).color||'';
            if(!runner||odds===null||odds<=1||stake===null||stake<=0)continue;
            const matchKey=norm(headingText), runnerKey=norm(runner);
            const orderKey=[matchKey,rowSide,runnerKey,odds.toFixed(2),stake.toFixed(2)].join('|');
            const pnlValue=pnl===null?0:pnl;
            const signature=[orderKey,pnl===null?'unknown':pnl.toFixed(2),pnlClass].join('|');
            records.push({signature,orderKey,match:headingText,side:rowSide,runner,odds,stake,
              pnl:pnlValue,pnlKnown:pnl!==null,pnlText,pnlClass,pnlColor:color,
              pnlSign:pnl===null?0:(pnl>0?1:(pnl<0?-1:0))});
          }
        }
      }
      return records;
    })"""
    try:
        rows=page.evaluate(script, {"matchName": match_name, "side": side})
        return rows if isinstance(rows,list) else []
    except Exception as exc:
        log(f"MATCHED BETS DOM READ ERROR — {type(exc).__name__}: {exc}")
        return []


def _find_exposure_position(records: list[dict], entry_team: str, stake: float) -> dict | None:
    """Find one exact runner/side/stake row in the inspected Matched Bets table."""
    def norm(value: str) -> str:
        return re.sub(r"[^a-z0-9]", "", str(value or "").lower())
    team=norm(entry_team)
    matching=[]
    for row in records:
        runner=norm(row.get("runner", ""))
        try:
            row_stake=float(row.get("stake", 0) or 0)
            row_odds=float(row.get("odds", 0) or 0)
        except (TypeError, ValueError):
            continue
        if (team and (runner==team or runner.startswith(team) or team.startswith(runner))
                and abs(row_stake-float(stake))<=0.011 and row_odds>1.0):
            matching.append(row)
    return matching[-1] if matching else None


def _new_exposure_position(before: list[dict], after: list[dict],
                           entry_team: str, stake: float) -> dict | None:
    """Detect a newly added matched row without treating live P&L changes as new bets.

    The row identity is match + side + runner + matched odds + stake. P&L is
    deliberately excluded because it can change as the market moves. Counter
    comparison preserves duplicate rows when a second identical order is added.
    """
    def identity(row: dict) -> str:
        key=str(row.get("orderKey") or "").strip()
        if key:
            return key
        try:
            return "|".join((
                re.sub(r"[^a-z0-9]", "", str(row.get("match", "")).lower()),
                str(row.get("side", "")).lower(),
                re.sub(r"[^a-z0-9]", "", str(row.get("runner", "")).lower()),
                f"{float(row.get('odds', 0)):.2f}",
                f"{float(row.get('stake', 0)):.2f}",
            ))
        except (TypeError, ValueError):
            return str(row.get("signature", ""))
    before_counts=Counter(identity(row) for row in before if identity(row))
    changed=[]
    for row in after:
        key=identity(row)
        if not key:
            continue
        if before_counts[key]>0:
            before_counts[key]-=1
        else:
            changed.append(row)
    def norm(value: str) -> str:
        return re.sub(r"[^a-z0-9]", "", str(value or "").lower())
    team=norm(entry_team)
    matches=[]
    for row in changed:
        runner=norm(row.get("runner", ""))
        try:
            row_stake=float(row.get("stake", 0) or 0)
            row_odds=float(row.get("odds", 0) or 0)
        except (TypeError, ValueError):
            continue
        if team and (runner==team or runner.startswith(team) or team.startswith(runner)) and abs(row_stake-float(stake))<=0.011 and row_odds>1.0:
            matches.append(row)
    return matches[-1] if matches else None

def _read_matched_bet_records(page, entry_team: str, stake: float,
                              expected_odds: float | None = None,
                              side: str | None = None,
                              match_name: str | None = None) -> list[dict]:
    """Read ProTrader's actual Matched Bets table using its inspected DOM.

    The supplied DevTools inspection shows .betTableData > h3.matchName,
    table.table > tbody.bb-4.back / tbody.bb-4.lay, and rows whose cells are
    runner, odds, stake, and P&L. This avoids confusing market tiles with bets.
    """
    script = r"""(({entryTeam, stake, expectedOdds, side, matchName}) => {
      const norm=s=>(s||'').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]/g,'');
      const visible=el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);return r.width>0&&r.height>0&&st.display!=='none'&&st.visibility!=='hidden'&&Number(st.opacity||1)>0;};
      const team=norm(entryTeam);
      const fixturePart=String(matchName||'').split(/[\\/|]/).pop().trim();
      const fixtureTeams=fixturePart.split(/\s+(?:v\s*\/\s*s|vs?\.?)\s+/i).map(norm).filter(Boolean);
      const teamMatches=s=>{const n=norm(s);return n===team||n.includes(team)||(team.length>=5&&team.includes(n));};
      // Match Bets headings show only the fixture, not the competition breadcrumb.
      const matchMatches=s=>{
        if(!matchName)return true;
        const n=norm(s);
        if(fixtureTeams.length===2)return fixtureTeams.every(t=>t.length>0&&n.includes(t));
        const fallback=norm(fixturePart);
        return fallback ? n.includes(fallback) : true;
      };
      const number=s=>{const t=(s||'').replace(/,/g,'').trim();const m=t.match(/^-?\s*₹?\s*(-?\d+(?:\.\d+)?)/);return m?Number(m[1]):null;};
      const records=[];
      const panels=[...document.querySelectorAll('.betTableData')].filter(visible);
      for(const panel of panels){
        const heading=panel.querySelector('h3.matchName');
        const headingText=(heading?.innerText||heading?.textContent||'').trim();
        if(!matchMatches(headingText))continue;
        const bodies=[...panel.querySelectorAll('table.table tbody')];
        for(const body of bodies){
          const cls=String(body.className||'').toLowerCase().split(/\s+/);
          const rowSide=cls.includes('back')?'back':(cls.includes('lay')?'lay':'');
          if(side&&rowSide!==side)continue;
          for(const tr of [...body.querySelectorAll(':scope > tr')]){
            if(!visible(tr))continue;
            const cells=[...tr.querySelectorAll(':scope > td')];
            if(cells.length<4)continue;
            const runner=(cells[0].innerText||cells[0].textContent||'').trim();
            const price=number(cells[1].innerText||cells[1].textContent||'');
            const rowStake=number(cells[2].innerText||cells[2].textContent||'');
            const pnl=(cells[3].innerText||cells[3].textContent||'').trim();
            if(!teamMatches(runner)||price===null||rowStake===null)continue;
            if(Math.abs(rowStake-Number(stake))>0.011)continue;
            if(expectedOdds!==null&&expectedOdds!==undefined&&Math.abs(price-Number(expectedOdds))>0.051)continue;
            const signature=[norm(headingText),rowSide,norm(runner),price.toFixed(2),rowStake.toFixed(2)].join('|');
            records.push({signature,match:headingText,side:rowSide,runner,price,stake:rowStake,pnl});
          }
        }
      }
      // Older site layouts may not expose .betTableData. Keep a narrow row
      // fallback, but require the requested side when it is available in DOM.
      if(!panels.length){
        const words=(entryTeam||'').toLowerCase().match(/[a-z0-9]+/g)||[];
        const required=words.filter(w=>w.length>=4);
        for(const el of document.querySelectorAll('tr,[role="row"]')){
          if(!visible(el))continue;
          const text=(el.innerText||el.textContent||'').replace(/\s+/g,' ').trim();
          const n=norm(text);
          if(!text||!required.every(w=>n.includes(w)))continue;
          const nums=(text.match(/\d+(?:\.\d+)?/g)||[]).map(Number);
          if(!nums.some(v=>Math.abs(v-Number(stake))<0.011))continue;
          const price=nums.find(v=>v>1&&v<1000&&(expectedOdds===null||expectedOdds===undefined||Math.abs(v-Number(expectedOdds))<=0.051));
          if(price===undefined)continue;
          const cls=String(el.className||'').toLowerCase();
          const rowSide=cls.includes('lay')?'lay':(cls.includes('back')?'back':'');
          if(side&&rowSide!==side)continue;
          const signature=[match,rowSide,team,price.toFixed(2),Number(stake).toFixed(2)].join('|');
          records.push({signature,match:matchName||'',side:rowSide,runner:entryTeam,price,stake:Number(stake),pnl:''});
        }
      }
      return records;
    })"""
    try:
        rows = page.evaluate(script, {
            "entryTeam": entry_team,
            "stake": float(stake),
            "expectedOdds": float(expected_odds) if expected_odds is not None else None,
            "side": side,
            "matchName": match_name,
        })
        return rows if isinstance(rows, list) else []
    except Exception as exc:
        log(f"MATCHED BET TABLE READ ERROR — {type(exc).__name__}: {exc}")
        return []


def _read_matched_bet_rows(page, entry_team: str, stake: float,
                           lay_odds: float | None = None,
                           side: str | None = None,
                           match_name: str | None = None) -> list[str]:
    """Return stable signatures from the inspected Matched Bets DOM."""
    records = _read_matched_bet_records(
        page, entry_team, stake, expected_odds=lay_odds,
        side=side, match_name=match_name,
    )
    return [str(row.get("signature", "")) for row in records if row.get("signature")]

def _new_matched_bet_rows(before: list[str], after: list[str]) -> list[str]:
    """Return rows added since the pre-submit snapshot, preserving duplicates."""
    return list((Counter(after) - Counter(before)).elements())




def _protrader_match_unavailable(page) -> tuple[bool, str]:
    """Detect explicit event/market-unavailable response; empty odds alone is not enough."""
    try:
        body = (page.locator("body").inner_text(timeout=1800) or "")[-12000:]
    except Exception:
        return False, ""
    patterns = (
        r"no\s+protection\b.{0,100}back\s+entries\s+available",
        r"no\s+protected\b.{0,100}back\s+entries\s+available",
        r"back\s+entries\s+available",
        r"(?:event|match|market)\s+(?:is\s+)?(?:not\s+available|closed|ended)",
    )
    for pattern in patterns:
        hit = re.search(pattern, body, re.I | re.S)
        if hit:
            return True, re.sub(r"\s+", " ", hit.group(0)).strip()
    return False, ""


def _wait_for_crex_match_completion(page, strategy, match_name) -> str:
    """Use CREX only for cricket; tennis has no CREX completion dependency."""
    if str(strategy.get("sport") or "cricket").casefold() == "tennis":
        # No CREX for tennis: require two independent explicit ProTrader unavailable
        # observations before closing the lifecycle as completed.
        confirmations = 0
        log("TENNIS EVENT UNAVAILABLE — confirming directly from ProTrader only; CREX is disabled for tennis.")
        while not page.is_closed():
            unavailable, detail = _protrader_match_unavailable(page)
            confirmations = confirmations + 1 if unavailable else 0
            log(f"TENNIS PROTRADER COMPLETION CHECK — {confirmations}/2; unavailable={unavailable}; detail={detail}")
            if confirmations >= 2:
                note = "Tennis match completed/unavailable — ProTrader explicitly reported the event unavailable in two consecutive checks. Entry matched; exit not executed."
                progress(strategy.get("match_key"), "match_completed", {
                    "completion_status": "ENTRY_MATCHED_EXIT_NOT_EXECUTED",
                    "completion_note": note, "match_format": "TENNIS"})
                log("TENNIS MATCH COMPLETED — " + note)
                return note
            page.wait_for_timeout(15000)
        return "Browser closed while confirming ProTrader tennis event completion."
    from engine.scraper import ProTraderScraper
    teams = (strategy.get("crex_team1", ""), strategy.get("crex_team2", ""))
    if not all(str(x).strip() for x in teams):
        note = "ProTrader event unavailable, but CREX team names are missing. Trade remains active and is NOT marked completed; manual review is required."
        log("MATCH COMPLETION CHECK BLOCKED — " + note)
        return note
    scraper = ProTraderScraper()
    scraper.start()
    missing_count = 0
    last_format = "UNKNOWN"
    try:
        log("PROTRADER EVENT UNAVAILABLE — checking CREX. Exit monitoring is paused until CREX confirms completion or the fixture is absent twice.")
        while not page.is_closed():
            state = scraper.fetch_crex_state(*teams)
            reason = str(state.get("reason", ""))
            if state.get("available"):
                missing_count = 0
                last_format = state.get("match_format", "UNKNOWN") or "UNKNOWN"
                over = state.get("current_over")
                innings = state.get("current_innings")
                log(f"CREX MATCH FOUND — format={last_format}; innings={innings}; over={over}; completed={state.get('match_completed')}; signal={state.get('completion_signal','')}")
                if state.get("match_completed"):
                    note = f"Match completed — CREX confirms {last_format} completion ({state.get('completion_signal') or 'result signal'}). ProTrader event unavailable; entry matched; exit not executed."
                    progress(strategy.get("match_key"), "match_completed", {"completion_status": "ENTRY_MATCHED_EXIT_NOT_EXECUTED", "completion_note": note, "match_format": last_format})
                    log("MATCH COMPLETED — " + note)
                    return note
            else:
                if "No CREX live card matched" in reason:
                    missing_count += 1
                    log(f"CREX FIXTURE ABSENT — confirmation {missing_count}/2; {reason}")
                    if missing_count >= 2:
                        note = "Match ended/unavailable on both sources — ProTrader event unavailable and CREX fixture absent in two checks. Entry matched; exit not executed."
                        progress(strategy.get("match_key"), "match_completed", {"completion_status": "ENTRY_MATCHED_EXIT_NOT_EXECUTED", "completion_note": note, "match_format": last_format})
                        log("MATCH COMPLETED / UNAVAILABLE ON BOTH SOURCES — " + note)
                        return note
                else:
                    log("CREX TEMPORARY FETCH ERROR — trade remains open; " + reason)
            page.wait_for_timeout(15000)
    finally:
        try: scraper.close()
        except Exception: pass
    return "Browser closed while waiting for CREX completion confirmation."


def monitor_exit_and_prepare_lay(page, strategy, match_name: str):
    """Watch the selected runner's LAY trigger and place a fixed-stake LAY.

    The exit stake is exactly the user-configured BACK stake. When the LAY
    trigger is valid, click the selected LAY quote and enter that quote plus
    five valid exchange ticks. Completion requires a newly visible matching
    row in Matched Bets.
    """
    # Use the actual runner confirmed by the BACK matched notification.
    # In Favorites mode entry_team may literally be "Favorites".
    entry_team = str(strategy.get("_entry_runner") or strategy.get("entry_team", "")).strip()
    exit_odds = float(strategy.get("exit_odds", 0) or 0)
    back_odds = float(strategy.get("_entry_odds", 0) or 0)
    back_stake = float(strategy.get("_entry_stake", 0) or 0)
    # Retry batches are bounded for diagnostics, but the outer browser-side
    # watch immediately starts another batch while the LAY trigger remains valid.
    max_attempts = max(1, min(int(strategy.get("exit_retry_attempts", strategy.get("entry_retry_attempts", 30)) or 30), 100))
    if not entry_team or exit_odds <= 1 or back_odds <= 1 or back_stake <= 0:
        raise RuntimeError(f"Cannot start exit monitor: team={entry_team!r}, exit_odds={exit_odds}, entry_odds={back_odds}, entry_stake={back_stake}")
    minimum_lay_stake = 50.0
    if back_stake < minimum_lay_stake:
        log(f"EXIT NOT SUBMITTED — configured stake ₹{back_stake:.2f} is below the ₹{minimum_lay_stake:.2f} minimum; stake will not be raised or reduced automatically.")
        return f"EXIT NOT SUBMITTED — configured stake must be at least ₹{minimum_lay_stake:.2f}; no amount was changed."
    lay_stake = round(back_stake, 2)

    progress(strategy.get("match_key"), "exit_monitoring_started")
    log(f"EXIT MONITOR STARTED — runner={entry_team}, confirmed BACK quote={back_odds:.2f}, fixed LAY stake=₹{lay_stake:.2f} (same as configured stake; minimum ₹{minimum_lay_stake:.2f}), first visible LAY trigger <= {exit_odds:.2f}; 10s near-trigger / 40s normal polling")
    log("EXIT WATCH STATE — active browser-side loop; every quote read, selector failure, retry, and submit outcome is logged below.")
    if exit_odds >= back_odds:
        log("EXIT TARGET WARNING — configured exit odds are not below recorded BACK entry odds; review risk before enabling automatic execution.")

    read_and_maybe_click = r"""(({entryTeam, exitOdds, click}) => {
      const norm=s=>(s||'').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]/g,'');
      const wanted=norm(String(entryTeam||'').trim().split(/\n|\r/)[0]);
      const visible=el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);return r.width>0&&r.height>0&&st.display!=='none'&&st.visibility!=='hidden'&&Number(st.opacity||1)>0;};
      // Locate the actual two-runner Match Odds card rather than assuming
      // #fullMarketBetsWrap is always the active/visible market wrapper.
      // Multiple cards can contain the same team name; never use a global
      // runner match as authority for placing a LAY.
      const sections=[...new Set([
        document.querySelector('#fullMarketBetsWrap'),
        ...[...document.querySelectorAll('.sportsCardRow')].filter(x=>
          /match\s*odds/i.test(x.querySelector('.sportName')?.innerText||''))
      ].filter(Boolean))];
      const cards=[];
      for(const section of sections){
        const markets=[...section.querySelectorAll('.marketOdd')].filter(visible);
        for(const market of markets){
          const labels=[...market.querySelectorAll('.runnerName')].filter(visible);
          // Same two-runner market invariant used by the successful BACK entry.
          if(labels.length!==2)continue;
          const matching=labels.filter(el=>{const got=norm((el.innerText||el.textContent||'').trim().split(/\n|\r/)[0]);return got===wanted||(wanted.length>=5&&got.startsWith(wanted))||(got.length>=5&&wanted.startsWith(got));});
          if(matching.length!==1)continue;
          // A card reached through two overlapping wrappers is still one card.
          if(!cards.some(c=>c.market===market))cards.push({market,label:matching[0]});
        }
      }
      if(cards.length!==1)return {ok:false,
        reason:cards.length?'Selected runner appears in multiple two-runner Match Odds cards':'Selected runner not uniquely found in a two-runner Match Odds card',
        matchOddsSections:sections.length,
        twoRunnerCards:[...new Set(sections.flatMap(s=>[...s.querySelectorAll('.marketOdd')].filter(visible).filter(m=>[...m.querySelectorAll('.runnerName')].filter(visible).length===2)))].length,
        matchingCards:cards.length,
        visibleRunnerLabels:[...document.querySelectorAll('.runnerName')].filter(visible).slice(0,12).map(x=>(x.innerText||x.textContent||'').trim().split(/\n|\r/)[0])
      };
      const market=cards[0].market;
      const label=cards[0].label;
      let row=null, rowMethod='';
      // ProTrader has changed the wrapper nesting several times. Walk outward
      // from the exact runner label and map its index to the corresponding
      // runnerOdds row; also accept a single-row oddsListing wrapper.
      for(let p=label,depth=0;p&&p!==document.body&&depth<12;depth++,p=p.parentElement){
        if(!market.contains(p))break;
        const rows=[...p.querySelectorAll('ul.oddsRow.runnerOdds, .oddsRow.runnerOdds')].filter(visible);
        if(!rows.length)continue;
        const names=[...p.querySelectorAll('.runnerName')].filter(visible);
        const idx=names.indexOf(label);
        if(rows.length===1){row=rows[0];rowMethod='single-row-ancestor';break;}
        if(idx>=0&&idx<rows.length){row=rows[idx];rowMethod='runner-index-in-common-ancestor';break;}
      }
      if(!row){
        const listing=label.closest('.oddsListing, .oddsList, .marketOdd');
        if(listing&&market.contains(listing)){
          const rows=[...listing.querySelectorAll('ul.oddsRow.runnerOdds, .oddsRow.runnerOdds')].filter(visible);
          const names=[...listing.querySelectorAll('.runnerName')].filter(visible);
          const idx=names.indexOf(label);
          if(rows.length===1){row=rows[0];rowMethod='listing-single-row';}
          else if(idx>=0&&idx<rows.length){row=rows[idx];rowMethod='listing-runner-index';}
        }
      }
      if(!row)return {ok:false,reason:'Selected runner odds row not found after ancestor/listing scan'};
      const visibleLays=[...row.querySelectorAll('li.lay')].filter(visible);
      const visibleBacks=[...row.querySelectorAll('li.back')].filter(visible);
      if(!visibleLays.length)return {ok:false,reason:'Selected runner row found but no visible LAY cells exist',rowMethod};
      const parsePrice=el=>{const t=(el.innerText||el.textContent||'').trim();const m=t.match(/(?:^|\s)([1-9]\d{0,2}(?:\.\d{1,3})?)(?:\s|$)/);return m?Number(m[1]):null;};
      // Empty/SUSPENDED cells are visible in some market states but are not prices.
      const target=visibleLays.find(el=>parsePrice(el)!==null);
      if(!target)return {ok:false,reason:'Visible LAY cells exist but all are empty or suspended',rowMethod,layTexts:visibleLays.slice(0,4).map(el=>(el.innerText||el.textContent||'').trim())};
      const backPrices=visibleBacks.map(parsePrice).filter(v=>v!==null);
      // BACK tiles are shown low-to-high; the highest numeric BACK is the
      // best bid and is the crossing price for an immediately executable LAY.
      const bestBack=backPrices.length?Math.max(...backPrices):null;
      const txt=(target.innerText||target.textContent||'').trim();
      const price=parsePrice(target);
      if(click){
        // Re-read both sides immediately before opening the LAY slip.
        if(price>exitOdds)return {ok:false,outside:true,price,bestBack,reason:'Fresh first visible LAY moved above exit trigger before click',rowMethod};
        if(bestBack===null)return {ok:false,reason:'No numeric BACK quote is visible to price an executable LAY',price,rowMethod};
        target.click();
      }
      return {ok:true,price,bestBack,text:txt,runner:(label.innerText||'').trim(),triggered:price<=exitOdds,rowMethod,layCount:visibleLays.length,validLayCount:visibleLays.filter(el=>parsePrice(el)!==null).length,backCount:visibleBacks.length};
    })"""

    while not page.is_closed():
        try:
            unavailable, unavailable_text = _protrader_match_unavailable(page)
            if unavailable:
                log("PROTRADER MATCH UNAVAILABLE SIGNAL — " + unavailable_text)
                return _wait_for_crex_match_completion(page, strategy, match_name)
            info=page.evaluate(read_and_maybe_click, {"entryTeam":entry_team,"exitOdds":exit_odds,"click":False})
            if not info.get("ok"):
                log("EXIT WATCH — " + str(info.get("reason","LAY odds unavailable")) + " | selector diagnostic=" + json.dumps(info,ensure_ascii=False))
                # DOM rows can briefly disappear during live market refresh;
                # re-resolve the exact selected runner shortly instead of
                # sleeping a full 40s with no quote available.
                page.wait_for_timeout(2000)
                continue
            lay_price=float(info["price"])
            log(f"EXIT WATCH — selected runner={info.get('runner')}; first visible LAY={lay_price:.2f}; trigger <= {exit_odds:.2f}; row={info.get('rowMethod')}; visible LAY cells={info.get('layCount')}; valid prices={info.get('validLayCount')}")
            if lay_price > exit_odds:
                poll=adaptive_poll_seconds(lay_price, exit_odds, None, 5)
                log(f"EXIT NOT YET IN RANGE — first LAY={lay_price:.2f}, target={exit_odds:.2f}; next browser check in {poll}s")
                page.wait_for_timeout(poll*1000)
                continue

            # Trigger reached. Retry immediately in this browser process while
            # the fresh first numeric visible LAY quote remains at/below target.
            log(f"EXIT TARGET REACHED — first numeric visible LAY={lay_price:.2f} <= configured exit {exit_odds:.2f}; starting immediate LAY attempt sequence.")
            for attempt in range(1,max_attempts+1):
                clicked=page.evaluate(read_and_maybe_click,{"entryTeam":entry_team,"exitOdds":exit_odds,"click":True})
                log(f"EXIT ATTEMPT {attempt}/{max_attempts} — " + json.dumps(clicked,ensure_ascii=False))
                if not clicked.get("ok"):
                    fresh=float(clicked.get("price") or lay_price)
                    if clicked.get("outside"):
                        poll=adaptive_poll_seconds(fresh,exit_odds,None,5)
                        log(f"EXIT RETRY PAUSED — quote left trigger range; resume normal adaptive monitoring in {poll}s")
                        page.wait_for_timeout(poll*1000)
                        break
                    page.wait_for_timeout(250)
                    continue

                actual_lay=float(clicked["price"])
                # User-requested execution buffer: click the selected LAY quote,
                # then enter that exact quote plus five valid exchange ticks.
                lay_order_price=adjust_odds_by_ticks(actual_lay, 7, +1)
                log(f"EXIT CONDITION CONFIRMED — selected LAY quote {actual_lay:.2f} <= trigger {exit_odds:.2f}; submitting LAY at selected LAY +7 valid ticks = {lay_order_price:.2f}.")
                lay_stake=round(back_stake, 2)  # exact user-configured stake; never auto-size it
                stake_input=page.locator("#bet-stake-0")
                stake_input.wait_for(state="visible",timeout=8000)
                slip_odds=page.locator("#bet-slip-0")
                if slip_odds.count()!=1: raise RuntimeError("LAY selected but Bet Slip odds field #bet-slip-0 was not uniquely found")
                slip_odds.fill(f"{lay_order_price:.2f}")
                page.wait_for_timeout(120)
                slip_price=float((slip_odds.input_value() or "0").strip())
                if abs(slip_price-lay_order_price)>0.0001: raise RuntimeError(f"Executable LAY odds verification failed: expected {lay_order_price:.2f}, slip shows {slip_price:.2f}")
                stake_input.fill(f"{lay_stake:.2f}")
                page.wait_for_timeout(120)
                filled=float((stake_input.input_value() or "0").strip())
                if abs(filled-lay_stake)>0.0001: raise RuntimeError(f"Fixed LAY stake verification failed: expected exactly configured ₹{lay_stake:.2f}, slip shows {filled:.2f}")
                exposure_before=_read_exposure_records(page, match_name, side="lay")
                try:
                    body_before_submit=page.locator("body").inner_text(timeout=2500)
                except Exception:
                    body_before_submit=""
                log(f"EXIT PRE-SUBMIT SNAPSHOT — inspected LAY P&L rows for fixture={len(exposure_before)}")
                place_btn=page.locator("#oddBets")
                if place_btn.count()!=1 or not place_btn.is_visible() or not place_btn.is_enabled():
                    raise RuntimeError("LAY Place Bet button is not uniquely visible and enabled")
                log(f"EXIT LAY SUBMIT — selected LAY={actual_lay:.2f}; executable LAY price=selected LAY +7 valid ticks={lay_order_price:.2f}; fixed configured stake=₹{filled:.2f}")
                place_btn.click()
                # Require a changed green/red outcome P&L matrix for the same
                # fixture, runner, and exact configured stake.
                verify_deadline=time.monotonic()+12.0
                added_rows=[]
                reject=None
                body=""
                while time.monotonic()<verify_deadline and not page.is_closed():
                    page.wait_for_timeout(700)
                    try:
                        body_after_submit=page.locator("body").inner_text(timeout=2500)
                    except Exception:
                        body_after_submit=""
                    toast_confirmation=_new_lay_matched_confirmation(body_before_submit, body_after_submit, entry_team, filled)
                    if toast_confirmation:
                        strategy["_exit_odds"]=float(toast_confirmation["odds"])
                        strategy["_exit_stake"]=float(toast_confirmation["stake"])
                        log("EXIT LAY CONFIRMED BY NEW PROTRADER BET-MATCHED TOAST — " + json.dumps(toast_confirmation, ensure_ascii=False))
                        progress(strategy.get("match_key"), "exit_taken", {"exit_team": toast_confirmation["runner"], "exit_odds": strategy["_exit_odds"], "exit_stake": strategy["_exit_stake"]})
                        return f"EXIT LAY MATCH CONFIRMED — {entry_team} @ {strategy['_exit_odds']:.2f}; stake ₹{strategy['_exit_stake']:.2f}"
                    exposure_after=_read_exposure_records(page, match_name, side="lay")
                    matched_record=_new_exposure_position(exposure_before, exposure_after, entry_team, filled)
                    if matched_record:
                        strategy["_exit_odds"]=float(matched_record.get("odds") or lay_order_price)
                        strategy["_exit_stake"]=float(matched_record.get("stake") or filled)
                        log(f"EXIT LAY CONFIRMED BY GREEN/RED P&L MATRIX — {entry_team} | trigger LAY={actual_lay:.2f} | submitted price={strategy['_exit_odds']:.2f} | fixed stake=₹{strategy['_exit_stake']:.2f} | P&L={matched_record.get('pnlText','')!r} | class={matched_record.get('pnlClass','')!r}")
                        progress(strategy.get("match_key"), "exit_taken", {"exit_team": entry_team, "exit_odds": strategy["_exit_odds"], "exit_stake": strategy["_exit_stake"]})
                        return f"EXIT LAY MATCH CONFIRMED — {entry_team} @ {strategy['_exit_odds']:.2f}; stake ₹{strategy['_exit_stake']:.2f}"
                    body=(page.locator("body").inner_text(timeout=2500) or "")[-7000:]
                    slip_message=_read_bet_slip_status_text(page)
                    reject=_is_order_rejection_text(slip_message)
                    if reject:
                        break
                slip_open=_bet_slip_form_open(page)
                try:
                    current_stake=(stake_input.input_value() or "").strip() if slip_open else ""
                except Exception:
                    current_stake=""
                if reject or (slip_open and current_stake and current_stake not in ("0","0.00")):
                    log(f"EXIT LAY NOT MATCHED — attempt={attempt}; explicit_rejection={bool(reject)}; slip_open={slip_open}; response={slip_message[-500:]!r}; current_stake={current_stake!r}")
                    if slip_open and not _cancel_entry_slip(page):
                        return "EXIT RETRY STOPPED — unmatched LAY slip could not be safely cancelled; inspect Matched Bets before continuing."
                    # Check once more after clearing the slip so a delayed accepted
                    # LAY cannot be followed by a duplicate submission.
                    late_deadline=time.monotonic()+2.0
                    late_record=None
                    while time.monotonic()<late_deadline and not page.is_closed():
                        page.wait_for_timeout(250)
                        exposure_after=_read_exposure_records(page, match_name, side="lay")
                        late_record=_new_exposure_position(exposure_before, exposure_after, entry_team, filled)
                        if late_record:
                            break
                    if late_record:
                        strategy["_exit_odds"]=float(late_record.get("odds") or lay_order_price)
                        strategy["_exit_stake"]=float(late_record.get("stake") or filled)
                        log(f"EXIT LATE MATCH CONFIRMATION — accepted LAY found after clearing/rejection; retry blocked: {late_record.get('signature','')}")
                        progress(strategy.get("match_key"), "exit_taken", {"exit_team": entry_team, "exit_odds": strategy["_exit_odds"], "exit_stake": strategy["_exit_stake"]})
                        return f"EXIT LAY MATCH CONFIRMED — {entry_team} @ {strategy['_exit_odds']:.2f}; stake ₹{strategy['_exit_stake']:.2f}"
                    if attempt < max_attempts:
                        page.wait_for_timeout(300)
                        continue
                    return f"EXIT RETRY LIMIT REACHED ({max_attempts}); no matched LAY row was found."
                # A cleared slip without a matched row and without an explicit
                # rejection is ambiguous. Do not risk a duplicate LAY.
                log(f"EXIT LAY SUBMISSION UNCERTAIN — no new LAY row after 12s; slip_open={slip_open}; current_stake={current_stake!r}; response={slip_message[-500:]!r}; no duplicate LAY will be sent.")
                return "EXIT LAY SUBMITTED BUT NOT MATCH-VERIFIED — no matching LAY row or explicit rejection; inspect Matched Bets before retrying."
            else:
                log(f"EXIT RETRY BATCH FINISHED ({max_attempts}); fresh browser check continues without 40s backend round-trip")
                page.wait_for_timeout(200)
        except Exception as exc:
            log(f"EXIT WATCH ERROR — {type(exc).__name__}: {exc}")
            page.wait_for_timeout(1000)
    return "Browser closed before exit LAY matched."

def open_selected_fixture_by_name(page, match_name: str):
    """Open the exact selected ProTrader fixture using its clickable row ancestor.

    ProTrader's live list is a SPA. The visible team text can be nested in a
    SPAN/DIV while the click handler lives several ancestors higher. Clicking
    only the shortest text node can therefore appear to do nothing. This
    selector searches both team names, climbs to the nearest interactive or
    match-like ancestor, captures any event-detail link, and retries once if
    the authenticated match list has not rendered yet.
    """
    parts = split_fixture_teams(match_name)
    if len(parts) != 2:
        raise RuntimeError(f"Cannot split selected fixture into two teams: {match_name!r}")
    first, second = (normalize_team(x) for x in parts)
    if not first or not second:
        raise RuntimeError(f"Selected fixture has incomplete team names: {match_name!r}")
    log(f"Fixture matching tokens: first='{first}', second='{second}'")

    result = None
    for attempt in range(2):
        try:
            result = page.evaluate(r"""(({first, second}) => {
              const norm = s => (s || '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]/g, '');
              const visible = el => {
                const r = el.getBoundingClientRect(), st = getComputedStyle(el);
                return r.width > 0 && r.height > 0 && st.display !== 'none' && st.visibility !== 'hidden';
              };
              const contains = (actual, wanted) => actual.includes(wanted) ||
                (wanted.length >= 8 && actual.startsWith(wanted)) ||
                (wanted.length >= 8 && wanted.startsWith(actual));
              const all = [...document.querySelectorAll('a,button,[role="button"],li,tr,article,div,span')];
              const candidates = [];
              for (const el of all) {
                if (!visible(el)) continue;
                const raw = (el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ');
                if (!raw || raw.length > 700) continue;
                const compact = norm(raw);
                if (!contains(compact, first) || !contains(compact, second)) continue;

                // Walk upward: Angular/SPA click handlers often live on a DIV
                // that is not an anchor or button.
                let clickable = null;
                for (let node = el, depth = 0; depth < 9 && node; depth++, node = node.parentElement) {
                  if (!visible(node)) continue;
                  const tag = node.tagName;
                  const cls = String(node.className || '').toLowerCase();
                  const role = node.getAttribute('role') || '';
                  const style = getComputedStyle(node);
                  const interactive = tag === 'A' || tag === 'BUTTON' || role === 'button' ||
                    node.hasAttribute('onclick') || style.cursor === 'pointer';
                  const rowLike = /match|event|fixture|sports|inplay|market|row|card/.test(cls);
                  if (interactive || rowLike) { clickable = node; break; }
                }
                if (!clickable) clickable = el;

                const link = clickable.matches('a[href]') ? clickable :
                  clickable.querySelector('a[href*="event-detail"]');
                const href = link ? (link.href || link.getAttribute('href') || '') : '';
                const clickableText = (clickable.innerText || clickable.textContent || '').trim().replace(/\s+/g, ' ');
                candidates.push({clickable, text: clickableText, href,
                  score: clickableText.length + (clickable === el ? 100 : 0)});
              }
              candidates.sort((a, b) => a.score - b.score);
              if (!candidates.length) {
                return {ok:false, reason:'No visible ProTrader row contains both selected team names',
                  url:location.href, title:document.title,
                  body:(document.body?.innerText || '').slice(0, 1800)};
              }
              const chosen = candidates[0];
              const target = chosen.clickable;
              const before = location.href;
              const details = {tag:target.tagName, cls:String(target.className || ''),
                text:chosen.text.slice(0, 400), href:chosen.href, before};
              target.scrollIntoView({block:'center', inline:'nearest'});
              target.click();
              return {ok:true, method:'team-pair-clickable-ancestor', ...details};
            })""", {"first": first, "second": second})
        except Exception as exc:
            log(f"Fixture DOM scan attempt {attempt + 1} failed: {type(exc).__name__}: {exc}")
            result = {"ok": False, "reason": f"DOM scan failed: {type(exc).__name__}: {exc}", "url": page.url}

        if result and result.get("ok"):
            break
        log("FIXTURE SCAN DIAGNOSTIC: " + json.dumps(result or {}, ensure_ascii=False, default=str))
        if attempt == 0:
            log("Selected fixture not identified yet; waiting 2 seconds and retrying authenticated match list.")
            page.wait_for_timeout(2000)

    if not result or not result.get("ok"):
        details = result or {}
        log("FIXTURE MATCH FAILED: " + json.dumps(details, ensure_ascii=False, default=str))
        reason = details.get("reason", "Could not identify selected fixture")
        raise RuntimeError(f"{reason} for {match_name}; URL={details.get('url', page.url)}")

    log("FIXTURE ROW CLICKED: " + json.dumps({k: v for k, v in result.items() if k != "ok"}, ensure_ascii=False, default=str))
    href = (result.get("href") or "").strip()
    if href:
        from urllib.parse import urlparse, urljoin
        candidate = urljoin(page.url, href)
        parsed = urlparse(candidate)
        if (parsed.scheme in ("http", "https") and
                parsed.netloc.casefold().endswith("protrader247.com") and
                "/event-detail/" in parsed.path.casefold()):
            log("Opening event-detail link found inside selected fixture row: " + candidate)
            page.goto(candidate, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(1800)
            log("Selected fixture event-detail URL loaded: " + page.url)
            return page.url

    before = result.get("before") or page.url
    for attempt in range(30):
        page.wait_for_timeout(500)
        current = page.url
        if "/event-detail/" in current.casefold():
            log("Selected fixture opened event-detail URL: " + current)
            return current
        try:
            runner_text = " ".join(page.locator(".runnerName").all_inner_texts())
            if row_matches_fixture(runner_text, match_name):
                log("Selected fixture event page confirmed by runner names: " + runner_text[:500])
                return current
        except Exception as exc:
            if attempt in (0, 9, 19):
                log(f"Runner-name verification not ready (attempt {attempt + 1}): {type(exc).__name__}: {exc}")
        # SPA versions may retain /sport in the address bar. Confirm the event
        # panel from both team labels plus the known runner/market DOM structure.
        try:
            body = page.locator("body").inner_text(timeout=1200)
            body_norm = normalize_team(body)
            names = page.locator(".marketOdd .runnerName, .runnerName").all_inner_texts()
            names_norm = normalize_team(" ".join(names))
            market_rows = page.locator(".marketOdd .oddsRow.runnerOdds, .oddsRow.runnerOdds").count()
            if all(token in body_norm for token in (first, second)) and market_rows > 0 and names_norm:
                log("Selected fixture market panel detected in SPA view; runner labels and odds rows are present.")
                return current
        except Exception as exc:
            if attempt in (0, 9, 19):
                log(f"SPA event-panel verification not ready (attempt {attempt + 1}): {type(exc).__name__}: {exc}")

    try:
        page_text = page.locator("body").inner_text(timeout=2000)[:1200]
    except Exception:
        page_text = "<body text unavailable>"
    raise RuntimeError(
        "Clicked the selected fixture row, but ProTrader did not expose its event page/market. "
        f"Before URL={before}; current URL={page.url}; row={result.get('text', '')[:250]!r}; "
        f"page text={page_text!r}"
    )



def select_protrader_sport(page, sport: str, match_name: str = ""):
    """Activate the requested top-level ProTrader sport before opening a fixture.

    The read-only scraper has its own browser and tab state. Scheduled trading
    launches a fresh authenticated browser, so it must independently switch
    from the site's default Cricket view to Tennis when the saved strategy is
    a tennis match.
    """
    sport_key = str(sport or "cricket").strip().casefold()
    if sport_key not in ("cricket", "tennis"):
        raise RuntimeError(f"Unsupported ProTrader sport: {sport!r}")
    if sport_key == "cricket":
        log("SPORT SELECTION — Cricket requested; retaining ProTrader's Cricket view.")
        return

    log("SPORT SELECTION — Tennis requested; switching ProTrader from its default Cricket view.")
    selectors = ["li#Tennis a", "#Tennis a", "li#Tennis"]
    last_error = None
    for selector in selectors:
        try:
            target = page.locator(selector).first
            target.wait_for(state="visible", timeout=7000)
            target.scroll_into_view_if_needed(timeout=3000)
            target.click(timeout=7000)
            page.wait_for_timeout(900)
            # Angular updates the selected sport asynchronously. Require the
            # Tennis navigation item to become active before searching rows.
            page.wait_for_function("""() => {
              const li = document.querySelector('li#Tennis');
              const a = li?.querySelector('a');
              if (!li || !a) return false;
              const cls = `${li.className || ''} ${a.className || ''}`.toLowerCase();
              return cls.split(/\\s+/).includes('active') || a.getAttribute('aria-selected') === 'true';
            }""", timeout=9000)
            log(f"SPORT SELECTION CONFIRMED — Tennis is active using selector {selector!r}.")
            break
        except Exception as exc:
            last_error = exc
            log(f"Tennis tab selector {selector!r} did not confirm activation: {type(exc).__name__}: {exc}")
    else:
        try:
            body = page.locator("body").inner_text(timeout=2000)[:1800]
        except Exception:
            body = "<page text unavailable>"
        raise RuntimeError(
            "Could not switch ProTrader to Tennis before fixture selection. "
            f"URL={page.url}; last_error={type(last_error).__name__ if last_error else 'unknown'}: "
            f"{last_error}; page text={body!r}"
        )

    # Do not silently continue against the Cricket fixture list. Wait for the
    # requested tennis fixture to be present in the refreshed list when the
    # caller has its team names. A scraped event URL can still be opened below
    # if the site does not render the name in the list text.
    if match_name:
        tokens = [normalize_team(x) for x in split_fixture_teams(match_name)]
        tokens = [x for x in tokens if x]
        if len(tokens) == 2:
            try:
                page.wait_for_function("""wanted => {
                  const norm = s => (s || '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]/g, '');
                  const body = norm(document.body?.innerText || '');
                  return wanted.every(token => body.includes(token));
                }""", arg=tokens, timeout=10000)
                log("TENNIS FIXTURE LIST CONFIRMED — both selected player names are visible after sport switch.")
            except Exception:
                log("TENNIS FIXTURE LIST NOTE — selected names are not visible in current body text; event URL/fallback matching will validate the fixture.")


def open_match_for_review(match_url: str, match_name: str, strategy=None):
    """Open ProTrader, authenticate, open selected event, and prepare the Bet Slip.

    The final Place Bet action remains a human confirmation checkpoint.
    """
    strategy = strategy or {}
    base_url = os.getenv("PROTRADER_LOGIN_URL", "https://protrader247.com/sport").strip()
    pw = browser = context = page = None
    debug_dir = None
    debug_record = None
    try:
        log(f"SCHEDULE TRIGGERED for {match_name}")
        log("Waiting 2 seconds before browser launch")
        time.sleep(2)
        log("STEP 1/5 — starting Playwright")
        pw = sync_playwright().start()
        log(f"STEP 2/5 — launching {'headless' if _headless_mode() else 'visible'} Chromium")
        browser = pw.chromium.launch(headless=_headless_mode(), slow_mo=0 if _headless_mode() else 100, proxy=playwright_proxy())
        context = browser.new_context(viewport={"width":1440,"height":950})
        page = context.new_page()
        debug_dir, debug_record = _start_debug_capture(page, match_name)
        log(f"CLOUD DEBUG ARTIFACT DIRECTORY: {debug_dir}")
        page.set_default_timeout(15000)
        log(f"STEP 3/5 — opening ProTrader247: {base_url}")
        page.goto(base_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        log(f"ProTrader247 page opened. Current URL: {page.url}")
        _save_debug_screenshot(page, debug_dir, "01_site_opened", debug_record)
        dismiss_popups(page)
        log("STEP 4/5 — starting login flow")
        _save_debug_screenshot(page, debug_dir, "02_before_login", debug_record)
        login(page)
        _save_debug_screenshot(page, debug_dir, "03_after_login", debug_record)
        for attempt in range(6):
            page.wait_for_timeout(700)
            dismiss_popups(page)

        # The scraper and trade runner use separate browser sessions. Always
        # activate the sport in this authenticated session too; ProTrader opens
        # on Cricket by default even for a scheduled Tennis strategy.
        select_protrader_sport(page, strategy.get("sport", "cricket"), match_name)

        # Navigate to the exact event URL supplied by the match scraper.
        event_url = (match_url or strategy.get("source_url") or strategy.get("url") or "").strip()
        valid_event_url = False
        if event_url:
            from urllib.parse import urlparse
            parsed = urlparse(event_url)
            valid_event_url = (
                parsed.scheme in ("http", "https")
                and parsed.netloc.casefold().endswith("protrader247.com")
                and "/event-detail/" in parsed.path.casefold()
            )
            if valid_event_url:
                log(f"STEP 5/5 — opening stored event-detail URL: {event_url}")
                page.goto(event_url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(1800)
            else:
                log(
                    "Stored match link is not an event-detail URL "
                    f"({event_url}); falling back to fixture-name matching."
                )

        if not valid_event_url:
            log("STEP 5/5 — finding the selected fixture by both team names / unique first team.")
            open_selected_fixture_by_name(page, match_name)

        log(f"Selected match page ready: {page.url}")
        _save_debug_screenshot(page, debug_dir, "04_match_opened", debug_record)
        # Site promotions may load after the event page. Retry for a short
        # settling window and report explicitly whether an overlay was closed.
        popup_closed = False
        for attempt in range(3):
            if dismiss_popups(page):
                popup_closed = True
                break
            page.wait_for_timeout(350)
        if popup_closed:
            log("EVENT PAGE POPUP HANDLING: at least one overlay was closed.")
        else:
            log("EVENT PAGE POPUP HANDLING: no visible dismissible popup; continuing immediately.")
        try:
            runner_names = page.locator(".runnerName").all_inner_texts()
            log("Visible runner names: " + json.dumps(runner_names[:20], ensure_ascii=False))
        except Exception as inspect_exc:
            runner_names = []
            log(f"Runner-name diagnostic unavailable: {type(inspect_exc).__name__}: {inspect_exc}")

        expected_tokens = fixture_tokens(match_name)
        observed = normalize_team(" ".join(runner_names))
        header_text = ""
        try:
            header_text = page.locator("body").inner_text(timeout=2500)[:3500]
        except Exception:
            pass
        header_norm = normalize_team(header_text)
        if valid_event_url:
            # Exact event URL came from the selected fixture row in the scraper.
            # The detail page uses different team-label markup; .runnerName can be empty.
            log(f"TRUSTED SCRAPED EVENT URL for selected fixture: {event_url}")
            if expected_tokens and all(token in header_norm for token in expected_tokens):
                log("Fixture breadcrumb confirms both scheduled teams.")
            else:
                log("Breadcrumb did not expose both names; retaining exact event URL captured from selected match card.")
        elif len(expected_tokens) == 2 and not all(token in header_norm for token in expected_tokens):
            raise RuntimeError(
                "Could not verify opened fixture from page heading. "
                f"Expected teams={expected_tokens}; URL={page.url}; "
                f"page text sample={header_text[:500]!r}"
            )
        else:
            log("SELECTED FIXTURE VERIFIED from page heading.")
        log("Browser is authenticated and on the selected fixture. Watching the selected team's fresh third BACK price and retrying immediately on explicit price rejection.")
        match_key = str(strategy.get("match_key") or "")
        prior_progress = get_trade_progress(match_key) if match_key else {}
        # V73 restores V70's direct execution flow: the service launches this
        # runner only after monitoring confirms the configured innings/over gate.
        # Do not add a second CREX wait loop here; it can block entry/exit flow.
        # If the strategy is edited after entry, keep the original matched
        # amount for the hedge. The new form value must never resize an open
        # position or make the existing position invisible to the edit guard.
        existing_stake = float(prior_progress.get("entry_stake") or strategy.get("stake", 0) or 0)
        if prior_progress.get("exit_taken") or prior_progress.get("match_completed"):
            log("TRADE ALREADY COMPLETED — persisted matched-exit or match-completion milestone found; edit/relaunch will not create another BACK or LAY entry.")
            result = "TRADE ALREADY CLOSED"
        else:
            # The user's inspected green/red P&L matrix is the source of truth.
            # On edit/relaunch, inspect it BEFORE clicking any BACK quote.
            back_rows = _read_exposure_records(page, match_name, side="back")
            lay_rows = _read_exposure_records(page, match_name, side="lay")
            existing_back = _find_exposure_position(back_rows, str(strategy.get("entry_team", "")), existing_stake)
            existing_lay = _find_exposure_position(lay_rows, str(strategy.get("entry_team", "")), existing_stake)
            if existing_lay:
                if existing_back:
                    progress(match_key, "entry_taken", {"entry_team": existing_back.get("runner") or strategy.get("entry_team", ""), "entry_odds": existing_back.get("odds"), "entry_stake": existing_back.get("stake")})
                progress(match_key, "exit_monitoring_started")
                progress(match_key, "exit_taken", {"exit_team": existing_lay.get("runner") or strategy.get("entry_team", ""), "exit_odds": existing_lay.get("odds"), "exit_stake": existing_lay.get("stake")})
                log("EDIT/RESTART PREFLIGHT — matching LAY P&L exposure already exists; trade is closed and no new BACK or LAY will be submitted.")
                result = "TRADE ALREADY CLOSED"
            elif existing_back:
                strategy["_entry_odds"] = float(existing_back.get("odds") or 0)
                strategy["_entry_stake"] = float(existing_back.get("stake") or 0)
                strategy["_entry_runner"] = existing_back.get("runner") or strategy.get("entry_team", "")
                strategy["stake"] = strategy["_entry_stake"]
                progress(match_key, "entry_taken", {"entry_team": strategy["_entry_runner"], "entry_odds": strategy["_entry_odds"], "entry_stake": strategy["_entry_stake"]})
                log(f"EDIT/RESTART PREFLIGHT — existing BACK exposure found in green/red P&L matrix; skipping BACK entry and resuming exit only: {existing_back.get('signature','')}")
                result = "PLACE BET CONFIRMED — existing BACK position; resume exit monitoring"
            elif prior_progress.get("entry_taken"):
                log("PERSISTED ENTRY EXISTS BUT CURRENT BACK P&L ROW WAS NOT FOUND — refusing a second BACK entry; inspect market/P&L DOM before resuming.")
                result = "ENTRY EXISTS IN HISTORY BUT CURRENT P&L NOT VERIFIED — duplicate entry blocked"
            else:
                progress(match_key, "entry_monitoring_started")
                result = ""
        if result.startswith("PLACE BET CONFIRMED"):
            progress(match_key, "entry_taken", {"entry_team": strategy.get("_entry_runner") or strategy.get("entry_team", ""), "entry_odds": strategy.get("_entry_odds"), "entry_stake": strategy.get("_entry_stake")})
            log("ENTRY TAKEN — green/red P&L matrix confirms BACK; exit monitoring starts now.")
            exit_result = monitor_exit_and_prepare_lay(page, strategy, match_name)
            log(exit_result)
        while not page.is_closed() and not result.startswith("TRADE ALREADY CLOSED") and not result.startswith("ENTRY EXISTS IN HISTORY"):
            if result.startswith("PLACE BET CONFIRMED"):
                break
            result = choose_back_and_fill_stake(page, strategy, match_name)
            log(result)
            if result.startswith("PLACE BET CONFIRMED"):
                progress(match_key, "entry_taken", {"entry_team": strategy.get("_entry_runner") or strategy.get("entry_team", ""), "entry_odds": strategy.get("_entry_odds"), "entry_stake": strategy.get("_entry_stake")})
                log("ENTRY TAKEN — green/red P&L matrix confirms BACK; exit monitoring starts now.")
                exit_result = monitor_exit_and_prepare_lay(page, strategy, match_name)
                log(exit_result)
                break
            if result.startswith("ENTRY SUBMITTED"):
                # A cleared slip is not the user's green/red P&L confirmation.
                # Never start exit monitoring or report Entry taken without it.
                log("ENTRY SUBMITTED BUT NOT P&L-CONFIRMED — exit monitoring is not started; inspect the green/red outcome matrix and Matched Bets.")
                break
            if result.startswith("ENTRY SUBMISSION UNCERTAIN"):
                log("ENTRY SUBMISSION UNCERTAIN — slip is still open; NOT starting LAY exit to avoid hedging an unfilled BACK. Inspect ProTrader and resolve the entry slip first.")
                break
            if result.startswith("ENTRY RETRY LIMIT REACHED"):
                log("ENTRY RETRY BATCH FINISHED — immediately starting another browser-side batch; no 40-second backend wait.")
                page.wait_for_timeout(200)
                continue
            if result.startswith("REAL BET SLIP READY"):
                break
            if result.startswith("ENTRY OUTSIDE RANGE|"):
                match=re.search(r"poll=(10|40)",result)
                poll=int(match.group(1)) if match else 40
                log(f"ENTRY WAITING — quote is outside configured range; next fresh browser check in {poll}s.")
                page.wait_for_timeout(poll*1000)
                continue
            # A transient DOM/market refresh can temporarily hide odds. Keep
            # retrying only for known transient availability messages.
            if any(token in result.lower() for token in (
                "not found", "unavailable", "no runner odds", "not identified",
                "fewer than three visible numeric back quotes", "all are empty or suspended",
            )):
                log("Selected odds are temporarily unavailable/suspended; waiting for fresh numeric quotes before retry.")
                page.wait_for_timeout(2000)
                continue
            break
        log("RUNNER WORKFLOW FINISHED — check entry/exit logs and Matched Bets confirmation. LAY submission uses the exact configured stake and executable market price; no automatic stake adjustment.")
        log("Browser left open for inspection. BACK/LAY submit clicks are automated only after fresh market and configured-threshold checks; an exit is called complete only after a new matching Matched Bets row is detected.")
        while not page.is_closed():
            page.wait_for_timeout(1500)
        return "Browser closed by user"
    except Exception as exc:
        log(f"BROWSER ERROR for {match_name}: {type(exc).__name__}: {exc}")
        if debug_record:
            debug_record(f"FATAL ERROR: {type(exc).__name__}: {str(exc)[:2000]}")
            debug_record("TRACEBACK:\n" + traceback.format_exc()[:12000])
            _save_debug_screenshot(page, debug_dir, "99_error", debug_record)
            debug_record(f"DEBUG SESSION COMPLETE: {debug_dir}")
        try:
            from engine.reporting import send_event_report
            send_event_report(
                event="Browser automation error",
                match_name=match_name,
                details={"error_type": type(exc).__name__, "error": str(exc)[:1500]},
                severity="ERROR",
            )
            log("ERROR EMAIL REPORT SENT")
        except Exception as mail_exc:
            log(f"ERROR EMAIL REPORT FAILED — {type(mail_exc).__name__}: {mail_exc}")
        log(traceback.format_exc())
        log("Browser error captured. Debug screenshots and logs saved for inspection.")
        # A headless cloud browser has no visible window for a human to close.
        # Do not leave the worker blocked forever after capturing the evidence.
        if page and not page.is_closed() and not _headless_mode():
            try:
                log("Local visible browser left open for inspection; close its window to finish.")
                while not page.is_closed():
                    page.wait_for_timeout(1000)
            except Exception as hold_exc:
                log(f"Could not keep local browser open: {type(hold_exc).__name__}: {hold_exc}")
        return f"Browser error: {type(exc).__name__}: {exc}"
    finally:
        try:
            if context: context.close()
            if browser: browser.close()
            if pw: pw.stop()
        except Exception:
            pass

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--match-url", default="")
    parser.add_argument("--match-name", default="Scheduled match")
    parser.add_argument("--strategy-json", default="{}")
    parser.add_argument("--login-only", action="store_true")
    parser.add_argument("--strategy-json-b64", default="")
    args = parser.parse_args()
    if args.strategy_json_b64:
        import base64
        strategy = json.loads(base64.urlsafe_b64decode(args.strategy_json_b64.encode("ascii")).decode("utf-8"))
    else:
        strategy = json.loads(args.strategy_json or "{}")
    if args.login_only:
        # A dedicated login diagnostic: opens the real site and leaves the window visible.
        pw = browser = context = None
        try:
            log("MANUAL LOGIN TEST STARTED — waiting 2 seconds")
            time.sleep(2)
            pw = sync_playwright().start()
            browser = pw.chromium.launch(headless=_headless_mode(), slow_mo=0 if _headless_mode() else 160, proxy=playwright_proxy())
            context = browser.new_context(viewport={"width":1440,"height":950})
            page = context.new_page(); page.set_default_timeout(12000)
            login_debug_dir, login_debug_record = _start_debug_capture(page, "Manual_Login_Test")
            login_debug_record(f"LOGIN-ONLY DEBUG ARTIFACT DIRECTORY: {login_debug_dir}")
            url = os.getenv("PROTRADER_LOGIN_URL", "https://protrader247.com/sport")
            log(f"Opening login diagnostic page: {url}")
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            _save_debug_screenshot(page, login_debug_dir, "01_login_test_site_opened", login_debug_record)
            page.wait_for_timeout(1000); dismiss_popups(page)
            _save_debug_screenshot(page, login_debug_dir, "02_login_test_before_submit", login_debug_record)
            login(page)
            _save_debug_screenshot(page, login_debug_dir, "03_login_test_after_submit", login_debug_record)
            login_debug_record(f"LOGIN-ONLY DEBUG SESSION COMPLETE: {login_debug_dir}")
            log(f"LOGIN TEST PAGE READY — current URL: {page.url}")
            for attempt in range(5):
                page.wait_for_timeout(700)
                if not dismiss_popups(page): break
            while browser and browser.is_connected() and not page.is_closed():
                try:
                    page.wait_for_timeout(1500)
                    dismiss_popups(page)
                except Exception as wait_exc:
                    if "TargetClosedError" in type(wait_exc).__name__ or "closed" in str(wait_exc).lower():
                        log("Login test browser/page was closed; ending diagnostic normally.")
                        break
                    raise
        except Exception as exc:
            log(f"LOGIN TEST ERROR: {type(exc).__name__}: {exc}")
            log(traceback.format_exc())
            if 'login_debug_record' in locals() and login_debug_record:
                login_debug_record(f"LOGIN TEST FATAL ERROR: {type(exc).__name__}: {str(exc)[:1500]}")
                login_debug_record("TRACEBACK:\n" + traceback.format_exc()[:10000])
                _save_debug_screenshot(page, login_debug_dir, "99_login_test_error", login_debug_record)
                login_debug_record(f"DEBUG SESSION COMPLETE: {login_debug_dir}")
        finally:
            try:
                if context: context.close()
                if browser: browser.close()
                if pw: pw.stop()
            except Exception: pass
    else:
        open_match_for_review(args.match_url or strategy.get("source_url", ""), args.match_name, strategy)
