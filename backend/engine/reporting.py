"""SMTP email notifications for CricTrader trade lifecycle and runtime errors."""
from datetime import datetime
from zoneinfo import ZoneInfo
from email.message import EmailMessage
import smtplib

from .auth import load_config
from .match_names import format_fixture_name


def send_event_report(event, match_name, details=None, severity="INFO"):
    """Send a concise event report using the configured Gmail SMTP account.

    Recipient defaults to CRICTRADER_OTP_EMAIL; CRICTRADER_REPORT_EMAIL can
    override it. This function never logs or includes credentials.
    """
    details = details or {}
    config = load_config()
    sender = (config.get("smtp_email") or "").strip()
    password = (config.get("smtp_app_password") or "").replace(" ", "")
    recipient = (config.get("report_email") or config.get("otp_email") or "").strip()
    if not sender or not password or not recipient:
        raise RuntimeError(
            "Email report is not configured: set CRICTRADER_SMTP_EMAIL, "
            "CRICTRADER_SMTP_APP_PASSWORD and CRICTRADER_REPORT_EMAIL "
            "(or CRICTRADER_OTP_EMAIL)."
        )

    now = datetime.now(ZoneInfo('Asia/Kolkata'))
    readable_match = format_fixture_name(match_name or "Unknown match")
    lines = [
        "CricTrader automated event report",
        "",
        f"Event: {event}",
        f"Severity: {severity}",
        f"Match: {readable_match}",
        f"Date: {now.strftime('%Y-%m-%d')}",
        f"Time: {now.strftime('%I:%M %p').lstrip('0')}",
        "",
        "Details:",
    ]
    if details:
        for key, value in details.items():
            lines.append(f"- {key}: {value}")
    else:
        lines.append("- No additional details were supplied.")

    msg = EmailMessage()
    msg["Subject"] = f"[CricTrader] {severity}: {event} - {readable_match}"
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content("\n".join(lines) + "\n")

    with smtplib.SMTP("smtp.gmail.com", 587, timeout=25) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.ehlo()
        smtp.login(sender, password)
        smtp.send_message(msg)
    return True
