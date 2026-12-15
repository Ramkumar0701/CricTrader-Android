import re
from app import reporting


class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout=0):
        self.host = host
        self.port = port
        self.timeout = timeout

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def ehlo(self):
        return None

    def starttls(self):
        return None

    def login(self, user, password):
        self.user = user
        self.password = password

    def send_message(self, message):
        self.sent.append(message)


def test_event_report_uses_report_email_and_sends(monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setattr(reporting, "load_config", lambda: {
        "smtp_email": "sender@example.com",
        "smtp_app_password": "app-password",
        "otp_email": "otp@example.com",
        "report_email": "reports@example.com",
    })
    monkeypatch.setattr(reporting.smtplib, "SMTP", FakeSMTP)

    assert reporting.send_event_report(
        event="Match completed",
        match_name="Team A vs Team B",
        details={"status": "completed", "over": "20.0"},
    )
    message = FakeSMTP.sent[0]
    assert message["To"] == "reports@example.com"
    assert "Match completed" in message["Subject"]
    body = message.get_content()
    assert "Team A vs Team B" in body
    assert "status: completed" in body
    assert "Match: Team A vs Team B" in body
    assert "\\\\n" not in body
    assert "Date: " in body
    assert re.search(r"(?m)^Time: (?:[1-9]|1[0-2]):[0-5]\d (?:AM|PM)$", body)
    assert not re.search(r"(?m)^Time: .*T.*[+-]\d\d:\d\d$", body)


def test_event_report_falls_back_to_otp_email(monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setattr(reporting, "load_config", lambda: {
        "smtp_email": "sender@example.com",
        "smtp_app_password": "app-password",
        "otp_email": "otp@example.com",
    })
    monkeypatch.setattr(reporting.smtplib, "SMTP", FakeSMTP)
    reporting.send_event_report("Runtime error", "Match", {"error": "test"}, "ERROR")
    assert FakeSMTP.sent[0]["To"] == "otp@example.com"


def test_event_report_fails_clearly_when_smtp_missing(monkeypatch):
    monkeypatch.setattr(reporting, "load_config", lambda: {})
    try:
        reporting.send_event_report("Runtime error", "Match")
    except RuntimeError as exc:
        assert "Email report is not configured" in str(exc)
    else:
        raise AssertionError("Expected missing SMTP configuration to fail")
