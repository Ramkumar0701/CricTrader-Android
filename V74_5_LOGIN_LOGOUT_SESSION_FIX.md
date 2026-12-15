# V74.5 — Login, logout, and inactivity session fix

## Changes
- Added an explicit `ct_force_login` state that takes precedence over browser-cookie restoration after Logout.
- Logout now locks the current Streamlit session to the login screen before attempting asynchronous cookie deletion, preventing the stale cookie returned during the immediate rerun from restoring the dashboard.
- Successful email OTP verification clears the forced-login state and creates the normal signed 30-minute session cookie.
- Existing cookie-based persistence across page refreshes remains enabled.
- Existing 30-minute JWT expiry and refresh behavior remains unchanged: background 2.5-second dashboard refreshes do not renew the session; user-triggered reruns do.
- No trade execution, odds monitoring, cricket/tennis separation, table UI, or dashboard styling code was intentionally changed for this patch.

## Verification
- `python -m compileall -q streamlit_app.py app tests` — passed.
- `python -m pytest -q` — 118 passed.
- Added tests proving an explicit logout ignores a stale browser cookie and that a current session token takes precedence over an older cookie.

## Manual acceptance test
1. Open the app in a fresh/private browser window: the login page should appear.
2. Complete username/password and email OTP: the dashboard should appear.
3. Refresh the page: the dashboard should remain signed in.
4. Click Logout: the login page should appear immediately.
5. Refresh after logout: the login page should still appear; it must not restore the previous dashboard session.
6. Sign in again, leave the app idle for 30 minutes, and wait for the dashboard refresh: the login page should appear after the signed token expires.
7. Interact with the dashboard before 30 minutes: the session should remain active for a fresh 30-minute inactivity window.
