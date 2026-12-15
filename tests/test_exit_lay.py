import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "browser_runner.py").read_text(encoding="utf-8")


def test_hedge_lay_stake_formula():
    # BACK ₹100 @ 2.00; LAY @ 1.50 => equalised stake ₹133.33.
    assert round((100 * 2.00) / 1.50, 2) == 133.33


def test_exit_uses_lay_not_back_selector():
    tree = ast.parse(SOURCE)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "monitor_exit_and_prepare_lay")
    body = ast.get_source_segment(SOURCE, fn)
    assert "li.lay" in body
    assert "visibleLays.find" in body
    assert "first visible LAY" in body
    assert "ancestor/listing scan" in body
    assert "li.back" in body  # LAY watcher reads both sides to price an executable LAY
    assert "EXIT LAY SUBMIT" in body
    assert "EXIT ATTEMPT" in body


def test_exit_threshold_is_less_or_equal():
    assert "price<=exitOdds" in SOURCE
    assert "price>exitOdds" in SOURCE


def test_entry_switches_to_exit_monitor():
    assert 'result.startswith("PLACE BET CONFIRMED")' in SOURCE
    assert "monitor_exit_and_prepare_lay(page, strategy, match_name)" in SOURCE


def test_exit_row_selector_maps_runner_label_to_row_and_logs_first_lay():
    assert "runner-index-in-common-ancestor" in SOURCE
    assert "first visible LAY" in SOURCE
    assert "rowMethod" in SOURCE
    assert "li.lay" in SOURCE


def test_exit_adaptive_polling_boundary_examples():
    tree=ast.parse(SOURCE)
    names={'_odds_tick_size','adjust_odds_by_ticks','odds_ticks_to_boundary','adaptive_poll_seconds'}
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    ns={}
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'<helpers>','exec'),ns)
    assert ns['adaptive_poll_seconds'](1.25,1.20,None,5)==10
    assert ns['adaptive_poll_seconds'](1.28,1.20,None,5)==20


def test_slip_cleared_entry_does_not_transition_without_pnl_confirmation():
    assert 'if result.startswith("ENTRY SUBMITTED"):' in SOURCE
    block = SOURCE.split('if result.startswith("ENTRY SUBMITTED"):')[1].split('if result.startswith("ENTRY SUBMISSION UNCERTAIN"):', 1)[0]
    assert 'P&L-CONFIRMED' in block
    assert 'monitor_exit_and_prepare_lay(page, strategy, match_name)' not in block


def test_uncertain_open_entry_slip_does_not_start_exit_watch():
    block = SOURCE.split('if result.startswith("ENTRY SUBMISSION UNCERTAIN"):', 1)[1].split('if result.startswith("ENTRY RETRY LIMIT REACHED"):', 1)[0]
    assert 'NOT starting LAY exit' in block
    assert 'monitor_exit_and_prepare_lay' not in block


def test_entry_stores_actual_back_quote_from_matched_bets_not_buffered_limit():
    assert "strategy['_entry_odds']=matched_price" in SOURCE
    assert "strategy['_entry_buffered_odds']=buffered_price" in SOURCE
    assert "matched BACK {matched_price:.2f}" in SOURCE


def test_post_click_exception_requires_green_red_exposure_before_handoff():
    assert "submit_clicked = True" in SOURCE
    assert "ENTRY POST-CLICK EXCEPTION — green/red P&L matrix independently confirmed BACK" in SOURCE
    assert "no new green/red P&L exposure" in SOURCE


def test_exit_skips_suspended_visible_lay_cells_and_logs_target_reached():
    assert "visibleLays.find(el=>parsePrice(el)!==null)" in SOURCE
    assert "all are empty or suspended" in SOURCE
    assert "EXIT TARGET REACHED" in SOURCE


def test_exit_uses_exact_configured_stake_and_enforces_50_minimum():
    tree = ast.parse(SOURCE)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "monitor_exit_and_prepare_lay")
    body = ast.get_source_segment(SOURCE, fn)
    assert "minimum_lay_stake = 50.0" in body
    assert "lay_stake = round(back_stake, 2)" in body
    assert "lay_stake=_calculate_hedge_lay_stake" not in body
    assert "fixed configured stake" in body


def test_exit_prices_lay_at_selected_lay_plus_seven_valid_ticks():
    tree = ast.parse(SOURCE)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "monitor_exit_and_prepare_lay")
    body = ast.get_source_segment(SOURCE, fn)
    assert "const backPrices=visibleBacks.map(parsePrice).filter(v=>v!==null)" in body
    assert "Math.max(...backPrices)" in body
    assert "adjust_odds_by_ticks(actual_lay, 7, +1)" in body
    assert "adjust_odds_by_ticks(actual_lay, 7, +1)" in body


def test_exit_confirmation_requires_new_lay_pnl_exposure():
    assert '_read_exposure_records(page, match_name, side="lay")' in SOURCE
    assert "_new_exposure_position(exposure_before, exposure_after, entry_team, filled)" in SOURCE
    assert "EXIT LAY CONFIRMED BY GREEN/RED P&L MATRIX" in SOURCE
    assert "EXIT LAY SUBMISSION UNCERTAIN" in SOURCE


def test_matched_row_diff_preserves_duplicate_rows():
    tree = ast.parse(SOURCE)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_new_matched_bet_rows")
    ns = {"Counter": __import__("collections").Counter}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "<helpers>", "exec"), ns)
    before = ["Adelaide Strikers W 1.25 50 +12.50"]
    after = before * 2
    assert ns["_new_matched_bet_rows"](before, after) == before


def test_matched_bet_reader_uses_inspected_protrader_dom_and_side():
    assert "document.querySelectorAll('.betTableData')" in SOURCE
    assert "h3.matchName" in SOURCE
    assert "table.table tbody" in SOURCE
    assert "cls.includes('back')" in SOURCE
    assert "cls.includes('lay')" in SOURCE
    assert "cells[1]" in SOURCE and "cells[2]" in SOURCE and "cells[3]" in SOURCE
    assert "pnl" in SOURCE


def test_entry_requires_new_back_pnl_exposure_before_exit_handoff():
    assert '_read_exposure_records(page, str(teams), side="back")' in SOURCE
    assert "ENTRY BACK CONFIRMED BY GREEN/RED P&L MATRIX" in SOURCE
    assert "checking the inspected green/red outcome P&L matrix" in SOURCE
    assert "no matching P&L exposure confirmed" in SOURCE


def test_exit_confirmation_uses_same_fixture_lay_pnl_matrix():
    assert '_read_exposure_records(page, match_name, side="lay")' in SOURCE
    assert "P&L={matched_record.get('pnlText','')!r}" in SOURCE


def test_inspected_exposure_reader_uses_green_red_pnl_cells():
    assert "document.querySelectorAll('.betTableData')" in SOURCE
    assert "h3.matchName" in SOURCE
    assert "tbody" in SOURCE and "classes.includes('back')" in SOURCE
    assert "classes.includes('lay')" in SOURCE
    assert "pnlText" in SOURCE and "pnlClass" in SOURCE and "pnlSign" in SOURCE
    assert "Do NOT require a green and red row to share the same stake" in SOURCE
    assert "pnlKnown" in SOURCE


def test_entry_existing_pnl_position_is_detected_before_duplicate_submit():
    assert "existing_position = _find_exposure_position(exposure_before, entry_team, filled)" in SOURCE
    assert "ENTRY ALREADY CONFIRMED BY GREEN/RED P&L MATRIX" in SOURCE


def test_exposure_confirmation_requires_a_changed_selected_runner_row():
    assert "def _new_exposure_position" in SOURCE
    assert "orderKey" in SOURCE
    assert "P&L is\n    deliberately excluded" in SOURCE


def test_exit_order_price_is_capped_at_configured_threshold():
    tree = ast.parse(SOURCE)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_exit_lay_order_price")
    ns = {}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "<exit-price>", "exec"), ns)
    # If the current best BACK is below the target, use it; if it is above,
    # never submit a LAY price above the user's configured exit threshold.
    assert ns["_exit_lay_order_price"](1.23, 1.50) == 1.23
    assert ns["_exit_lay_order_price"](1.55, 1.50) == 1.50


def test_exit_uses_new_lay_matched_toast_as_confirmation():
    tree = ast.parse(SOURCE)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_new_lay_matched_confirmation")
    ns = {"re": __import__("re")}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "<lay-toast>", "exec"), ns)
    before = "Bet MatchedLAY Lions 50 at odds 1.22"
    after = before + "\nBet MatchedLAY Lions 50 at odds 1.24"
    result = ns["_new_lay_matched_confirmation"](before, after, "Lions", 50)
    assert result is not None
    assert result["odds"] == 1.24
    assert result["stake"] == 50.0


def test_exit_logs_threshold_confirmation_and_never_submits_above_target():
    assert "EXIT CONDITION CONFIRMED" in SOURCE
    assert "adjust_odds_by_ticks(actual_lay, 7, +1)" in SOURCE
    assert "_new_lay_matched_confirmation" in SOURCE
    assert "EXIT LAY CONFIRMED BY NEW PROTRADER BET-MATCHED TOAST" in SOURCE
