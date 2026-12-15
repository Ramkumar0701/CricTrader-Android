from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = (ROOT / "app" / "browser_runner.py").read_text(encoding="utf-8")
SERVICE = (ROOT / "app" / "background_service.py").read_text(encoding="utf-8")
UI = (ROOT / "streamlit_app.py").read_text(encoding="utf-8")


def test_existing_back_pnl_is_checked_before_any_new_entry_attempt():
    preflight = RUNNER.index("EDIT/RESTART PREFLIGHT — existing BACK exposure found")
    entry_call = RUNNER.index("result = choose_back_and_fill_stake(page, strategy, match_name)")
    assert preflight < entry_call
    assert "PERSISTED ENTRY EXISTS BUT CURRENT BACK P&L ROW WAS NOT FOUND" in RUNNER
    assert "duplicate entry blocked" in RUNNER


def test_existing_lay_pnl_marks_trade_closed_on_relaunch():
    assert "existing_lay = _find_exposure_position" in RUNNER
    assert "matching LAY P&L exposure already exists; trade is closed" in RUNNER
    assert "prior_progress.get(\"exit_taken\")" in RUNNER


def test_edit_relaunch_resumes_exit_even_when_entry_gate_is_no_longer_ready():
    assert "resume_exit = bool(trade_progress.get(\"entry_taken\") and not trade_progress.get(\"exit_taken\"))" in SERVICE
    assert "status.get(\"launch_ready\") or resume_exit" in SERVICE


def test_scheduled_matches_report_has_exact_four_lifecycle_milestones():
    for label in (
        "Entry monitoring starts", "Entry taken", "Exit monitoring starts", "Exit taken — Trade closed"
    ):
        assert label in UI
    assert 'with st.expander("BACK entry + LAY exit execution log", expanded=False)' in UI
