import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'app' / 'browser_runner.py').read_text(encoding='utf-8')
TREE = ast.parse(SOURCE)


def _helpers():
    names = {'_odds_tick_size', 'adjust_odds_by_ticks', 'odds_ticks_to_boundary', 'adaptive_poll_seconds'}
    nodes = [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in names]
    ns = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<adaptive_helpers>', 'exec'), ns)
    return ns


def test_entry_near_upper_or_lower_boundary_uses_10_seconds():
    h = _helpers()
    assert h['adaptive_poll_seconds'](1.25, 1.10, 1.20) == 10  # exactly 5 ticks above max
    assert h['adaptive_poll_seconds'](1.05, 1.10, 1.20) == 10  # exactly 5 ticks below min
    assert h['adaptive_poll_seconds'](1.30, 1.10, 1.20) == 20  # 6 ticks above max


def test_entry_inside_range_is_immediate():
    h = _helpers()
    assert h['adaptive_poll_seconds'](1.16, 1.10, 1.20) == 0


def test_exit_near_threshold_uses_10_seconds_else_40():
    h = _helpers()
    assert h['adaptive_poll_seconds'](1.14, 1.09, None) == 10  # 5 ticks above target
    assert h['adaptive_poll_seconds'](1.15, 1.09, None) == 20  # 6 ticks above target


def test_entry_and_exit_retry_and_place_bet_are_browser_side():
    entry = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == 'choose_back_and_fill_stake')
    exit_fn = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == 'monitor_exit_and_prepare_lay')
    entry_src = ast.get_source_segment(SOURCE, entry)
    exit_src = ast.get_source_segment(SOURCE, exit_fn)
    assert "ENTRY REJECTED BY BET-SLIP RESPONSE" in entry_src
    assert "place_btn.click()" in entry_src
    assert "EXIT LAY NOT MATCHED" in exit_src
    assert "place_btn.click()" in exit_src
    assert "adjust_odds_by_ticks(actual_lay, 7, +1)" in exit_src
    assert "EXIT LAY CONFIRMED BY GREEN/RED P&L MATRIX" in exit_src
    assert "page.wait_for_timeout(poll*1000)" in exit_src


def test_exit_checks_immediately_after_entry_confirmation():
    assert 'monitor_exit_and_prepare_lay(page, strategy, match_name)' in SOURCE
    assert 'result.startswith("PLACE BET CONFIRMED")' in SOURCE


def test_unverified_match_card_quote_uses_adaptive_poll_but_does_not_authorize_entry():
    from datetime import datetime
    from app.monitoring import evaluate
    strategy={"innings":"First Innings","over_number":10,"entry_team":"Hobart Hurricanes",
              "entry_min_odds":1.06,"entry_max_odds":1.20,"prelogin_buffer":0.50,"stake":50}
    crex={"available":True,"current_innings":1,"current_over":10.0,"teams":["HBH","ADS"]}
    live={"team_names":["Hobart Hurricanes","Adelaide Strikers"],"monitor_odds":[],
          "odds":[1.25,2.10],"odds_verified":False}
    result=evaluate(strategy,live,crex,now=datetime(2026,1,1))
    assert result["status"] == "PROTRADER_VERIFY_PENDING"
    assert result["poll_seconds"] == 10
    assert result["next_monitor"] == datetime(2026,1,1,0,0,10)
    assert result["odds_condition"] is False


def test_unverified_quote_far_from_range_keeps_40_second_poll():
    from datetime import datetime
    from app.monitoring import evaluate
    strategy={"innings":"First Innings","over_number":10,"entry_team":"Hobart Hurricanes",
              "entry_min_odds":1.06,"entry_max_odds":1.20,"prelogin_buffer":0.50,"stake":50}
    crex={"available":True,"current_innings":1,"current_over":10.0,"teams":["HBH","ADS"]}
    live={"team_names":["Hobart Hurricanes","Adelaide Strikers"],"monitor_odds":[],
          "odds":[1.32,2.10],"odds_verified":False}
    result=evaluate(strategy,live,crex,now=datetime(2026,1,1))
    assert result["status"] == "PROTRADER_VERIFY_PENDING"
    assert result["poll_seconds"] == 40


def test_adaptive_odds_three_tiers():
    h = _helpers()
    assert h['adaptive_poll_seconds'](1.40, 1.10, 1.20) == 40
    assert h['adaptive_poll_seconds'](1.30, 1.10, 1.20) == 20
    assert h['adaptive_poll_seconds'](1.25, 1.10, 1.20) == 10


def test_adaptive_over_monitoring_intervals():
    from datetime import datetime
    from app.monitoring import evaluate
    strategy={"innings":"Second Innings","over_number":47,"entry_team":"Favorites",
              "entry_min_odds":1.13,"entry_max_odds":1.20,"prelogin_buffer":0.50,"stake":50}
    live={"team_names":["Team A","Team B"],"odds":[1.16,2.2]}
    base=datetime(2026,1,1)
    for current, expected in [(45.0,60),(46.0,15),(46.8,5)]:
        crex={"available":True,"current_innings":2,"current_over":current,"teams":["A","B"]}
        result=evaluate(strategy,live,crex,now=base)
        assert result["status"] == "WAITING_FOR_TARGET_OVER"
        assert result["launch_ready"] is False
        assert result["poll_seconds"] == expected
        assert result["next_monitor"] == base.replace() + __import__('datetime').timedelta(seconds=expected)
