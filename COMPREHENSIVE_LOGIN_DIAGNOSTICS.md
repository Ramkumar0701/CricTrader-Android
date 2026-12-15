# Comprehensive ProTrader Login Diagnostics

This build adds one-session evidence collection for the ProTrader247 login issue. It does not change match selection, CREX/target-over rules, odds strategy, or trade execution rules.

## What is captured

Each browser session is saved under `DATA_DIR/debug_sessions/<timestamp>_<match>/` (on Northflank this is normally `/data/debug_sessions/`).

- `browser_debug.log`: readable timeline, page/console errors, login field presence/visibility/enabled checks, login click attempts, login POST outcomes, and fatal traceback.
- `network_events.jsonl`: chronological request, response, request-finished, and request-failed events for `api.iceexchange.com` / `*.iceexchange.com`. It explicitly captures `OPTIONS` preflight request headers and response CORS headers, plus POST status/failure.
- `environment.json`: browser version, Python/platform, headless setting, viewport, and whether proxy environment variables exist (never their values).
- PNG screenshots before/after login and on failure. Editable fields remain masked.

The existing Streamlit Debug Viewer can show screenshots/logs and download the complete selected session as one ZIP. The JSONL and environment files are included in that ZIP.

## Run one test

1. Deploy this ZIP to the same Northflank service and keep the existing environment variables configured there.
2. Schedule one match or use the existing login-only diagnostic path if that is how the current app starts the browser.
3. Wait for the browser workflow to finish or fail.
4. Open **Debug Viewer** in the app and select the newest session.
5. Download **complete debug session (ZIP)** and share that ZIP for analysis. Do not share `.env`, credentials, cookies, tokens, or full browser profiles.

## How to read the next result

- `OPTIONS` request + `OPTIONS` response status and `access-control-allow-*` headers: preflight was visible and we can inspect exactly what the API gateway returned.
- `OPTIONS` request + `requestfailed`: browser attempted preflight but did not receive a usable response; inspect failure and cloud/network context.
- `POST /api/auth/signin` with HTTP status: API received the login request and returned an HTTP response; status and login modal validation will help distinguish auth rejection from UI handling.
- `POST` request with `requestfailed` and no response: transport/browser/network failure; not enough evidence to call it bad credentials.
- No `OPTIONS` or `POST`: inspect click attempt logs and field checks; the submit handler may not have sent a request.

## Privacy and safety

This diagnostic deliberately does **not** save request/response bodies, cookies, authorization headers, password values, or username values. It records only a safe allowlist of headers needed to diagnose CORS (Origin, Access-Control-Request-Method/Headers, Access-Control-Allow-Origin/Methods/Headers/Credentials, and selected routing metadata). Screenshots mask all input and editable fields. Never add raw secrets to logs or screenshots.

## Important

A browser-side CORS message can be a symptom of a failed OPTIONS response, but the message alone does not prove whether the cause is Northflank egress, a proxy, CDN/WAF, API gateway configuration, or an upstream service. The next session's `network_events.jsonl` is intended to separate these cases. This build collects evidence; it does not bypass CORS or alter the remote API.

## Expanded diagnostics in this revision

In addition to browser lifecycle capture, each new session now includes:

- `connectivity_probe.json`: independent server-side DNS lookup, TCP/TLS handshake, an unauthenticated `OPTIONS /api/auth/signin` preflight probe, and unauthenticated GET probes for the two dashboard endpoints. It records status, timing, and a restricted set of response headers only. It never sends credentials and never sends an authentication POST.
- `storage_diagnostics.json`: confirms the configured data directory exists and is writable, and records available/total disk bytes.
- Expanded `environment.json`: browser runtime user-agent, language, timezone, viewport, `navigator.webdriver`, online state, process timezone, Northflank deployment SHA/branch presence, and environment-variable presence flags. Variable values are never recorded.
- `network_events.jsonl`: failed third-party requests are now included as metadata as well as API request/response events.

The Debug Viewer exposes the connectivity and storage JSON files and includes every file in the selected session in the complete ZIP. This remains evidence collection only: it does not bypass the website's CORS policy, modify remote APIs, or change trade strategy behavior.
