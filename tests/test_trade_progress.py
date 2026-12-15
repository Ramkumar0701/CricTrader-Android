from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

from app.database import init_db, connect, update_trade_progress, get_trade_progress


def test_trade_progress_keeps_four_milestones_and_details(tmp_path, monkeypatch):
    import app.database as database
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "progress.db")
    init_db()
    update_trade_progress("match-1", "entry_monitoring_started")
    update_trade_progress("match-1", "entry_taken", {
        "entry_team": "Lions", "entry_odds": 1.52, "entry_stake": 100.0
    })
    update_trade_progress("match-1", "exit_monitoring_started")
    state = get_trade_progress("match-1")
    assert state["entry_monitoring_started"] == 1
    assert state["entry_taken"] == 1
    assert state["entry_team"] == "Lions"
    assert state["entry_odds"] == 1.52
    assert state["entry_stake"] == 100.0
    assert state["exit_monitoring_started"] == 1
    assert state["exit_taken"] == 0


def test_edit_updates_do_not_clear_prior_entry_or_exit_state(tmp_path, monkeypatch):
    import app.database as database
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "progress.db")
    init_db()
    update_trade_progress("match-2", "entry_taken", {
        "entry_team": "Lions", "entry_odds": 1.53, "entry_stake": 100.0
    })
    update_trade_progress("match-2", "exit_monitoring_started")
    update_trade_progress("match-2", "exit_taken", {
        "exit_team": "Lions", "exit_odds": 1.45, "exit_stake": 100.0
    })
    state = get_trade_progress("match-2")
    assert state["entry_taken"] == 1
    assert state["exit_monitoring_started"] == 1
    assert state["exit_taken"] == 1
    assert state["exit_odds"] == 1.45


def test_saving_strategy_sets_entry_monitoring_milestone_immediately():
    source = (ROOT / "streamlit_app.py").read_text(encoding="utf-8")
    assert 'update_trade_progress(key, "entry_monitoring_started")' in source
    assert source.index('update_match_config(key, target_over') < source.index('update_trade_progress(key, "entry_monitoring_started")')


def test_persistent_error_timer_resets_only_when_error_changes(tmp_path, monkeypatch):
    import app.database as database
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "progress.db")
    init_db()
    first = database.record_trade_error("match-error", "market unavailable")
    second = database.record_trade_error("match-error", "market unavailable")
    assert first == second
    third = database.record_trade_error("match-error", "different error")
    assert third != first


def test_error_timeout_marks_match_completed_without_entry(tmp_path, monkeypatch):
    import app.database as database
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "progress.db")
    init_db()
    note = database.complete_trade_after_error("match-error", "market unavailable")
    state = get_trade_progress("match-error")
    assert state["match_completed"] == 1
    assert state["completion_status"] == "ERROR_TIMEOUT"
    assert "ERROR" in note
    assert state["entry_taken"] == 0


def test_browser_error_timeout_moves_scheduled_match_to_completed(tmp_path, monkeypatch):
    import app.database as database
    import app.reporting as reporting
    from app.background_service import MatchService

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "progress.db")
    database.init_db()
    database.save_selections([{
        "match_key": "tennis-error-1", "sport": "tennis", "teams": "Player A vs Player B",
        "category": "inplay", "odds": [1.4, 2.8], "status": "LIVE", "url": "", "match_start": ""
    }])
    database.update_match_config("tennis-error-1", 16, 1.13, 1.20, 1.03, 100, "Player A", enabled=True)

    log_path = tmp_path / "browser_tennis-error-1_123.log"
    log_path.write_text("2026-11-25 10:00:00 | BROWSER ERROR for Player A vs Player B: event market unavailable\n", encoding="utf-8")
    service = MatchService()
    service.browser_log_paths["tennis-error-1"] = str(log_path)
    service.error_timeout_seconds = 0
    stopped = []
    reports = []
    monkeypatch.setattr(service, "stop_strategy", lambda key: stopped.append(key) or True)
    monkeypatch.setattr(reporting, "send_event_report", lambda **kwargs: reports.append(kwargs) or True)

    service._check_persistent_browser_errors()

    state = database.get_trade_progress("tennis-error-1")
    assert state["match_completed"] == 1
    assert state["completion_status"] == "ERROR_TIMEOUT"
    assert "ERROR" in state["completion_note"]
    assert stopped == ["tennis-error-1"]
    assert reports and reports[0]["severity"] == "ERROR"
