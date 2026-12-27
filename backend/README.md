# Mobile monitoring API

This backend is self-contained in `script_reader_mobile`. Its monitor engine is copied under `engine/`; it does not import `CricTrader_Prod` at runtime.

## Local laptop monitor

From `script_reader_mobile`:

```powershell
python -m pip install -r .\backend\requirements.txt
$env:CRICTRADER_MOBILE_AUTH_DISABLED = "1"
$env:CRICTRADER_DATA_DIR = "$PWD\backend\data"
$env:PORT = "5001"
python .\backend\app.py
```

The adapter forces `CRICTRADER_MOBILE_PHONE_ORDERS_ONLY=1`. It may scrape match feeds and monitor CREX/target-over, but its server-side ProTrader Playwright order runner cannot start. The app saves ProTrader credentials in the phone's Android SecureStore, and its WebView performs ProTrader login and entry/exit actions locally.

## Deploy monitor API

Use `script_reader_mobile` as the Docker build context and its `Dockerfile`. Persist `/data`. The host can run monitoring 24/7; it does not log in to ProTrader or submit orders. The Android phone must still be online and running CricTrader in the foreground to receive triggers and execute orders.

Never put ProTrader credentials in this backend environment or in Expo `EXPO_PUBLIC_*` values.
