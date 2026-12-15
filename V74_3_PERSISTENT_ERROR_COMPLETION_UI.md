# CricTrader V74.3 - Persistent Error Completion and Header UI

## Changes
- Added per-match persistent browser-error tracking in SQLite. The timer starts when the browser log first records a `BROWSER ERROR` for that match and resets only if the error message changes or a new browser run starts.
- If the same browser error remains unresolved for more than 15 minutes, the strategy browser process is stopped, the match is marked `match_completed=1` with `completion_status=ERROR_TIMEOUT`, and the match is removed from Scheduled/Active views and shown in that sport's Completed Trades.
- Completed Trades now includes a Comments column. A matched exit displays `SUCCESS`; a persistent-error closure displays `ERROR` with the diagnostic note. Cricket and Tennis remain isolated by the existing sport-specific selection filter.
- Sends an ERROR email when a match is moved to Completed after the 15-minute timeout, including sport, match, error, duration, and comment.
- Reworked the top header so Cricket/Tennis selectors share the top row with Light/Dark and Logout controls, with a responsive wrap for narrower screens.
- Reduced Scheduled Matches panel height so its lower border is visible sooner.

## Validation
- Python compileall passed.
- Test suite: 116 passed.

## Notes
- The 15-minute timeout is based on the same `BROWSER ERROR` message remaining in that match's browser log. A different browser error restarts the timer.
- No credentials, `.env`, database, or runtime logs are included in this ZIP.
