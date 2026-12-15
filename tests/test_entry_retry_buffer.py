import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'app' / 'browser_runner.py').read_text(encoding='utf-8')
TREE = ast.parse(SOURCE)


def _load_helpers():
    ns = {}
    nodes = [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in {'_odds_tick_size', 'adjust_odds_by_ticks'}]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<odds_helpers>', 'exec'), ns)
    return ns['adjust_odds_by_ticks']


def test_back_buffer_is_seven_valid_ticks_lower():
    adjust = _load_helpers()
    assert adjust(1.08, 5, -1) == 1.03
    assert adjust(1.16, 5, -1) == 1.11


def test_lay_buffer_is_seven_valid_ticks_higher():
    adjust = _load_helpers()
    assert adjust(1.09, 5, +1) == 1.14


def test_tick_ladder_handles_price_band_boundary():
    adjust = _load_helpers()
    assert adjust(2.02, 2, -1) == 1.99
    assert adjust(1.99, 2, +1) == 2.02


def test_entry_uses_slip_odds_input_and_retries_explicit_rejection():
    fn = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == 'choose_back_and_fill_stake')
    body = ast.get_source_segment(SOURCE, fn)
    assert "page.locator('#bet-slip-0')" in body
    assert 'adjust_odds_by_ticks(market_price, 5, -1)' in body
    assert 'ENTRY REJECTED BY BET-SLIP RESPONSE' in body
    assert '_cancel_entry_slip(page)' in body
    assert 'for attempt in range(1, max_attempts + 1)' in body
    assert 'page.wait_for_timeout(5000)' not in body


def test_exit_uses_selected_lay_price_plus_seven_valid_ticks():
    fn = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == 'monitor_exit_and_prepare_lay')
    body = ast.get_source_segment(SOURCE, fn)
    assert 'const backPrices=visibleBacks.map(parsePrice).filter(v=>v!==null)' in body
    assert 'Math.max(...backPrices)' in body
    assert 'adjust_odds_by_ticks(actual_lay, 7, +1)' in body
    assert 'adjust_odds_by_ticks(actual_lay, 7, +1)' in body
    assert 'slip_odds.fill' in body
