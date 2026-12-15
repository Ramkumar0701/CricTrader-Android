from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_browser_entry_regex_uses_single_js_escapes_in_raw_string():
    source = (ROOT / "app" / "browser_runner.py").read_text(encoding="utf-8")
    start = source.index('info = page.evaluate(r"""(({low, high, entryTeam, favorites}) => {')
    end = source.index('})""", {"low":low,"high":high,"entryTeam":entry_team,"favorites":favorites_mode})', start)
    block = source[start:end]
    assert r'\s' in block
    assert r'\d' in block
    assert r'\\s' not in block
    assert r'\\d' not in block


def test_browser_entry_uses_third_numeric_back_not_third_visible_cell():
    source = (ROOT / "app" / "browser_runner.py").read_text(encoding="utf-8")
    assert ".map(el=>({el,price:priceOf(el)})).filter(x=>x.price!==null)" in source
    assert "const selectedBack=backs[2]" not in source  # runner quotes are normalized per runner in the Favorites-aware selector
    assert "backs[2].price" in source
    assert "favorite.el.click()" in source
    assert "favorite.price<low||favorite.price>high" in source
    assert "underdog will not be selected" in source


def test_scraper_filters_non_numeric_back_cells_before_third_quote():
    source = (ROOT / "app" / "scraper.py").read_text(encoding="utf-8")
    assert "const numericBacks = backs.map" in source
    assert "backs: numericBacks" in source
