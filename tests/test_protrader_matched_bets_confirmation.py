"""Regression tests for the user-inspected ProTrader Matched Bets DOM."""
from collections import Counter
from pathlib import Path
import ast
import re

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "browser_runner.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)

def _load_helpers(*names):
    nodes = [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in names]
    namespace = {"re": re, "Counter": Counter}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<matched-bet-helpers>", "exec"), namespace)
    return namespace


def test_single_matching_back_row_confirms_without_same_stake_green_and_red_pair():
    helpers = _load_helpers("_find_exposure_position")
    find = helpers["_find_exposure_position"]
    records = [
        {"side": "back", "runner": "Lions", "odds": 1.36, "stake": 50.0,
         "pnl": 18.0, "pnlText": "+18.00", "pnlClass": "tgreen"},
        {"side": "lay", "runner": "Lions", "odds": 1.32, "stake": 157.0,
         "pnl": -50.24, "pnlText": "-50.24", "pnlClass": "tred"},
    ]
    assert find([r for r in records if r["side"] == "back"], "Lions", 50.0) == records[0]


def test_matched_row_with_zero_pnl_still_confirms_order_presence():
    helpers = _load_helpers("_find_exposure_position")
    record = {"side": "back", "runner": "Lions", "odds": 1.36, "stake": 50.0,
              "pnl": 0.0, "pnlKnown": True, "pnlText": "0.00"}
    assert helpers["_find_exposure_position"]([record], "Lions", 50.0) is record


def test_pnl_changes_do_not_look_like_a_new_order():
    helpers = _load_helpers("_new_exposure_position")
    before = [{"orderKey": "lionsvwestern|back|lions|1.36|50.00", "match": "Lions v Western Province",
               "side": "back", "runner": "Lions", "odds": 1.36, "stake": 50.0, "pnl": 18.0}]
    after = [{**before[0], "pnl": 25.0, "pnlText": "+25.00"}]
    assert helpers["_new_exposure_position"](before, after, "Lions", 50.0) is None


def test_duplicate_identical_order_is_detected_by_multiset_count():
    helpers = _load_helpers("_new_exposure_position")
    row = {"orderKey": "lionsvwestern|back|lions|1.36|50.00", "match": "Lions v Western Province",
           "side": "back", "runner": "Lions", "odds": 1.36, "stake": 50.0, "pnl": 18.0}
    after_new = [{**row}, {**row, "pnl": 22.0}]
    matched = helpers["_new_exposure_position"]([row], after_new, "Lions", 50.0)
    assert matched is not None
    assert matched["stake"] == 50.0


def test_exact_inspected_back_lay_dom_is_used_for_order_confirmation():
    assert "document.querySelectorAll('.betTableData')" in SOURCE
    assert "h3.matchName" in SOURCE
    assert "table.table tbody" in SOURCE
    assert "classes.includes('back')" in SOURCE
    assert "classes.includes('lay')" in SOURCE
    assert "cells[0]" in SOURCE and "cells[1]" in SOURCE and "cells[2]" in SOURCE and "cells[3]" in SOURCE
    assert "const orderKey=[matchKey,rowSide,runnerKey,odds.toFixed(2),stake.toFixed(2)]" in SOURCE


def test_suspended_response_is_treated_as_explicit_rejection_for_fresh_retry():
    helpers = _load_helpers("_is_order_rejection_text")
    reject = helpers["_is_order_rejection_text"]
    assert reject("SUSPENDED\nMin 50 | Max 300000")
    assert reject("Odds changed. Please reselect")
    assert not reject("Minimum Bet: 50 | Maximum Bet: 300000")


def test_exit_open_unmatched_slip_is_cleared_then_checked_for_late_matched_row():
    fn = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == "monitor_exit_and_prepare_lay")
    body = ast.get_source_segment(SOURCE, fn)
    assert "if reject or (slip_open and current_stake" in body
    assert "_cancel_entry_slip(page)" in body
    assert "EXIT LATE MATCH CONFIRMATION" in body
    assert "EXIT RETRY LIMIT REACHED" in body


def test_entry_waits_and_rechecks_when_market_has_too_few_numeric_back_quotes():
    fn = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == "choose_back_and_fill_stake")
    body = ast.get_source_segment(SOURCE, fn)
    assert "fewer than three visible numeric back quotes" in body
    assert "page.wait_for_timeout(1000)" in body


def test_trade_report_confirmation_is_written_only_after_matched_row():
    assert "ENTRY BACK CONFIRMED BY GREEN/RED P&L MATRIX" in SOURCE
    assert 'progress(match_key, "entry_taken"' in SOURCE
    assert 'progress(strategy.get("match_key"), "exit_taken"' in SOURCE


def test_matched_bets_heading_matches_final_fixture_segment_not_competition_breadcrumb():
    # The caller supplies the full ProTrader breadcrumb; the inspected P&L
    # panel heading contains only the two team names.
    assert "fixturePart=String(matchName||'').split(/[\\\\/|]/).pop().trim()" in SOURCE
    assert "fixtureTeams.every(t=>t.length>0&&n.includes(t))" in SOURCE
    assert "words.filter(w=>w.length>=4).every" not in SOURCE


def test_both_back_and_lay_exposure_readers_use_fixture_only_matching():
    assert SOURCE.count("const fixtureTeams=fixturePart.split(/\\s+") >= 2
    assert SOURCE.count("const matchMatches=s=>{") >= 2


def test_new_bet_matched_toast_confirms_team_stake_and_matched_odds():
    helpers = _load_helpers("_new_bet_matched_confirmation")
    confirm = helpers["_new_bet_matched_confirmation"]
    before = "Matched Bets"
    after = "Matched Bets\\nBet MatchedBACK Lions 50.0 at odds 1.22"
    result = confirm(before, after, "Lions", 50.0)
    assert result == {
        "runner": "Lions", "stake": 50.0, "odds": 1.22,
        "confirmation": "Bet MatchedBACK Lions 50.0 at odds 1.22",
    }


def test_old_bet_matched_toast_does_not_confirm_another_order():
    helpers = _load_helpers("_new_bet_matched_confirmation")
    confirm = helpers["_new_bet_matched_confirmation"]
    old = "Bet MatchedBACK Lions 50.0 at odds 1.22"
    assert confirm(old, old, "Lions", 50.0) is None
    assert confirm("", old, "Lions", 100.0) is None
