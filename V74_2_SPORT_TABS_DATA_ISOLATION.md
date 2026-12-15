# V74.2 — Sport tabs, visibility, and data isolation

## UI
- Replaced the collapsed sport radio control with two always-visible Cricket and Tennis buttons directly below the CricTrader heading.
- The selected sport is visually highlighted; the control remains visible without hover.
- The heading subtitle and icon now reflect only the active sport.
- Home, Active Trades, Completed Trades, Settings, and Errors tab labels include the active sport.

## Sport-specific data
- Home continues to use the active sport's own in-play and upcoming fixtures.
- Active Trades and Completed Trades now iterate only the active sport's scheduled matches.
- Match-wise diagnostics are discovered only for the active sport's match keys.
- Strategy defaults are stored separately for Cricket and Tennis. Existing Cricket defaults remain in the legacy `strategy_defaults` setting, so existing Cricket configuration is preserved. Tennis defaults use `strategy_defaults_tennis`.
- Tennis Settings shows only odds/player/stake defaults; Cricket-only innings and target-over controls are hidden for Tennis.
- Existing saved match strategies and trade history are not migrated, deleted, or rewritten.

## Validation
- `python -m py_compile streamlit_app.py app/*.py` passed.
- `PYTHONPATH=. python -m pytest -q` — 113 passed.

## Deployment
Push the complete project contents to the connected GitHub branch and deploy the resulting latest successful build in Northflank. After deployment, verify Cricket and Tennis separately in Home, Active Trades, Completed Trades, Settings, and Errors.
