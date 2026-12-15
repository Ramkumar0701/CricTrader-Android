# Tennis integration notes

## Scope
- Added separate Cricket / Tennis dashboard selector.
- Cricket keeps the existing match scraping, CREX innings detection, target-over gate, scheduling, browser entry/exit workflow, logs, and reports.
- Tennis uses ProTrader247's `#Tennis` navigation item and reads both In-play and Today match lists.
- Tennis schedule form includes player/favourite selection, minimum odds, maximum odds, exit odds, and stake.
- Tennis monitoring is ProTrader-only: no CREX requests and no target-over/innings checks.
- Tennis uses the existing authenticated browser runner for the actual entry and exit checks. The browser runner re-reads the live market before acting.
- Existing database rows migrate with `sport='cricket'`; no saved Cricket schedule is intentionally removed.

## Verification performed
- Python compilation passed for `streamlit_app.py` and all `app/*.py` modules.
- Automated test suite: 111 passed.
- Live ProTrader247 scraping, login, odds behavior, and Northflank deployment cannot be exercised from this build environment. Verify the Tennis navigation selectors and live tennis market in your own ProTrader account before enabling real trading.
