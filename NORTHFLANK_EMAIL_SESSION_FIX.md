# Northflank email-report and session-persistence update

## Email reports
Set these Northflank Environment Variables:
- `CRICTRADER_SMTP_EMAIL`
- `CRICTRADER_SMTP_APP_PASSWORD`
- `CRICTRADER_OTP_EMAIL`
- Optional: `CRICTRADER_REPORT_EMAIL` (defaults to `CRICTRADER_OTP_EMAIL`)

Reports are sent for:
- Confirmed BACK/LAY trade exit (`exit_taken`)
- CREX-confirmed match completion (`match_completed`)
- Browser automation exceptions
- Monitoring service exceptions (one email per distinct consecutive error; cleared after recovery)

SMTP send failures are written to the browser/monitoring logs. They do not interrupt monitoring or trade state updates.

## Refresh and inactivity
- A signed token is stored in a browser cookie.
- Browser refresh restores the token instead of showing the login screen.
- The session expires after 30 minutes without a user-triggered app interaction.
- The automatic 2.5-second dashboard refresh does not extend the inactivity timeout.
- Explicit Logout removes the cookie.

## Local test
Install requirements, create `.env` from `.env.example`, configure the SMTP variables,
then run the app. Email sending can be tested using the app's report events; no SMTP
secret is included in this ZIP.
