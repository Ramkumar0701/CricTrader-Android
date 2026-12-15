from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_fixture_navigation_walks_to_clickable_parent_divs():
    source = (ROOT / "app" / "browser_runner.py").read_text(encoding="utf-8")
    start = source.index("def open_selected_fixture_by_name(")
    end = source.index("\n\ndef open_match_for_review(", start)
    block = source[start:end]
    assert "node.hasAttribute('onclick')" in block
    assert "style.cursor === 'pointer'" in block
    assert "const rowLike = /match|event|fixture|sports|inplay|market|row|card/" in block
    assert "target.click()" in block


def test_fixture_navigation_retries_and_logs_dom_diagnostics():
    source = (ROOT / "app" / "browser_runner.py").read_text(encoding="utf-8")
    start = source.index("def open_selected_fixture_by_name(")
    end = source.index("\n\ndef open_match_for_review(", start)
    block = source[start:end]
    assert "for attempt in range(2)" in block
    assert "FIXTURE SCAN DIAGNOSTIC" in block
    assert "FIXTURE ROW CLICKED" in block
    assert "FIXTURE MATCH FAILED" in block


def test_fixture_navigation_can_follow_event_detail_link_or_verify_spa_market():
    source = (ROOT / "app" / "browser_runner.py").read_text(encoding="utf-8")
    start = source.index("def open_selected_fixture_by_name(")
    end = source.index("\n\ndef open_match_for_review(", start)
    block = source[start:end]
    assert 'a[href*="event-detail"]' in block
    assert "page.goto(candidate" in block
    assert ".marketOdd .oddsRow.runnerOdds" in block
    assert "Selected fixture event-detail URL loaded" in block
