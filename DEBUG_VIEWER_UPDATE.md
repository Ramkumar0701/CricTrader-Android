# CricTrader Debug Viewer and Storage Cleanup Update

Changes:
- Debug Viewer displays per-match browser screenshots and browser_debug.log.
- Added per-screenshot delete buttons.
- Added delete-entire-selected-session action with explicit confirmation.
- Added manual cleanup for PNG screenshots older than a user-selected number of days (default 14). This is manual; nothing is automatically deleted.
- Added safe login field verification before submit. Logs only `filled`, `visible`, `enabled`, and actual/expected character lengths. Credential contents are never logged.
- Screenshot masking remains enabled for input, textarea, and contenteditable fields.

Storage note:
- Screenshots are written to the configured data directory under `debug_sessions`.
- Cleanup controls remove screenshot files from that directory. Persistent volume billing, if any, is determined by the Northflank plan/storage configuration.

Validation:
- Python syntax compilation passed for all 32 Python files.
- Existing test suite: 118 passed.
- No live Northflank deployment test was performed.
