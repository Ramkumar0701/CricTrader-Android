from app.scraper import ProTraderScraper


def test_fetch_both_restarts_once_after_chromium_page_crash(monkeypatch):
    scraper = ProTraderScraper()
    calls = {"start": 0, "close": 0, "load": 0}

    def fake_start():
        calls["start"] += 1

    def fake_close():
        calls["close"] += 1

    def fake_load(tab, category):
        calls["load"] += 1
        if calls["load"] == 1:
            raise RuntimeError("Page.goto: Page crashed")
        if category == "inplay":
            return [{"teams": "Team A vs Team B"}]
        return [{"teams": "Team C vs Team D"}]

    monkeypatch.setattr(scraper, "start", fake_start)
    monkeypatch.setattr(scraper, "close", fake_close)
    monkeypatch.setattr(scraper, "_load_category", fake_load)

    live, upcoming = scraper.fetch_both()

    assert live == [{"teams": "Team A vs Team B"}]
    assert upcoming == [{"teams": "Team C vs Team D"}]
    assert calls == {"start": 2, "close": 1, "load": 3}


def test_page_crash_error_classifier_is_specific():
    assert ProTraderScraper._is_browser_crash_error(RuntimeError("Page.goto: Page crashed"))
    assert ProTraderScraper._is_browser_crash_error(RuntimeError("TargetClosedError: Target page closed"))
    assert not ProTraderScraper._is_browser_crash_error(RuntimeError("Could not find Today tab"))
