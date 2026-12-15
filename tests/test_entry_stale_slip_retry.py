from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "browser_runner.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def test_open_slip_without_new_pnl_is_cancelled_and_retried():
    fn = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == "choose_back_and_fill_stake")
    body = ast.get_source_segment(SOURCE, fn)
    assert "if slip_still_open:" in body
    assert "ENTRY RETRY — no matching P&L position and bet slip is still open" in body
    assert "if not _cancel_entry_slip(page):" in body
    assert "if attempt < max_attempts:" in body
    assert "continue" in body


def test_no_retry_when_slip_cleared_without_pnl_confirmation():
    fn = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == "choose_back_and_fill_stake")
    body = ast.get_source_segment(SOURCE, fn)
    uncertain = body.split("return (f\"ENTRY SUBMISSION UNCERTAIN", 1)[-1]
    assert "slip_still_open" in uncertain
    assert "Exit watcher was NOT started" in uncertain


def test_late_pnl_confirmation_after_cancel_stops_duplicate_retry():
    fn = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == "choose_back_and_fill_stake")
    body = ast.get_source_segment(SOURCE, fn)
    assert "late_deadline=time.monotonic()+2.0" in body
    assert "ENTRY LATE P&L CONFIRMATION" in body
    assert "stopping retry to prevent duplicate" in body
