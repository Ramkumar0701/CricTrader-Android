# V74.1 — Tennis sport-tab navigation fix

## Issue
The scraper and scheduled trade runner use separate Playwright browser sessions. ProTrader opens a new authenticated trade session on its default Cricket view. The Tennis strategy then searched for the saved player fixture while the Cricket list was still displayed.

## Change
- Added `select_protrader_sport()` in `app/browser_runner.py`.
- Scheduled browser now activates the ProTrader `li#Tennis` tab after login and before opening the stored event URL or searching by player names.
- It waits for the Tennis navigation item to report active and records diagnostic messages.
- Cricket strategies retain the existing Cricket path. No CREX, target-over, entry/exit, odds, email, or session logic was changed.

## Validation
- Python compile check passed.
- Automated test suite: 112 passed.
- Live ProTrader Tennis navigation still requires an end-to-end test in the user's account/cloud environment.
