# V74.4 — Trade tables and Streamlit header cleanup

## Changes
- Replaced Active Trades' expanded card presentation with a compact table-style layout: Match Name, Entry, Exit, Comments. Entry team/stake remain as secondary text under Entry; the latest per-match log remains visible in Comments.
- Reworked Completed Trades into Match Name, Entry, Exit, Comments, Delete columns.
- Removed boxed Streamlit success/error alerts from Completed Trades. SUCCESS and error details now render as inline text in Comments.
- Added stable Streamlit header/toolbar selectors to hide the fixed white top band while retaining CricTrader's own sport buttons, theme toggle, and logout controls.
- Kept sport-specific data selection and existing trade lifecycle/database behavior unchanged.

## Verification
- `python -m py_compile streamlit_app.py`
- `python -m pytest -q` — 116 passed.

## Deployment
The Streamlit entry point is the root-level `streamlit_app.py`; there is no `app.py` in this project archive.
