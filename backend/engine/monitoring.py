"""CREX innings/over + ProTrader BACK-odds strategy evaluator."""
from datetime import datetime, timedelta
import re

POLL_SECONDS = 40
MID_RANGE_SECONDS = 20
NEAR_RANGE_SECONDS = 10
MID_RANGE_TICKS = 10
NEAR_RANGE_TICKS = 5
OVER_FAR_SECONDS = 60
OVER_APPROACH_SECONDS = 15
OVER_NEAR_SECONDS = 5


def _odds_tick_size(price, direction):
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


def _ticks_to_boundary(price, boundary, direction, limit=NEAR_RANGE_TICKS):
    value=float(price); boundary=float(boundary)
    if (direction < 0 and value <= boundary) or (direction > 0 and value >= boundary):
        return 0
    for ticks in range(1, limit+2):
        value=round(value + direction*_odds_tick_size(value, direction), 2)
        if (direction < 0 and value <= boundary) or (direction > 0 and value >= boundary):
            return ticks
    return limit+1


def _adaptive_entry_poll(price, low, high):
    """10s when within five valid exchange ticks of either entry boundary."""
    if price is None or low is None or high is None or price <= 1:
        return POLL_SECONDS
    if low <= price <= high:
        return 0
    if price > high:
        distance=_ticks_to_boundary(price, high, -1, limit=10)
    else:
        distance=_ticks_to_boundary(price, low, +1, limit=10)
    if distance <= NEAR_RANGE_TICKS:
        return NEAR_RANGE_SECONDS
    if distance <= MID_RANGE_TICKS:
        return MID_RANGE_SECONDS
    return POLL_SECONDS


def _adaptive_over_poll(current_over, target_over):
    """Poll faster as CREX approaches the configured over boundary."""
    try:
        distance = float(target_over) - float(current_over)
    except (TypeError, ValueError):
        return OVER_FAR_SECONDS
    if distance <= 0:
        return 0
    if distance <= 0.200001:
        return OVER_NEAR_SECONDS
    if distance <= 1.000001:
        return OVER_APPROACH_SECONDS
    return OVER_FAR_SECONDS


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


def _team_index(team_names, selected_team):
    wanted = _norm(selected_team)
    if not wanted:
        return None
    exact = [i for i, name in enumerate(team_names) if _norm(name) == wanted]
    if len(exact) == 1:
        return exact[0]
    partial = [i for i, name in enumerate(team_names)
               if _norm(name) and (wanted in _norm(name) or _norm(name) in wanted)]
    return partial[0] if len(partial) == 1 else None


def evaluate(strategy, live_match, crex_state=None, now=None):
    now = now or datetime.now()
    result = {
        "last_monitor": now, "next_monitor": now + timedelta(seconds=POLL_SECONDS),
        "poll_seconds": POLL_SECONDS,
        "current_over": None, "current_innings": None,
        "status": "WAITING_FOR_LIVE_STATE", "odds_condition": False,
        "over_condition": False, "launch_ready": False,
        "message": "Waiting for CREX innings/over and ProTrader BACK odds.",
        "diagnostic": "",
    }
    if not live_match:
        result.update(status="MATCH_NOT_IN_FEED",
                      message="Scheduled fixture is not currently in ProTrader In-play feed.",
                      diagnostic="No ProTrader live fixture/odds row was found.")
        return result
    if not crex_state or not crex_state.get("available"):
        reason = (crex_state or {}).get("reason", "CREX has not been checked yet.")
        result.update(status="CREX_UNAVAILABLE", message=reason,
                      diagnostic="ENTRY NOT TAKEN: " + reason)
        return result

    innings = crex_state.get("current_innings")
    current_over = crex_state.get("current_over")
    result.update(current_innings=innings, current_over=current_over,
                  crex_teams=crex_state.get("teams"), active_team=crex_state.get("active_team"))
    wanted_innings = 1 if str(strategy.get("innings", "Second Innings")).lower().startswith("first") else 2
    raw_target = strategy.get("over_number")
    from .scraper import parse_crex_over
    target_over = parse_crex_over(str(raw_target)) if raw_target is not None else None
    if target_over is None:
        target_over = _number(raw_target)
    if innings is None or current_over is None:
        result.update(status="LIVE_STATE_UNAVAILABLE",
                      message="CREX matched the fixture, but current batting innings/over is not readable.",
                      diagnostic="ENTRY NOT TAKEN: CREX live card did not expose a unique active innings and valid over.")
        return result

    # If the user selected First Innings but CREX is already in innings 2,
    # innings 1 is complete. Do not wait forever for an innings that has ended.
    # Validate the completed first-innings overs so an all-out innings that
    # ended before the configured target over is NOT treated as having reached it.
    completed_first_innings = False
    effective_over = current_over
    if innings != wanted_innings:
        if wanted_innings == 1 and innings >= 2:
            completed_over = _number(crex_state.get("completed_innings_over"))
            if completed_over is None:
                # User-configured transition rule: once CREX independently
                # confirms innings 2, treat innings 1 as completed and allow
                # the browser to verify the selected ProTrader runner. CREX
                # sometimes omits the completed side's .total-overs field.
                # If a completed over is actually available, still reject a
                # known early all-out before the configured target below.
                completed_first_innings = True
                effective_over = target_over if target_over is not None else current_over
                result["completed_innings_over_inferred"] = True
                result["completed_innings_over"] = None
            else:
                completed_first_innings = True
                effective_over = completed_over
                result["completed_innings_over"] = completed_over
            if completed_over is not None and (target_over is None or completed_over < target_over):
                result.update(
                    status="FIRST_INNINGS_ENDED_BEFORE_TARGET_OVER",
                    message=(f"First innings is complete at over {completed_over:.1f}; configured target is over "
                             f"{target_over:g}. Target over was not reached." if target_over is not None else
                             "First innings is complete, but the configured target over is invalid."),
                    diagnostic=(f"ENTRY NOT TAKEN: first innings ended at {completed_over:.1f}, before target over "
                                f"{target_over:g}. This can happen when a team is all out early." if target_over is not None else
                                "ENTRY NOT TAKEN: invalid target-over setting."),
                )
                return result
        else:
            result.update(status="WAITING_FOR_INNINGS",
                          message=f"CREX shows innings {innings}; waiting for {strategy.get('innings')}.",
                          diagnostic=f"Waiting for innings {wanted_innings}; CREX currently reports innings {innings}, over {current_over:.1f}.")
            result["poll_seconds"] = OVER_FAR_SECONDS
            result["next_monitor"] = now + timedelta(seconds=OVER_FAR_SECONDS)
            return result

    if not completed_first_innings and (target_over is None or current_over < target_over):
        over_poll = _adaptive_over_poll(current_over, target_over) if target_over is not None else OVER_FAR_SECONDS
        # V73: do not launch the browser before the configured over gate.
        # V72 launched one over early and then blocked inside the browser runner
        # on a second CREX polling loop, which could leave trade monitoring stuck.
        result.update(status="WAITING_FOR_TARGET_OVER",
                      launch_ready=False,
                      prelogin_ready=False,
                      poll_seconds=over_poll, next_monitor=now + timedelta(seconds=over_poll),
                      message=f"{strategy.get('innings')} · current over {current_over:.1f}; waiting for over {target_over:g}.",
                      diagnostic=f"Waiting for target over {target_over:g}; CREX current over is {current_over:.1f}; adaptive check in {over_poll}s. Browser/trade monitoring will launch only after the configured target gate is satisfied." )
        return result
    result["over_condition"] = True
    result["first_innings_completed"] = completed_first_innings
    result["effective_target_over"] = effective_over

    team_names = live_match.get("team_names") or []
    # CREX is the first-stage gate. Once its selected innings and target over
    # are satisfied, launch the authenticated ProTrader browser so that the
    # browser itself can read the selected runner's live third-BACK price.
    # Do NOT require an event-page third-BACK value before launching that
    # browser: doing so creates a circular dependency (login is needed to read
    # the odds, but the old gate waited for those odds before logging in).
    team = str(strategy.get("entry_team") or "").strip()
    is_favorites = team.casefold() == "favorites"
    idx = _team_index(team_names, team) if not is_favorites else None
    if is_favorites:
        # The authenticated browser reads both live Match Odds BACK quotes and
        # chooses the lower (favorite) at the actual entry decision point.
        result.update(status="FAVORITE_VERIFY_PENDING", launch_ready=True,
                      odds_condition=False, poll_seconds=POLL_SECONDS,
                      next_monitor=now + timedelta(seconds=POLL_SECONDS),
                      message="Target innings/over reached. ProTrader will compare both live BACK prices and evaluate only the favorite.",
                      diagnostic="FAVORITES MODE: browser-side live Match Odds comparison is authoritative; no match-list odds can authorize entry.")
        return result
    # Use verified event-page third-BACK odds when available. If not, the
    # match-card display odds may guide polling cadence only; they never
    # authorize an entry. This keeps CREX polling adaptive while ProTrader
    # independently verifies its own live third-BACK quote.
    odds = live_match.get("monitor_odds") or []
    estimate_source = "event_third_back"
    if not odds:
        odds = live_match.get("odds") or []
        estimate_source = "match_list_display_only"
    low = _number(strategy.get("entry_min_odds"))
    high = _number(strategy.get("entry_max_odds"))
    estimate = _number(odds[idx]) if idx is not None and idx < len(odds) else None
    poll_seconds = _adaptive_entry_poll(estimate, low, high)
    result["poll_seconds"] = poll_seconds or POLL_SECONDS
    result["next_monitor"] = now + timedelta(seconds=result["poll_seconds"])
    if estimate is not None:
        result["current_entry_odds"] = estimate
        result["poll_odds_source"] = estimate_source
        result["adaptive_poll_reason"] = (
            f"Display quote {estimate:.2f} is within five ticks of entry range; 10-second polling."
            if poll_seconds == NEAR_RANGE_SECONDS else
            f"Display quote {estimate:.2f}; normal 40-second polling."
        )
    if not live_match.get("odds_verified") or len(live_match.get("monitor_odds") or []) < 2:
        result.update(
            status="PROTRADER_VERIFY_PENDING",
            launch_ready=True,
            odds_condition=False,
            message=("CREX innings/target-over condition matched. Opening ProTrader "
                     "now to verify the selected team's live third-BACK price."),
            diagnostic=("CREX GATE PASSED. ProTrader browser login/event verification "
                        "is now required. No entry is authorized until the browser "
                        "independently verifies the selected runner's third BACK "
                        "price is inside the configured entry range.")
        )
        return result
    buffer = _number(strategy.get("prelogin_buffer")) or 0.50
    if low is None or high is None or low <= 1 or high < low:
        result.update(status="INVALID_ODDS_RANGE", message="Entry odds range is invalid.",
                      diagnostic="Correct the minimum and maximum entry odds.")
        return result
    if idx is None or idx >= len(odds):
        result.update(status="ODDS_UNAVAILABLE",
                      message=f"ProTrader BACK odds for '{team}' are unavailable or ambiguous.",
                      diagnostic=f"CREX innings/over matched, but ProTrader team mapping failed. Teams={team_names}; odds={odds}")
        return result
    price = _number(odds[idx])
    if price is None or price <= 1:
        result.update(status="ODDS_UNAVAILABLE", message=f"BACK odds for {team} are unavailable.",
                      diagnostic="Selected team's ProTrader BACK price could not be parsed.")
        return result

    odds_ok = low <= price <= high
    # Pre-login should happen as soon as odds are at/below max + buffer.
    # Do not require price >= min: prices can move back into the entry band.
    warmup_ok = price <= high + buffer
    actual_poll = _adaptive_entry_poll(price, low, high)
    result.update(current_entry_odds=price, odds_condition=odds_ok,
                  prelogin_limit=round(high + buffer, 2),
                  launch_ready=warmup_ok,
                  poll_seconds=actual_poll or POLL_SECONDS,
                  next_monitor=now + timedelta(seconds=actual_poll or POLL_SECONDS),
                  poll_odds_source="event_third_back",
                  adaptive_poll_reason=("Verified third-BACK quote is within five ticks of entry range; 10-second polling." if actual_poll == NEAR_RANGE_SECONDS else "Verified third-BACK quote is outside near-range; 40-second polling."))
    if odds_ok:
        result.update(status="ENTRY_CONDITIONS_MATCHED",
                      message=((f"First innings completed (CREX innings 2; final over unavailable) — {team} BACK {price:.2f} is within {low:.2f}–{high:.2f}." if result.get("completed_innings_over_inferred") else f"First innings completed at over {effective_over:.1f}; {team} BACK {price:.2f} is within {low:.2f}–{high:.2f}.") if completed_first_innings else
                               f"CREX {wanted_innings}{'st' if wanted_innings == 1 else 'nd'} innings · over {current_over:.1f}; {team} BACK {price:.2f} is within {low:.2f}–{high:.2f}."),
                      diagnostic=((f"ENTRY CONDITIONS MATCHED: CREX confirms innings 2; completed first-innings over unavailable, so the configured innings-transition rule is used. {team} BACK {price:.2f} in range {low:.2f}–{high:.2f}. Stake configured: ₹{_number(strategy.get('stake')) or 0:.2f}." if result.get("completed_innings_over_inferred") else f"ENTRY CONDITIONS MATCHED: first innings is complete (final over {effective_over:.1f}); {team} BACK {price:.2f} in range {low:.2f}–{high:.2f}. Stake configured: ₹{_number(strategy.get('stake')) or 0:.2f}.") if completed_first_innings else
                                  f"ENTRY CONDITIONS MATCHED: innings/target over and {team} BACK {price:.2f} in range {low:.2f}–{high:.2f}. Stake configured: ₹{_number(strategy.get('stake')) or 0:.2f}."))
    elif warmup_ok:
        result.update(status="PRELOGIN_READY",
                      message=f"Target over reached. {team} BACK {price:.2f} is approaching range; browser warm-up threshold is {high + buffer:.2f}.",
                      diagnostic=f"PRE-LOGIN: {team} BACK {price:.2f} <= max {high:.2f} + buffer {buffer:.2f}; browser can be opened early. Entry still waits for {low:.2f}–{high:.2f}.")
    else:
        result.update(status="ODDS_OUTSIDE_RANGE",
                      message=f"{team} third BACK {price:.2f} is above pre-login threshold {high + buffer:.2f}; waiting.",
                      diagnostic=f"Waiting: {team} third BACK {price:.2f}; entry range {low:.2f}–{high:.2f}; pre-login threshold {high + buffer:.2f}.")
    return result


def evaluate_tennis(strategy, live_match, now=None):
    """Tennis has no CREX innings or target-over gate; use ProTrader odds only."""
    now = now or datetime.now()
    result = {"last_monitor": now, "next_monitor": now + timedelta(seconds=POLL_SECONDS),
              "poll_seconds": POLL_SECONDS, "status": "WAITING_FOR_LIVE_STATE",
              "odds_condition": False, "over_condition": True, "launch_ready": False,
              "message": "Waiting for the selected tennis fixture and live odds.", "diagnostic": ""}
    if not live_match:
        result.update(status="MATCH_NOT_IN_FEED", message="Scheduled tennis fixture is not currently in ProTrader In-play feed.",
                      diagnostic="No matching live tennis fixture was found.")
        return result
    team_names = live_match.get("team_names") or []
    odds = live_match.get("monitor_odds") or live_match.get("odds") or []
    if len(team_names) != 2 or len(odds) < 2:
        result.update(status="ODDS_UNAVAILABLE", message="Both tennis player names and odds are not available yet.",
                      diagnostic="Entry not taken: two player names and two live odds are required.")
        return result
    values = [_number(x) for x in odds[:2]]
    if any(x is None or x <= 1 for x in values):
        result.update(status="ODDS_UNAVAILABLE", message="Valid live tennis odds are unavailable.",
                      diagnostic="Entry not taken: invalid player odds.")
        return result
    selected = str(strategy.get("entry_team") or "Favorites").strip()
    if selected.casefold() == "favorites":
        idx = 0 if values[0] <= values[1] else 1
        selected = team_names[idx]
    else:
        idx = _team_index(team_names, selected)
    if idx is None:
        result.update(status="PLAYER_NOT_FOUND", message="Selected player could not be matched to the scheduled fixture.",
                      diagnostic=f"Entry not taken: selected player {selected!r} is not one of {team_names!r}.")
        return result
    price = values[idx]
    low, high = _number(strategy.get("entry_min_odds")), _number(strategy.get("entry_max_odds"))
    result.update(selected_player=team_names[idx], current_entry_odds=price, odds_condition=bool(low is not None and high is not None and low <= price <= high))
    if result["odds_condition"]:
        result.update(status="ENTRY_RANGE_REACHED", launch_ready=True, message=f"{team_names[idx]} is favourite/selected at {price:.2f}, within the configured entry range.", diagnostic="Tennis entry conditions met using ProTrader odds only.")
        return result
    poll = _adaptive_entry_poll(price, low, high)
    result.update(status="ODDS_OUTSIDE_RANGE", poll_seconds=poll or POLL_SECONDS,
                  next_monitor=now + timedelta(seconds=poll or POLL_SECONDS),
                  message=f"{team_names[idx]} odds {price:.2f} are outside the configured entry range.",
                  diagnostic=f"Waiting for selected player odds to enter {low}–{high}.")
    return result
