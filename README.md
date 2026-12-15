# CricTrader V73

## V73 fix
- Removed the V72 pre-login warm-up launch that started the browser one over before the configured gate.
- Removed the second CREX waiting loop inside the authenticated browser runner. The browser runner now follows the V70 direct entry/exit flow after the monitoring service confirms the configured innings/over gate.
- Entry and exit execution functions were not rewritten.
- Preserved V72 authentication, OTP, UI, and adaptive monitoring changes.

## First run
1. Copy `.env.example` to `.env` and fill in ProTrader247 credentials locally.
2. Run `run.bat`. Configure CricTrader username/password, Gmail recipient/sender and Gmail App Password through the local setup script.
3. Login with username/password; email OTP expires after 5 minutes, resend cooldown 60 seconds, max 5 attempts.
4. A signed JWT session is issued after OTP verification and expires after 12 hours. Logout clears the session.

## Monitoring
The browser launches only after the configured innings/over gate is reached. Adaptive over checks: 60s far away, 15s within one over, 5s within 0.2 over. Adaptive odds checks: 40s far, 20s within 10 ticks, 10s within 5 ticks.

## Secrets
Do not share `.env` or `auth_config.json`. ZIP contains placeholders only. Live email delivery and live ProTrader behavior were not tested in this environment.


## Cloud deployment (Northflank / Docker)

- Use the repository root as the build context and select **Dockerfile** as the build type.
- The Dockerfile installs the Python requirements and Chromium with the matching Playwright OS dependencies.
- The container starts Streamlit on `0.0.0.0:$PORT` (default `8080`) and sets `CRICTRADER_HEADLESS=1` for cloud browser automation. Local runs remain visible by default.
- Configure these as hosting **Runtime Variables** (never commit real values): `PROTRADER_USERNAME`, `PROTRADER_PASSWORD`, `PROTRADER_LOGIN_URL`, `PROTRADER_BASE_URL`, `CRICTRADER_AUTH_USERNAME`, `CRICTRADER_AUTH_PASSWORD`, `CRICTRADER_OTP_EMAIL`, `CRICTRADER_SMTP_EMAIL`, `CRICTRADER_SMTP_APP_PASSWORD`, and `CRICTRADER_JWT_SECRET`. Also set `CRICTRADER_CLOUD_MODE=1`.
- Mount a persistent writable volume at `/data`. The SQLite database and browser/monitor logs use `CRICTRADER_DATA_DIR` (default `/data` in the Docker image). Without a persistent volume, data may be lost on redeploy/restart.
- Port: expose `8080` as public HTTP, unless the platform injects a different `PORT`.
- This application runs a Streamlit UI, a background scraper, and separate Playwright browser processes. The currently selected 512 MB / 0.2 shared vCPU plan is likely too small for Chromium; use a plan with more RAM before expecting reliable live operation. Do not assume the free plan can run the browser workload.

### Cloud auth configuration

The existing local `auth_config.json` remains supported. On cloud, the authentication module can instead read the `CRICTRADER_*` runtime variables listed above. The cloud password is held in memory only; the app does not create or commit `auth_config.json`. Keep all credentials and Gmail App Passwords in the host's secret/runtime-variable manager.

    Security and local setup note:
    - The distributed ZIP intentionally excludes .env, auth_config.json, virtual environments,
      Python bytecode caches, and runtime database/log files.
    - For local development, copy .env.example to .env and enter your own credentials.
    - Keep .env and auth_config.json out of Git. Do not share screenshots with secret values visible.
    - In Northflank, keep the required variables in the service Environment Variables.


## Email reports and persistent login (V73 update)

- Trade exit confirmation, confirmed match completion, browser automation errors,
  and monitoring-service errors send an email through the configured Gmail SMTP account.
- `CRICTRADER_REPORT_EMAIL` is optional. If omitted, reports are sent to
  `CRICTRADER_OTP_EMAIL`.
- Keep `CRICTRADER_SMTP_EMAIL` and `CRICTRADER_SMTP_APP_PASSWORD` configured in
  Northflank Environment Variables. Do not put real secrets in the ZIP or Git.
- The dashboard stores its signed login token in a browser cookie. A page refresh
  restores the session. The inactivity window is 30 minutes: user-triggered
  Streamlit reruns renew the token, while the automatic dashboard refresh does not.
- The cookie integration requires `extra-streamlit-components`, included in
  `requirements.txt`. After deploying, clear the browser's old CricTrader site
  cookies once if an older test cookie causes unexpected behavior.

## Cricket + Tennis support

- The dashboard now has separate Cricket and Tennis sport tabs. Cricket remains on its existing workflow.
- Tennis match discovery reads the ProTrader247 `#Tennis` sport section and scrapes In-play and Today fixtures with player names and odds.
- Tennis schedules retain the same min/max entry odds, favourite/player selection, exit odds, stake, ProTrader login, entry/exit execution, trade tracking, and email reporting flow.
- Tennis intentionally does not call CREX and does not expose or enforce a Target Over / innings gate. Tennis monitoring is based on ProTrader odds only; the browser rechecks the live selected/favourite player quote before entry.
- The database adds a `sport` column through a non-destructive migration. Existing scheduled Cricket rows default to `cricket` and retain their existing match keys/settings.
- Tennis completion fallback uses two consecutive explicit ProTrader unavailable observations; it does not query CREX.


## Optional outbound proxy (Tailscale laptop proxy)

- Set `CRICTRADER_PROXY=http://100.80.216.117:8899` in the Northflank service variables when the Windows laptop's Tailscale-reachable proxy is running.
- This setting is applied to all three Chromium launch paths (the read-only scraper, scheduled browser runner, and login-only diagnostic) and to the Python `requests` direct-login call.
- Leave `CRICTRADER_PROXY` empty to use the cloud container's normal network route.
- Keep the laptop online, Tailscale connected, and the proxy process running. Bind/restrict the proxy to the Tailscale interface; do not expose its port publicly.
- The separate raw DNS/TCP/TLS diagnostic intentionally tests the container's direct network path, so its results do not represent proxied browser/login traffic.
