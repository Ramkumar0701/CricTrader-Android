import threading, time, subprocess, sys, os, json, base64
from datetime import datetime, timedelta
from .scraper import ProTraderScraper
from .config import REFRESH_SECONDS
from .database import get_selected, get_trade_progress, record_trade_error, clear_trade_error, complete_trade_after_error
from .monitoring import evaluate, evaluate_tennis
from .paths import get_data_dir
from .reporting import send_event_report

class MatchService:
    def __init__(self):
        self.lock=threading.RLock()
        self.inplay=[]; self.upcoming=[]; self.tennis_inplay=[]; self.tennis_upcoming=[]; self.error=""
        self.last_updated=None; self.started=False; self.thread=None
        self.first_attempt_done=False
        self.last_reported_error = ''
        self.monitoring={}
        self.browser_started=set()
        self.browser_review={}
        self.browser_log_paths={}
        self.browser_processes={}
        self.error_timeout_seconds = 15 * 60
        self._wake_event = threading.Event()
        self.device_push_token = ""
        self.device_last_seen = 0.0
        self.last_push_sent_at = 0.0

    def start(self):
        with self.lock:
            if self.started: return
            self.started=True
            self.thread=threading.Thread(target=self._run,name="crictrader-scraper",daemon=True)
            self.thread.start()

    def _append_monitor_log(self, strategy, status):
        data_dir = get_data_dir()
        path = data_dir / f"monitor_{strategy.get('match_key','match')}.log"
        stamp = datetime.now().strftime("%d-%b %I:%M:%S %p")
        sport = str(strategy.get("sport") or "cricket").upper()
        crex_names = f"{strategy.get('crex_team1', '')} vs {strategy.get('crex_team2', '')}" if sport == "CRICKET" else "not used"
        line = (f"{stamp} | {sport} | {status.get('status')} | "
                f"innings={status.get('current_innings')} | over={status.get('current_over')} | "
                f"odds={status.get('current_entry_odds')} | CREX teams={crex_names} | "
                f"{status.get('diagnostic','')}\n")
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)
        return str(path)

    def _run(self):
        scraper=ProTraderScraper()
        while True:
            try:
                self._check_persistent_browser_errors()
                live,upcoming=scraper.fetch_both("cricket")
                tennis_live,tennis_upcoming=[],[]
                with self.lock:
                    self.inplay=live
                    self.upcoming=upcoming
                    self.tennis_inplay=tennis_live
                    self.tennis_upcoming=tennis_upcoming
                    self.error=""; self.last_updated=datetime.now()
                    self.first_attempt_done=True
                    self.last_reported_error = ""

                import re
                def fixture_key(value):
                    parts = re.split(r"\s+v\s*/\s*s\s*|\s+vs?\.?\s*", str(value or ""), maxsplit=1, flags=re.I)
                    return "|".join(re.sub(r"[^a-z0-9]", "", x.casefold()) for x in parts) if len(parts)==2 else ""
                feeds = {
                    "cricket": {fixture_key(x.get("teams")): x for x in live if fixture_key(x.get("teams"))},
                    "tennis": {fixture_key(x.get("teams")): x for x in tennis_live if fixture_key(x.get("teams"))},
                }
                statuses = {}
                for strategy in get_selected():
                    if not strategy.get("strategy_saved") or not strategy.get("enabled"):
                        continue
                    sport = str(strategy.get("sport") or "cricket").casefold()
                    live_item = feeds.get(sport, feeds["cricket"]).get(fixture_key(strategy.get("teams")))
                    if sport == "tennis":
                        status = evaluate_tennis(strategy, live_item)
                    else:
                        crex_state = scraper.fetch_crex_state(strategy.get("crex_team1",""), strategy.get("crex_team2",""))
                        status = evaluate(strategy, live_item, crex_state)
                        status["crex_reason"] = crex_state.get("reason","")
                    status["monitor_log_path"] = self._append_monitor_log(strategy, status)
                    statuses[strategy["match_key"]] = status
                    key = strategy["match_key"]
                    trade_progress = get_trade_progress(key)
                    with self.lock:
                        proc = self.browser_processes.get(key)
                        already_started = bool(proc and proc.poll() is None)
                        if not already_started:
                            self.browser_started.discard(key)
                    resume_exit = bool(trade_progress.get("entry_taken") and not trade_progress.get("exit_taken"))
                    trade_closed = bool(trade_progress.get("exit_taken") or trade_progress.get("match_completed"))
                    if (status.get("launch_ready") or resume_exit) and not already_started and not trade_closed:
                        if os.getenv("CRICTRADER_MOBILE_PHONE_ORDERS_ONLY", "0") == "1":
                            # In the mobile adapter, server monitoring may identify a trigger,
                            # but ProTrader login/order execution belongs to the phone session.
                            with self.lock:
                                self.browser_review[key] = "PHONE ACTION REQUIRED · server browser launch blocked by mobile phone-only order mode"
                        else:
                            ok, message = self.launch_strategy(strategy)
                            with self.lock:
                                self.browser_review[key] = ("PRE-LOGIN READY · " if ok else "PRE-LOGIN FAILED · ") + message
                with self.lock:
                    self.monitoring = statuses
                urgent = [
                    str(s.get("teams") or s.get("match_key"))
                    for s in get_selected()
                    if s.get("enabled") and s.get("strategy_saved")
                    and not get_trade_progress(s["match_key"]).get("exit_taken")
                    and (statuses.get(s["match_key"], {}).get("launch_ready") or get_trade_progress(s["match_key"]).get("entry_taken"))
                ]
                self._maybe_send_urgent_push(urgent)
                # Poll at 10s when any selected runner is within five valid
                # odds ticks of its configured entry band; otherwise 40s.
                intervals = [int(v.get("poll_seconds", REFRESH_SECONDS) or REFRESH_SECONDS)
                             for v in statuses.values()]
                all_not_in_feed = bool(statuses) and all(v.get("status") == "MATCH_NOT_IN_FEED" for v in statuses.values())
                next_wait = 300 if all_not_in_feed else (min(min(intervals), 10) if intervals else REFRESH_SECONDS)
            except Exception as exc:
                error_text = f"{type(exc).__name__}: {exc}"
                should_report = False
                with self.lock:
                    self.error=error_text
                    self.first_attempt_done=True
                    if error_text != self.last_reported_error:
                        self.last_reported_error = error_text
                        should_report = True
                if should_report:
                    try:
                        send_event_report(
                            event="Monitoring service error",
                            match_name="CricTrader monitoring",
                            details={"error": error_text[:1500]},
                            severity="ERROR",
                        )
                    except Exception as mail_exc:
                        print(f"Monitoring error email failed: {type(mail_exc).__name__}: {mail_exc}", flush=True)
                try: scraper.close()
                except Exception: pass
                scraper=ProTraderScraper()
                next_wait = REFRESH_SECONDS
            self._wake_event.clear()
            self._wake_event.wait(timeout=max(5, min(1800, next_wait)))


    def _check_persistent_browser_errors(self):
        """Move a strategy to Completed after the same browser error lasts 15 minutes."""
        from pathlib import Path
        from .database import get_selected
        data_dir = get_data_dir()
        for strategy in get_selected():
            key = strategy.get("match_key")
            if not key or not strategy.get("strategy_saved"):
                continue
            state = get_trade_progress(key)
            if state.get("exit_taken") or state.get("match_completed"):
                continue
            with self.lock:
                known_path = self.browser_log_paths.get(key)
            candidates = [Path(known_path)] if known_path else sorted(data_dir.glob(f"browser_{key}_*.log"), key=lambda x: x.stat().st_mtime if x.exists() else 0, reverse=True)
            log_path = next((x for x in candidates if x and x.exists()), None)
            if not log_path:
                continue
            try:
                lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            error_lines = [line for line in lines if "BROWSER ERROR for " in line]
            if not error_lines:
                clear_trade_error(key)
                continue
            error_line = error_lines[-1]
            error_message = error_line.split("BROWSER ERROR for ", 1)[-1].strip()[:1500]
            started_text = record_trade_error(key, error_message)
            try:
                started = datetime.fromisoformat(started_text)
                if started.tzinfo is None:
                    started = started.astimezone()
            except (TypeError, ValueError):
                continue
            elapsed = (datetime.now().astimezone() - started).total_seconds()
            if elapsed < self.error_timeout_seconds:
                continue
            if os.getenv("CRICTRADER_MOBILE_PHONE_ORDERS_ONLY", "0") == "1":
                # A server timeout must never close a phone-owned open position;
                # the handset is the only component that can verify/submit its exit.
                continue
            note = complete_trade_after_error(key, error_message)
            self.stop_strategy(key)
            with self.lock:
                self.browser_review[key] = "CLOSED · ERROR persisted for more than 15 minutes"
            try:
                from .reporting import send_event_report
                send_event_report(
                    event="Trade moved to Completed after persistent error",
                    match_name=strategy.get("teams") or key,
                    details={
                        "sport": str(strategy.get("sport") or "cricket").upper(),
                        "status": "ERROR - strategy closed after 15 minutes",
                        "continuous_error_duration": "15+ minutes",
                        "error": error_message,
                        "comment": note,
                        "match_key": key,
                    },
                    severity="ERROR",
                )
            except Exception as mail_exc:
                print(f"[REPORT] Persistent-error completion email failed for {key}: {type(mail_exc).__name__}: {mail_exc}", flush=True)
            print(f"[LIFECYCLE] {key} moved to Completed after persistent browser error: {error_message}", flush=True)

    def clear_error(self):
        """Clear the current in-memory background-service error for the diagnostics page."""
        with self.lock:
            self.error = ""
            self.last_reported_error = ""
        return True

    def record_heartbeat(self, push_token: str = ""):
        with self.lock:
            self.device_last_seen = time.time()
            if push_token:
                self.device_push_token = push_token.strip()

    def _maybe_send_urgent_push(self, active_matches: list[str]):
        if not active_matches:
            return
        with self.lock:
            token = self.device_push_token
            last_seen = self.device_last_seen
            last_push = self.last_push_sent_at
        now = time.time()
        if not token or (last_seen and now - last_seen < 35) or (now - last_push < 45):
            return
        try:
            import requests
            requests.post(
                "https://exp.host/--/api/v2/push/send",
                json={
                    "to": token,
                    "title": "CricTrader Alert: Open App!",
                    "body": f"Action needed for {', '.join(active_matches[:2])}. Tap to reopen CricTrader.",
                    "sound": "default",
                    "priority": "high",
                    "channelId": "crictrader-urgent",
                },
                timeout=8,
            )
            with self.lock:
                self.last_push_sent_at = now
        except Exception:
            pass

    def trigger_now(self):
        """Wake the monitoring loop immediately after a schedule update."""
        self._wake_event.set()

    def stop_strategy(self, match_key):
        """Stop the browser process associated with a deleted or edited strategy."""
        with self.lock:
            proc = self.browser_processes.pop(match_key, None)
            self.browser_started.discard(match_key)
            self.browser_review.pop(match_key, None)
            self.browser_log_paths.pop(match_key, None)
            self.monitoring.pop(match_key, None)
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                try: proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
            except Exception:
                pass
        return True

    def launch_strategy(self, strategy):
        """Launch browser runner silently; capture all stdout/stderr in a per-match log."""
        key = strategy.get("match_key")
        if not key:
            return False, "Missing match key"

        with self.lock:
            existing = self.browser_processes.get(key)
            if existing and existing.poll() is None:
                return True, f"Browser runner already active (PID {existing.pid})"

        from pathlib import Path
        app_dir = Path(__file__).resolve().parents[1]
        data_dir = get_data_dir()
        run_stamp = int(time.time() * 1000)
        log_path = data_dir / f"browser_{key}_{run_stamp}.log"
        python_exe = os.path.abspath(sys.executable)
        match_name = str(strategy.get("teams", "Scheduled match"))
        strategy_b64 = base64.urlsafe_b64encode(
            json.dumps(dict(strategy)).encode("utf-8")
        ).decode("ascii")

        try:
            clear_trade_error(key)
            with log_path.open("a", encoding="utf-8") as log_handle:
                log_handle.write(
                    f"[{datetime.now().isoformat(timespec='seconds')}] "
                    f"SCHEDULE LAUNCH REQUEST: {match_name}\n"
                )
                log_handle.flush()
                kwargs = {
                    "cwd": str(app_dir),
                    "stdout": log_handle,
                    "stderr": subprocess.STDOUT,
                    "close_fds": True,
                }
                if os.name == "nt":
                    kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    startupinfo = subprocess.STARTUPINFO()
                    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    startupinfo.wShowWindow = 0
                    kwargs["startupinfo"] = startupinfo
                else:
                    kwargs["start_new_session"] = True

                proc = subprocess.Popen(
                    [python_exe, "-u", "-m", "app.browser_runner",
                     "--match-name", match_name,
                     "--strategy-json-b64", strategy_b64],
                    **kwargs,
                )

            with self.lock:
                self.browser_processes[key] = proc
                self.browser_started.add(key)
                self.browser_log_paths[key] = str(log_path)
                self.browser_review[key] = f"Browser launch requested · PID {proc.pid}"
            return True, f"Browser launch started (PID {proc.pid}); diagnostics are in the Errors tab."
        except Exception as exc:
            message = f"Browser launch failed: {type(exc).__name__}: {exc}"
            with self.lock:
                self.browser_review[key] = message
                self.browser_log_paths[key] = str(log_path)
            try:
                with log_path.open("a", encoding="utf-8") as log_handle:
                    log_handle.write(f"\n{datetime.now().isoformat()} | {message}\n")
            except Exception:
                pass
            return False, message

    def snapshot(self):
        with self.lock:
            return {"inplay":list(self.inplay),"upcoming":list(self.upcoming),
                    "tennis_inplay":list(self.tennis_inplay),"tennis_upcoming":list(self.tennis_upcoming),
                    "error":self.error,"last_updated":self.last_updated,
                    "first_attempt_done":self.first_attempt_done,
                    "monitoring":dict(self.monitoring),
                    "browser_review":dict(self.browser_review),
                    "browser_log_paths":dict(self.browser_log_paths),
                    "browser_processes":{k:(v.poll(),v.pid) for k,v in self.browser_processes.items()}}

_SERVICE=MatchService()
def get_service():
    _SERVICE.start()
    return _SERVICE
