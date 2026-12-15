from app.monitoring import evaluate_tennis

def test_tennis_favorite_uses_lower_live_back_odds_and_no_crex_gate():
    strategy = {"entry_team": "Favorites", "entry_min_odds": 1.15, "entry_max_odds": 1.30}
    live = {"teams": "Player A vs Player B", "team_names": ["Player A", "Player B"], "odds": [1.22, 3.4], "monitor_odds": [1.24, 3.5]}
    result = evaluate_tennis(strategy, live)
    assert result["launch_ready"] is True
    assert result["selected_player"] == "Player A"
    assert result["current_entry_odds"] == 1.24

def test_tennis_does_not_launch_when_favorite_outside_range():
    strategy = {"entry_team": "Favorites", "entry_min_odds": 1.15, "entry_max_odds": 1.20}
    live = {"teams": "Player A vs Player B", "team_names": ["Player A", "Player B"], "odds": [1.25, 3.4]}
    result = evaluate_tennis(strategy, live)
    assert result["launch_ready"] is False
    assert result["status"] == "ODDS_OUTSIDE_RANGE"

def test_tennis_explicit_player_selection():
    strategy = {"entry_team": "Player B", "entry_min_odds": 3.0, "entry_max_odds": 4.0}
    live = {"team_names": ["Player A", "Player B"], "odds": [1.25, 3.5]}
    result = evaluate_tennis(strategy, live)
    assert result["launch_ready"] is True
    assert result["selected_player"] == "Player B"
