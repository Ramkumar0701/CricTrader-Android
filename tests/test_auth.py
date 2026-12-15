from app.auth import hash_password, verify_password, create_token, verify_token, otp_digest


def test_password_hashing_and_verification():
    stored = hash_password("CorrectHorseBatteryStaple")
    assert stored.startswith("pbkdf2_sha256$")
    assert verify_password("CorrectHorseBatteryStaple", stored)
    assert not verify_password("wrong", stored)


def test_signed_token_verifies_and_rejects_tampering():
    config = {"jwt_secret": "test-secret"}
    token = create_token(config, "test-user")
    assert verify_token(config, token, "test-user")
    assert not verify_token(config, token + "x", "test-user")
    assert not verify_token(config, token, "other-user")


def test_otp_digest_is_salted():
    assert otp_digest("123456", "salt") == otp_digest("123456", "salt")
    assert otp_digest("123456", "salt") != otp_digest("123456", "other")


def test_signed_token_expiry(monkeypatch):
    import app.auth as auth
    config = {"jwt_secret": "test-secret"}
    monkeypatch.setattr(auth.time, "time", lambda: 1000)
    token = create_token(config, "test-user")
    assert verify_token(config, token, "test-user")
    monkeypatch.setattr(auth.time, "time", lambda: 1000 + auth.JWT_TTL + 1)
    assert not verify_token(config, token, "test-user")



def test_session_token_lifetime_is_thirty_minutes():
    import app.auth as auth
    assert auth.JWT_TTL == 30 * 60


def test_explicit_logout_ignores_stale_browser_cookie():
    from app.auth import resolve_session_token
    stale_cookie = "still-present-until-browser-cookie-delete-finishes"
    assert resolve_session_token("", stale_cookie, force_login=True) == ""
    assert resolve_session_token("", stale_cookie, force_login=False) == stale_cookie


def test_existing_session_token_takes_precedence_over_cookie():
    from app.auth import resolve_session_token
    assert resolve_session_token("session-token", "older-cookie-token") == "session-token"
