from app.scraper import parse_crex_match_completion
from app.browser_runner import _protrader_match_unavailable


class FakeLocator:
    def __init__(self, text): self.text = text
    def inner_text(self, timeout=None): return self.text

class FakePage:
    def __init__(self, text): self.text = text
    def locator(self, selector): return FakeLocator(self.text)


def test_protrader_explicit_back_entries_unavailable_signal():
    found, text = _protrader_match_unavailable(FakePage("No protection. BACK entries available"))
    assert found and "BACK entries available" in text


def test_empty_odds_or_generic_unavailable_text_is_not_terminal_signal():
    found, _ = _protrader_match_unavailable(FakePage("BACK odds temporarily unavailable"))
    assert not found


def test_t20_completes_when_second_innings_reaches_20_overs():
    result = parse_crex_match_completion("Women's T20 match", 2, 20.0)
    assert result["match_format"] == "T20" and result["match_completed"]


def test_odi_does_not_complete_at_20_overs():
    result = parse_crex_match_completion("One Day International ODI", 2, 20.0)
    assert result["match_format"] == "ODI" and not result["match_completed"]


def test_short_chase_result_text_completes_t20():
    result = parse_crex_match_completion("T20 · Team A won by 6 wickets", 2, 18.4)
    assert result["match_completed"] and result["completion_signal"] == "CREX result text"


def test_test_match_requires_result_signal_not_overs_limit():
    result = parse_crex_match_completion("Test Match", 2, 150.0)
    assert result["match_format"] == "TEST" and not result["match_completed"]
