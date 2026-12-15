import app.database as db


def test_strategy_defaults_are_persistent_and_do_not_touch_scheduled_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    defaults = db.get_strategy_defaults()
    assert defaults["innings"] == "Second Innings"
    assert defaults["target_over"] == 16
    assert defaults["entry_team"] == "Favorites"
    db.save_selections([{"match_key": "old", "teams": "A vs B", "odds": [1.5, 2.0]}])
    db.update_match_config("old", 12, 1.4, 1.8, 1.03, 250, "A", True, "AUTO", "First Innings", "A", "B", 0.5)
    db.save_strategy_defaults({
        "innings": "First Innings", "target_over": 8, "entry_team": "Team B",
        "stake": 300, "entry_min_odds": 1.5, "entry_max_odds": 2.0,
        "exit_odds": 1.04, "prelogin_buffer": 0.7,
    })
    assert db.get_strategy_defaults()["target_over"] == 8
    old = db.get_selected()[0]
    assert old["over_number"] == 12
    assert old["stake"] == 250
    assert old["innings"] == "First Innings"
    assert old["entry_team"] == "A"


def test_invalid_default_odds_are_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    try:
        db.save_strategy_defaults({"entry_min_odds": 2.0, "entry_max_odds": 1.5})
    except ValueError as exc:
        assert "cannot exceed" in str(exc)
    else:
        raise AssertionError("Invalid odds range should be rejected")


def test_selected_matches_persist_sport_without_changing_cricket_default(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "sports.db")
    db.init_db()
    db.save_selections([
        {"match_key": "cric-1", "teams": "A vs B", "odds": [1.2, 3.0]},
        {"match_key": "ten-1", "sport": "tennis", "teams": "Player A vs Player B", "odds": [1.3, 3.1]},
    ])
    rows = {row["match_key"]: row for row in db.get_selected()}
    assert rows["cric-1"]["sport"] == "cricket"
    assert rows["ten-1"]["sport"] == "tennis"


def test_cricket_and_tennis_strategy_defaults_are_isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "sport_defaults.db")
    db.init_db()
    db.save_strategy_defaults({"entry_min_odds": 1.25, "entry_max_odds": 1.55}, sport="tennis")
    db.save_strategy_defaults({"entry_min_odds": 1.10, "entry_max_odds": 1.30}, sport="cricket")
    assert db.get_strategy_defaults("tennis")["entry_min_odds"] == 1.25
    assert db.get_strategy_defaults("tennis")["entry_max_odds"] == 1.55
    assert db.get_strategy_defaults("cricket")["entry_min_odds"] == 1.10
    assert db.get_strategy_defaults("cricket")["entry_max_odds"] == 1.30
