# CricTrader V73 – Display and diagnostics cleanup

Changes in this update:
- Fixture names are normalized for display as `Team A vs Team B`, including scraped
  fixtures that arrive as `V/STeamB` without a space.
- Email reports use real newline characters, a separate `Date: YYYY-MM-DD` line,
  and a readable local `Time: H:MM AM/PM` line without seconds or UTC offset.
- The Errors & Diagnostics tab has an individual clear button for each log and
  a `Clear all logs` action. Clearing logs does not stop active monitoring or trades.
- The in-memory background-service error is reset by Clear all logs.

The existing login, persistent session, SMTP reporting, scraping, monitoring,
and trade execution workflows are otherwise preserved.
