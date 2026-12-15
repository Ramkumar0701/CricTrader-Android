# Cloud browser diagnostics

Scheduled match browser runs now create one directory per run under
`CRICTRADER_DATA_DIR/debug_sessions/` (the Docker image defaults this to
`/data/debug_sessions`).

Each session contains:
- `browser_debug.log`: browser console errors/warnings, page errors, failed
  requests, HTTP responses >= 400, and fatal Python traceback.
- `01_site_opened.png`: page immediately after initial navigation.
- `02_before_login.png`: page immediately before submitting login.
- `03_after_login.png`: page after login succeeds.
- `04_match_opened.png`: selected event page.
- `99_error.png`: page state when an exception occurs (if a page exists).

Screenshots mask input, textarea, and contenteditable fields. Network logging
omits query strings, headers, cookies, authorization values, and response bodies.
The diagnostics do not change the trading strategy or submit additional orders.

## Northflank persistence

The Dockerfile sets `CRICTRADER_DATA_DIR=/data`. To retain screenshots and logs
across container replacement/redeployment, attach a Northflank persistent
volume mounted at `/data`. Without a persistent volume, files may be lost when
the container is replaced. Retrieve files from the Shell at:

`/data/debug_sessions/`

Cloud Chromium remains headless because the container has no desktop display.
For live visual inspection, a separate authenticated remote-desktop setup
(noVNC/Xvfb) would be required; this patch captures evidence but does not expose
a public browser screen.
