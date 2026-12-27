# CricTrader Mobile

This folder contains the complete mobile app and its monitoring service. The copied Python monitor engine is under `backend/engine`; the running app does not import or depend on the sibling `CricTrader_Prod` folder.

## Phone order flow

Match discovery and CREX target-over monitoring run in the Flask service (on the laptop for this test, or on an always-on host later). That service does not log in to ProTrader or start its Playwright order runner. When the target-over/monitor condition is ready, the Android app opens ProTrader in its own WebView, logs in with credentials saved in Android SecureStore, checks the live entry odds, submits and confirms the entry, then monitors and submits the exit on the same phone. Confirmed lifecycle updates go back to the monitor API.

## Run and test on Android

1. Keep the laptop Flask monitor and Expo Metro running on the same network. The app's `.env` should point at the laptop LAN address ending in `/api/mobile/v1`.
2. Reload the existing Expo Go session/QR.
3. In Settings, save the ProTrader username and password. They stay on the phone; do not put them in `.env`.
4. Schedule an odds-enabled match and set the target over, entry range, exit trigger, team, and stake. The stake must be at least ₹50.
5. Keep CricTrader open on the phone. When the server trigger arrives, the phone opens the ProTrader match and starts entry/exit automation. It keeps the display awake while a trade is active.

This is a live order executor. If the configured odds conditions match, the app submits orders automatically using the configured stake. Use a match and stake you intend to trade when testing. Keep the phone online and CricTrader in the foreground; Android background execution after leaving the app is not implemented yet, so 24/7 operation is not guaranteed.

## Server deployment

Deploy only this `script_reader_mobile` folder if you want the monitoring API on an always-on server. Build with this folder as the Docker context. Server-side monitor requests do not perform ProTrader login or place orders. ProTrader login and all order actions stay in the phone WebView. The API persists its monitor state in `/data`.

The mobile project no longer imports the sibling `CricTrader_Prod`; `backend/engine` contains its own monitor implementation copy.
