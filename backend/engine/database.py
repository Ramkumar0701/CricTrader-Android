import sqlite3
import json
from pathlib import Path
from .paths import get_data_dir

DB_PATH = get_data_dir() / "crictrader.db"

def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with connect() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS selected_matches (
            match_key TEXT PRIMARY KEY,
            category TEXT NOT NULL DEFAULT 'upcoming',
            sport TEXT NOT NULL DEFAULT 'cricket',
            teams TEXT NOT NULL,
            odds TEXT NOT NULL,
            match_status TEXT DEFAULT '',
            source_url TEXT DEFAULT '',
            match_start TEXT DEFAULT '',
            over_number INTEGER NOT NULL DEFAULT 16,
            entry_min_odds REAL NOT NULL DEFAULT 1.13,
            entry_max_odds REAL NOT NULL DEFAULT 1.20,
            exit_odds REAL NOT NULL DEFAULT 1.03,
            stake REAL NOT NULL DEFAULT 100,
            entry_team TEXT NOT NULL DEFAULT 'Team A',
            daily_loss_limit REAL NOT NULL DEFAULT 100,
            enabled INTEGER NOT NULL DEFAULT 0,
            monitoring_time TEXT NOT NULL DEFAULT '09:00',
            innings TEXT NOT NULL DEFAULT 'Second Innings',
            strategy_saved INTEGER NOT NULL DEFAULT 0,
            selected_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)
        # Upgrade an existing Phase 1 database without deleting saved selections.
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(selected_matches)")}
        additions = {
            "category": "TEXT NOT NULL DEFAULT 'upcoming'",
            "sport": "TEXT NOT NULL DEFAULT 'cricket'",
            "match_start": "TEXT DEFAULT ''",
            "over_number": "INTEGER NOT NULL DEFAULT 16",
            "entry_min_odds": "REAL NOT NULL DEFAULT 1.13",
            "entry_max_odds": "REAL NOT NULL DEFAULT 1.20",
            "exit_odds": "REAL NOT NULL DEFAULT 1.03",
            "stake": "REAL NOT NULL DEFAULT 100",
            "entry_team": "TEXT NOT NULL DEFAULT 'Team A'",
            "daily_loss_limit": "REAL NOT NULL DEFAULT 100",
            "enabled": "INTEGER NOT NULL DEFAULT 0",
            "monitoring_time": "TEXT NOT NULL DEFAULT '09:00'",
            "innings": "TEXT NOT NULL DEFAULT 'Second Innings'",
            "strategy_saved": "INTEGER NOT NULL DEFAULT 0",
            "crex_team1": "TEXT NOT NULL DEFAULT ''",
            "crex_team2": "TEXT NOT NULL DEFAULT ''",
            "prelogin_buffer": "REAL NOT NULL DEFAULT 0.50",
        }
        for name, definition in additions.items():
            if name not in cols:
                conn.execute(f"ALTER TABLE selected_matches ADD COLUMN {name} {definition}")
        conn.execute("""CREATE TABLE IF NOT EXISTS trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT, match_key TEXT NOT NULL,
            teams TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING',
            entry_team TEXT, entry_odds REAL, exit_odds REAL, stake REAL,
            profit_loss REAL DEFAULT 0, external_bet_id TEXT DEFAULT '',
            entry_time TEXT, exit_time TEXT, notes TEXT DEFAULT '',
            UNIQUE(match_key)
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY, value TEXT NOT NULL
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS trade_progress (
            match_key TEXT PRIMARY KEY,
            entry_monitoring_started INTEGER NOT NULL DEFAULT 0,
            entry_taken INTEGER NOT NULL DEFAULT 0,
            entry_team TEXT DEFAULT '', entry_odds REAL, entry_stake REAL,
            exit_monitoring_started INTEGER NOT NULL DEFAULT 0,
            exit_taken INTEGER NOT NULL DEFAULT 0,
            exit_team TEXT DEFAULT '', exit_odds REAL, exit_stake REAL,
            match_completed INTEGER NOT NULL DEFAULT 0,
            completion_status TEXT DEFAULT '', completion_note TEXT DEFAULT '',
            match_format TEXT DEFAULT '', error_started_at TEXT DEFAULT '',
            error_message TEXT DEFAULT '', updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        progress_cols = {r["name"] for r in conn.execute("PRAGMA table_info(trade_progress)")}
        for name, definition in {
            "match_completed": "INTEGER NOT NULL DEFAULT 0",
            "completion_status": "TEXT DEFAULT ''",
            "completion_note": "TEXT DEFAULT ''",
            "match_format": "TEXT DEFAULT ''",
            "error_started_at": "TEXT DEFAULT ''",
            "error_message": "TEXT DEFAULT ''",
        }.items():
            if name not in progress_cols:
                conn.execute(f"ALTER TABLE trade_progress ADD COLUMN {name} {definition}")


DEFAULT_STRATEGY_SETTINGS = {
    "innings": "Second Innings",
    "target_over": 16,
    "entry_team": "Favorites",
    "stake": 100.0,
    "entry_min_odds": 1.13,
    "entry_max_odds": 1.20,
    "exit_odds": 1.03,
    "prelogin_buffer": 0.50,
}

def get_strategy_defaults(sport="cricket"):
    """Load persistent defaults for newly configured matches, per sport."""
    sport_key = "tennis" if str(sport).casefold() == "tennis" else "cricket"
    setting_key = "strategy_defaults_tennis" if sport_key == "tennis" else "strategy_defaults"
    with connect() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key=?", (setting_key,)).fetchone()
    if not row:
        return dict(DEFAULT_STRATEGY_SETTINGS)
    try:
        saved = json.loads(row["value"])
    except (TypeError, ValueError):
        saved = {}
    result = dict(DEFAULT_STRATEGY_SETTINGS)
    if isinstance(saved, dict):
        result.update({k: v for k, v in saved.items() if k in result})
    return result

def save_strategy_defaults(values, sport="cricket"):
    """Persist defaults for one sport without modifying scheduled matches."""
    clean = dict(DEFAULT_STRATEGY_SETTINGS)
    clean.update({k: values[k] for k in clean if k in values})
    if clean["innings"] not in ("First Innings", "Second Innings"):
        raise ValueError("Invalid innings default")
    if not isinstance(clean["target_over"], (int, float)) or not 1 <= int(clean["target_over"]) <= 50:
        raise ValueError("Target over must be between 1 and 50")
    clean["target_over"] = int(clean["target_over"])
    if clean["entry_team"] not in ("Favorites", "Team A", "Team B"):
        raise ValueError("Entry team default must be Favorites, Team A or Team B")
    for key in ("stake", "entry_min_odds", "entry_max_odds", "exit_odds"):
        clean[key] = float(clean[key])
        if clean[key] <= 0:
            raise ValueError(f"{key} must be greater than zero")
    if clean["entry_min_odds"] > clean["entry_max_odds"]:
        raise ValueError("Minimum entry odds cannot exceed maximum entry odds")
    clean["prelogin_buffer"] = float(clean["prelogin_buffer"])
    sport_key = "tennis" if str(sport).casefold() == "tennis" else "cricket"
    setting_key = "strategy_defaults_tennis" if sport_key == "tennis" else "strategy_defaults"
    with connect() as conn:
        conn.execute(
            "INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (setting_key, json.dumps(clean)),
        )
    return clean

def save_selections(matches):
    with connect() as conn:
        for m in matches:
            conn.execute("""
            INSERT INTO selected_matches
            (match_key,category,sport,teams,odds,match_status,source_url,match_start)
            VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(match_key) DO UPDATE SET
              category=excluded.category, sport=excluded.sport, teams=excluded.teams, odds=excluded.odds,
              match_status=excluded.match_status, source_url=excluded.source_url,
              match_start=excluded.match_start, updated_at=CURRENT_TIMESTAMP
            """, (m["match_key"],m.get("category","upcoming"),m.get("sport","cricket"),m["teams"],
                  json.dumps(m.get("odds",[])),m.get("status",""),m.get("url",""),m.get("match_start","")))

def get_selected():
    with connect() as conn:
        rows=[dict(r) for r in conn.execute(
            "SELECT * FROM selected_matches ORDER BY selected_at DESC, teams"
        )]
        for row in rows:
            try: row["odds"]=json.loads(row.get("odds") or "[]")
            except (TypeError,ValueError): row["odds"]=[row.get("odds","")]
        return rows

def update_match_config(match_key, over_number, entry_min_odds, entry_max_odds,
                        exit_odds, stake, entry_team, enabled=True, monitoring_time="09:00", innings="Second Innings", crex_team1="", crex_team2="", prelogin_buffer=0.50):
    with connect() as conn:
        conn.execute("""
        UPDATE selected_matches SET over_number=?,entry_min_odds=?,entry_max_odds=?,
        exit_odds=?,stake=?,entry_team=?,enabled=?,monitoring_time=?,innings=?,crex_team1=?,crex_team2=?,prelogin_buffer=?,strategy_saved=1,
        updated_at=CURRENT_TIMESTAMP WHERE match_key=?
        """, (float(over_number),float(entry_min_odds),float(entry_max_odds),
              float(exit_odds),float(stake),entry_team,int(enabled),
              str(monitoring_time),str(innings),str(crex_team1).strip(),str(crex_team2).strip(),float(prelogin_buffer),match_key))

def get_trades(status=None):
    with connect() as conn:
        if status:
            rows=conn.execute("SELECT * FROM trades WHERE status=? ORDER BY id DESC",(status,))
        else:
            rows=conn.execute("SELECT * FROM trades ORDER BY id DESC")
        return [dict(r) for r in rows]

def stop_all():
    with connect() as conn:
        conn.execute("UPDATE selected_matches SET enabled=0,updated_at=CURRENT_TIMESTAMP")

def remove_selection(match_key):
    """Permanently remove a selected match and all app-owned trade records."""
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM trades WHERE match_key=?", (match_key,))
        conn.execute("DELETE FROM trade_progress WHERE match_key=?", (match_key,))
        conn.execute("DELETE FROM selected_matches WHERE match_key=?", (match_key,))


def get_trade_progress(match_key):
    """Return the four user-facing trade lifecycle milestones for a match."""
    with connect() as conn:
        row = conn.execute("SELECT * FROM trade_progress WHERE match_key=?", (match_key,)).fetchone()
        return dict(row) if row else {}


def update_trade_progress(match_key, event, details=None):
    """Persist a lifecycle milestone from the independent browser process."""
    details = details or {}
    allowed = {
        "entry_monitoring_started": ("entry_monitoring_started",),
        "entry_taken": ("entry_taken", "entry_team", "entry_odds", "entry_stake"),
        "exit_monitoring_started": ("exit_monitoring_started",),
        "exit_taken": ("exit_taken", "exit_team", "exit_odds", "exit_stake"),
        "match_completed": ("match_completed", "completion_status", "completion_note", "match_format"),
    }
    if event not in allowed:
        raise ValueError(f"Unsupported trade progress event: {event}")
    fields = allowed[event]
    values = {field: details[field] for field in fields if field in details}
    values[fields[0]] = 1
    with connect() as conn:
        conn.execute("INSERT OR IGNORE INTO trade_progress(match_key) VALUES(?)", (match_key,))
        assignments = ", ".join(f"{field}=?" for field in values)
        conn.execute(
            f"UPDATE trade_progress SET {assignments}, updated_at=CURRENT_TIMESTAMP WHERE match_key=?",
            (*values.values(), match_key),
        )


def record_trade_error(match_key, error_message):
    """Persist the start of one continuous browser error; reset only if it changes."""
    from datetime import datetime
    message = str(error_message or "Browser automation error").strip()[:1500]
    now = datetime.now().astimezone().isoformat(timespec="microseconds")
    with connect() as conn:
        conn.execute("INSERT OR IGNORE INTO trade_progress(match_key) VALUES(?)", (match_key,))
        row = conn.execute("SELECT error_started_at,error_message FROM trade_progress WHERE match_key=?", (match_key,)).fetchone()
        started = row["error_started_at"] if row else ""
        previous = row["error_message"] if row else ""
        if not started or previous != message:
            started = now
            conn.execute("UPDATE trade_progress SET error_started_at=?,error_message=?,updated_at=CURRENT_TIMESTAMP WHERE match_key=?", (started,message,match_key))
        return started

def clear_trade_error(match_key):
    with connect() as conn:
        conn.execute("UPDATE trade_progress SET error_started_at='',error_message='',updated_at=CURRENT_TIMESTAMP WHERE match_key=?", (match_key,))

def complete_trade_after_error(match_key, error_message):
    """Close a strategy after its same browser error has persisted for the timeout."""
    note = ("ERROR · Browser automation remained unavailable for more than 15 minutes. " + str(error_message or ""))[:1800]
    with connect() as conn:
        conn.execute("INSERT OR IGNORE INTO trade_progress(match_key) VALUES(?)", (match_key,))
        conn.execute("UPDATE trade_progress SET match_completed=1,completion_status='ERROR_TIMEOUT',completion_note=?,error_message=?,updated_at=CURRENT_TIMESTAMP WHERE match_key=?", (note,str(error_message or "")[:1500],match_key))
    return note
