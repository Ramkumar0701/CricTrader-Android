from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_scheduled_browser_switches_to_tennis_before_fixture_navigation():
    source = (ROOT / "app" / "browser_runner.py").read_text(encoding="utf-8")
    helper_start = source.index("def select_protrader_sport(")
    helper_end = source.index("\n\ndef open_match_for_review(", helper_start)
    helper = source[helper_start:helper_end]
    assert '"li#Tennis a"' in helper
    assert "SPORT SELECTION CONFIRMED" in helper
    assert "Could not switch ProTrader to Tennis" in helper
    open_start = source.index("def open_match_for_review(")
    call_at = source.index('select_protrader_sport(page, strategy.get("sport", "cricket"), match_name)', open_start)
    fixture_at = source.index("open_selected_fixture_by_name(page, match_name)", open_start)
    assert call_at < fixture_at
