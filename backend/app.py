"""Self-contained mobile monitoring API and phone trade-progress relay."""
from __future__ import annotations

import hmac
import os
import secrets
import threading
import time

from flask import Flask, jsonify, request

# Mobile adapter safety: server may monitor triggers, but must not launch the
# ProTrader Playwright login/order runner. The device owns those actions.
os.environ["CRICTRADER_MOBILE_PHONE_ORDERS_ONLY"] = "1"

from engine.auth import (  # noqa: E402
    create_token, generate_otp, load_config, otp_digest, send_otp,
    verify_password, verify_token,
)
from engine.background_service import get_service  # noqa: E402
from engine.database import (  # noqa: E402
    connect, get_selected, get_trade_progress, get_trades, init_db,
    remove_selection, save_selections, stop_all, update_match_config,
    update_trade_progress, record_trade_error, clear_trade_error,
)
from engine.match_names import split_fixture_teams  # noqa: E402
from engine.reporting import send_event_report  # noqa: E402

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
_otp_lock = threading.Lock()
_pending_otps: dict[str, dict] = {}


def _send_report_async(event: str, match_name: str, details: dict, severity: str = "INFO"):
    """Dispatch SMTP trade/error reports without blocking the phone HTTP sync."""
    def _worker():
        try:
            send_event_report(event=event, match_name=match_name, details=details, severity=severity)
        except Exception as exc:
            app.logger.warning("Email report failed (%s): %s: %s", event, type(exc).__name__, exc)

    threading.Thread(target=_worker, daemon=True).start()


def _failure(message: str, code: str, status: int):
    return jsonify({"message": message, "code": code}), status


def _body():
    value = request.get_json(silent=True)
    return value if isinstance(value, dict) else {}


def _authenticated():
    config = load_config()
    username = config.get("username", "")
    authorization = request.headers.get("Authorization", "")
    token = authorization[7:].strip() if authorization.startswith("Bearer ") else ""
    if not username or not token or not verify_token(config, token, username):
        return None, None
    return config, username


def _require_auth(fn):
    from functools import wraps

    @wraps(fn)
    def wrapped(*args, **kwargs):
        # Login-free mode is intended for a trusted LAN/VPN only. Keep it
        # explicitly opt-in so a public deployment does not become open API.
        if os.getenv("CRICTRADER_MOBILE_AUTH_DISABLED", "0") == "1":
            return fn(*args, **kwargs)
        config, username = _authenticated()
        if not config:
            return _failure("Authentication required", "UNAUTHORIZED", 401)
        return fn(*args, **kwargs)
    return wrapped


def _fixture(item: dict, sport: str, category: str) -> dict:
    # Keep page text, browser links, and monitoring-only quotes off the mobile API.
    return {
        "match_key": item.get("match_key", ""),
        "category": category,
        "sport": sport,
        "teams": item.get("teams", ""),
        "team_names": item.get("team_names", []),
        "status": item.get("status", ""),
        "match_start": item.get("match_start", ""),
        "odds": item.get("odds", []),
        "source_url": item.get("source_url") or item.get("url", ""),
    }


def _has_odds(match: dict) -> bool:
    values = match.get("odds") or []
    return any(_number > 1 for value in values if (_number := _parse_number(value)) is not None)


def _parse_number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _prune_stale_scheduled(service) -> None:
    """Remove scheduled matches that are no longer in ProTrader In-play or Today."""
    snap = service.snapshot()
    if not snap.get("first_attempt_done") or snap.get("error"):
        return
    live_keys = {
        m.get("match_key")
        for feed in ("inplay", "upcoming", "tennis_inplay", "tennis_upcoming")
        for m in snap.get(feed, [])
        if m.get("match_key")
    }
    for row in get_selected():
        key = row.get("match_key")
        if key and key not in live_keys:
            service.stop_strategy(key)
            remove_selection(key)


def _selected(sport: str):
    return [m for m in get_selected() if str(m.get("sport") or "cricket").casefold() == sport]


def _initial_snapshot(service, timeout: float = 45.0):
    """Avoid returning an empty dashboard while the first browser scrape is running."""
    deadline = time.monotonic() + timeout
    snap = service.snapshot()
    while not snap.get("first_attempt_done") and time.monotonic() < deadline:
        time.sleep(0.25)
        snap = service.snapshot()
    return snap


def _trades(status: str):
    rows = get_trades(status)
    for row in rows:
        row["progress"] = get_trade_progress(row["match_key"])
    return rows


@app.post("/api/mobile/v1/auth/login")
def login():
    data = _body()
    username, password = str(data.get("username", "")), str(data.get("password", ""))
    config = load_config()
    if not username or not password or not hmac.compare_digest(username, str(config.get("username", ""))) or not verify_password(password, str(config.get("password_hash", ""))):
        return _failure("Invalid username or password", "INVALID_CREDENTIALS", 401)
    required = ("otp_email", "smtp_email", "smtp_app_password", "jwt_secret")
    if not all(config.get(key) for key in required):
        return _failure("Email OTP authentication is not configured", "AUTH_NOT_CONFIGURED", 503)
    now = time.time()
    with _otp_lock:
        previous = _pending_otps.get(username)
        if previous and now - previous["sent_at"] < 60:
            return _failure("Please wait before requesting another OTP", "OTP_COOLDOWN", 429)
        code, salt = generate_otp(), secrets.token_hex(16)
        try:
            send_otp(config, code)
        except Exception:
            return _failure("OTP email could not be sent", "OTP_DELIVERY_FAILED", 503)
        _pending_otps[username] = {"digest": otp_digest(code, salt), "salt": salt, "sent_at": now, "attempts": 0}
    return jsonify({"otp_required": True})


@app.post("/api/mobile/v1/auth/verify-otp")
def verify_otp():
    data = _body()
    config = load_config()
    username, code = str(data.get("username", "")), str(data.get("otp", ""))
    if not hmac.compare_digest(username, str(config.get("username", ""))):
        return _failure("Invalid or expired OTP", "OTP_INVALID", 401)
    with _otp_lock:
        pending = _pending_otps.get(username)
        if not pending or time.time() - pending["sent_at"] > 300:
            _pending_otps.pop(username, None)
            return _failure("OTP expired. Sign in again.", "OTP_EXPIRED", 401)
        pending["attempts"] += 1
        if pending["attempts"] > 5:
            _pending_otps.pop(username, None)
            return _failure("Too many OTP attempts", "OTP_ATTEMPTS_EXCEEDED", 429)
        if not hmac.compare_digest(otp_digest(code, pending["salt"]), pending["digest"]):
            return _failure("Incorrect OTP", "OTP_INVALID", 401)
        _pending_otps.pop(username, None)
    return jsonify({"access_token": create_token(config, username), "expires_in": 1800})


@app.post("/api/mobile/v1/auth/refresh")
@_require_auth
def refresh_token():
    _, username = _authenticated()
    config = load_config()
    return jsonify({"access_token": create_token(config, username), "expires_in": 1800})


@app.get("/api/mobile/v1/dashboard")
@_require_auth
def dashboard():
    sport = "tennis" if request.args.get("sport", "cricket").casefold() == "tennis" else "cricket"
    service = get_service()
    snap = _initial_snapshot(service)
    _prune_stale_scheduled(service)
    live_key, today_key = (("tennis_inplay", "tennis_upcoming") if sport == "tennis" else ("inplay", "upcoming"))
    matches = [_fixture(m, sport, "inplay") for m in snap[live_key]] + [_fixture(m, sport, "upcoming") for m in snap[today_key]]
    matches = [m for m in matches if _has_odds(m)]
    scheduled = _selected(sport)
    active = _trades("ACTIVE")
    completed = _trades("COMPLETED")
    errors = []
    if snap.get("error"):
        errors.append({"title": "Monitoring service", "detail": str(snap["error"])[:500], "time": str(snap.get("last_updated") or "")})
    elif not snap.get("first_attempt_done"):
        errors.append({"title": "Connecting to ProTrader247", "detail": "The first odds and match refresh has not completed yet. Check the Flask server can reach ProTrader247.", "time": ""})
    for match in scheduled:
        progress = get_trade_progress(match["match_key"])
        if progress.get("error_message"):
            errors.append({"title": match.get("teams", "Match"), "detail": progress["error_message"][:500], "time": progress.get("error_started_at", "")})
    progress_by_key = {m["match_key"]: get_trade_progress(m["match_key"]) for m in scheduled}
    monitor_logs = []
    monitor_logs_by_key = {}
    for match in scheduled:
        key = match["match_key"]
        log_path = (snap.get("monitoring", {}).get(key, {}) or {}).get("monitor_log_path")
        if log_path:
            try:
                from pathlib import Path
                lines = [ln.strip() for ln in Path(log_path).read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
                latest = lines[-2:][::-1]
                monitor_logs_by_key[key] = latest
                monitor_logs.extend(latest)
            except OSError:
                pass
    return jsonify({"matches": matches, "scheduled": scheduled, "active": active, "completed": completed, "errors": errors,
                    "monitoring": snap.get("monitoring", {}), "progress": progress_by_key,
                    "monitor_logs": monitor_logs[-20:][::-1], "monitor_logs_by_key": monitor_logs_by_key})


@app.get("/api/mobile/v1/matches")
@_require_auth
def matches():
    sport = "tennis" if request.args.get("sport", "cricket").casefold() == "tennis" else "cricket"
    snap = _initial_snapshot(get_service())
    live_key, today_key = (("tennis_inplay", "tennis_upcoming") if sport == "tennis" else ("inplay", "upcoming"))
    values = [_fixture(m, sport, "inplay") for m in snap[live_key]] + [_fixture(m, sport, "upcoming") for m in snap[today_key]]
    values = [m for m in values if _has_odds(m)]
    return jsonify({"matches": values})


@app.get("/api/mobile/v1/matches/scheduled")
@_require_auth
def scheduled_matches():
    service = get_service()
    _initial_snapshot(service)
    _prune_stale_scheduled(service)
    return jsonify({"matches": _selected("tennis" if request.args.get("sport", "cricket").casefold() == "tennis" else "cricket")})


@app.post("/api/mobile/v1/matches/scheduled")
@_require_auth
def add_matches():
    keys = _body().get("match_keys")
    if not isinstance(keys, list) or not keys or len(keys) > 50:
        return _failure("Choose between 1 and 50 matches", "INVALID_MATCH_KEYS", 400)
    snap = get_service().snapshot()
    available = {m["match_key"]: _fixture(m, sport, category)
                 for sport, live, upcoming in (("cricket", "inplay", "upcoming"), ("tennis", "tennis_inplay", "tennis_upcoming"))
                 for category, feed in (("inplay", snap[live]), ("upcoming", snap[upcoming])) for m in feed if m.get("match_key")}
    if any(not isinstance(key, str) or key not in available for key in keys):
        return _failure("One or more matches are no longer available", "MATCH_NOT_AVAILABLE", 409)
    save_selections([available[key] for key in dict.fromkeys(keys)])
    return jsonify({"matches": [m for m in get_selected() if m["match_key"] in keys]}), 201


@app.patch("/api/mobile/v1/matches/<path:match_key>")
@_require_auth
def update_match(match_key):
    data = _body()
    existing = next((m for m in get_selected() if m["match_key"] == match_key), None)
    if not existing:
        return _failure("Scheduled match not found", "MATCH_NOT_FOUND", 404)
    values = {key: data.get(key, existing.get(key)) for key in ("over_number", "entry_min_odds", "entry_max_odds", "exit_odds", "stake", "entry_team", "innings", "enabled", "monitoring_time", "crex_team1", "crex_team2", "prelogin_buffer")}
    try:
        raw_over = str(values["over_number"]).strip()
        if not raw_over or "." in raw_over and (len(raw_over.split(".")) != 2 or not raw_over.split(".")[1].isdigit() or int(raw_over.split(".")[1]) > 5):
            raise ValueError
        target = float(raw_over)
        low, high = float(values["entry_min_odds"]), float(values["entry_max_odds"])
        exit_odds, stake = float(values["exit_odds"]), float(values["stake"])
        if not 0 <= target <= 50 or low < 1.01 or high < low or exit_odds < 1.01 or stake < 50 or stake > 5000:
            raise ValueError
        team_names = split_fixture_teams(existing.get("teams", ""))
        valid_teams = {"Favorites", "Team A", "Team B", *team_names}
        if values["entry_team"] not in valid_teams:
            raise ValueError
        if values["entry_team"] == "Team A" and team_names:
            values["entry_team"] = team_names[0]
        elif values["entry_team"] == "Team B" and len(team_names) > 1:
            values["entry_team"] = team_names[1]
        if values["innings"] not in ("First Innings", "Second Innings"):
            raise ValueError
        if str(existing.get("sport") or "cricket").casefold() == "cricket" and (not str(values["crex_team1"] or "").strip() or not str(values["crex_team2"] or "").strip()):
            return _failure("Enter both CREX team names", "CREX_TEAMS_REQUIRED", 400)
    except (TypeError, ValueError):
        return _failure("Strategy values are invalid", "INVALID_STRATEGY", 400)
    service = get_service()
    service.stop_strategy(match_key)
    update_match_config(match_key, target, low, high, exit_odds, stake, values["entry_team"], bool(values["enabled"]), values["monitoring_time"], values["innings"], values["crex_team1"], values["crex_team2"], float(values["prelogin_buffer"]))
    if values["enabled"]:
        update_trade_progress(match_key, "entry_monitoring_started")
        service.trigger_now()
    return jsonify({"match": next(m for m in get_selected() if m["match_key"] == match_key)})


@app.post("/api/mobile/v1/matches/<path:match_key>/progress")
@_require_auth
def mobile_trade_progress(match_key):
    """Accept confirmed trade lifecycle updates from the on-device ProTrader WebView."""
    data = _body()
    event = str(data.get("event", ""))
    allowed = {"entry_monitoring_started", "entry_taken", "exit_monitoring_started", "exit_taken", "browser_error"}
    if event not in allowed:
        return _failure("Unsupported mobile trade event", "INVALID_TRADE_EVENT", 400)
    strategy = next((m for m in get_selected() if m.get("match_key") == match_key), None)
    if not strategy and event != "exit_taken":
        return _failure("Scheduled match not found", "MATCH_NOT_FOUND", 404)
    if not strategy:
        with connect() as conn:
            row = conn.execute("SELECT teams FROM trades WHERE match_key=?", (match_key,)).fetchone()
        strategy = {"match_key": match_key, "teams": row["teams"] if row else match_key}
    details = data.get("details") if isinstance(data.get("details"), dict) else {}
    if event == "browser_error":
        record_trade_error(match_key, str(details.get("message", "Phone ProTrader browser error")))
    else:
        update_trade_progress(match_key, event, details)
        clear_trade_error(match_key)
    if event == "entry_taken":
        with connect() as conn:
            conn.execute("""INSERT INTO trades(match_key,teams,status,entry_team,entry_odds,stake,entry_time,notes)
                VALUES(?,?,'ACTIVE',?,?,?,CURRENT_TIMESTAMP,'Entry confirmed by phone ProTrader session')
                ON CONFLICT(match_key) DO UPDATE SET status='ACTIVE',entry_team=excluded.entry_team,
                entry_odds=excluded.entry_odds,stake=excluded.stake,entry_time=excluded.entry_time,
                notes='Entry confirmed by phone ProTrader session'""",
                (match_key, strategy.get("teams", ""), details.get("entry_team"), details.get("entry_odds"), details.get("entry_stake")))
    elif event == "exit_taken":
        with connect() as conn:
            conn.execute("""INSERT INTO trades(match_key,teams,status,entry_team,entry_odds,stake,exit_odds,exit_time,notes)
                VALUES(?,?,'COMPLETED',?,?,?,?,CURRENT_TIMESTAMP,'Exit confirmed by phone ProTrader session')
                ON CONFLICT(match_key) DO UPDATE SET status='COMPLETED',exit_odds=excluded.exit_odds,
                exit_time=CURRENT_TIMESTAMP,notes='Exit confirmed by phone ProTrader session'""",
                (match_key, strategy.get("teams", ""), details.get("exit_team"), details.get("exit_odds"), details.get("exit_stake"), details.get("exit_odds")))
        remove_selection(match_key)
    progress_after = get_trade_progress(match_key)
    match_label = strategy.get("teams") or match_key
    if event == "exit_taken":
        report_details = {
            "match_key": match_key,
            "entry_team": progress_after.get("entry_team") or details.get("exit_team"),
            "entry_odds": progress_after.get("entry_odds"),
            "entry_stake": progress_after.get("entry_stake"),
            "exit_team": details.get("exit_team") or progress_after.get("exit_team"),
            "exit_odds": details.get("exit_odds"),
            "exit_stake": details.get("exit_stake"),
        }
        _send_report_async("Trade exited successfully", match_label, report_details, severity="SUCCESS")
    elif event == "browser_error":
        _send_report_async(
            "Browser automation error",
            match_label,
            {"match_key": match_key, "error": str(details.get("message", "Phone ProTrader browser error"))[:1500]},
            severity="ERROR",
        )
    return jsonify({"match_key": match_key, "event": event, "progress": progress_after})


@app.post("/api/mobile/v1/matches/<path:match_key>/logs/clear")
@_require_auth
def clear_match_monitor_logs(match_key):
    from engine.paths import get_data_dir
    log_path = get_data_dir() / f"monitor_{match_key}.log"
    if log_path.exists():
        log_path.write_text("", encoding="utf-8")
    return jsonify({"cleared": True, "match_key": match_key})


@app.delete("/api/mobile/v1/matches/<path:match_key>")
@_require_auth
def delete_match(match_key):
    get_service().stop_strategy(match_key)
    remove_selection(match_key)
    return "", 204


@app.get("/api/mobile/v1/trades")
@_require_auth
def trades():
    status = request.args.get("status", "ACTIVE").upper()
    if status not in ("ACTIVE", "COMPLETED"):
        return _failure("Status must be ACTIVE or COMPLETED", "INVALID_STATUS", 400)
    return jsonify({"trades": _trades(status)})


@app.delete("/api/mobile/v1/trades/<int:trade_id>")
@_require_auth
def delete_trade(trade_id):
    with connect() as conn:
        row = conn.execute("SELECT match_key FROM trades WHERE id=? AND status='COMPLETED'", (trade_id,)).fetchone()
    if not row:
        return _failure("Completed trade not found", "TRADE_NOT_FOUND", 404)
    key = row["match_key"]
    get_service().stop_strategy(key)
    remove_selection(key)
    with connect() as conn:
        conn.execute("DELETE FROM trades WHERE id=? AND status='COMPLETED'", (trade_id,))
    return "", 204


@app.get("/api/mobile/v1/errors")
@_require_auth
def errors():
    return jsonify({"errors": dashboard().get_json().get("errors", [])})


@app.post("/api/mobile/v1/monitoring/stop-all")
@_require_auth
def stop_all_monitoring():
    stop_all()
    return jsonify({"stopped": True})


@app.post("/api/mobile/v1/device/heartbeat")
@_require_auth
def device_heartbeat():
    token = str(_body().get("push_token", "")).strip()
    get_service().record_heartbeat(token)
    return jsonify({"ok": True})


@app.get("/health")
def health():
    from engine.proxy_config import proxy_server
    return jsonify({"ok": True, "proxy_configured": bool(proxy_server())})


if __name__ == "__main__":
    init_db()
    # One WSGI worker only: OTP challenges and the scraper service are in-memory singletons.
    # Local phone development can bind only to the laptop's Wi-Fi interface;
    # deployments can keep the default all-interface binding.
    app.run(host=os.getenv("CRICTRADER_BIND_HOST", "0.0.0.0"), port=int(os.getenv("PORT", "5000")), debug=False, threaded=True)
