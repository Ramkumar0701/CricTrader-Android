"""Local CricTrader email-OTP login and signed session tokens."""
import base64, hashlib, hmac, json, secrets, smtplib, time, os
from email.message import EmailMessage
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parents[1] / "auth_config.json"
OTP_TTL = 300
OTP_RESEND_SECONDS = 60
JWT_TTL = 30 * 60  # sliding session: renewed only on user-triggered Streamlit reruns


def load_config():
    """Load local auth_config.json, with cloud runtime variables as overrides.

    Secrets are never written to disk by this cloud fallback. Existing local
    auth_config.json behavior remains unchanged when no runtime variables exist.
    """
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        config = {}

    env_map = {
        "username": "CRICTRADER_AUTH_USERNAME",
        "otp_email": "CRICTRADER_OTP_EMAIL",
        "report_email": "CRICTRADER_REPORT_EMAIL",
        "smtp_email": "CRICTRADER_SMTP_EMAIL",
        "smtp_app_password": "CRICTRADER_SMTP_APP_PASSWORD",
        "jwt_secret": "CRICTRADER_JWT_SECRET",
    }
    for key, env_name in env_map.items():
        value = os.getenv(env_name)
        if value:
            config[key] = value.strip() if key != "smtp_app_password" else value.replace(" ", "")

    # A plain password is accepted only from the hosting platform's secret
    # store; it is represented in memory and is not persisted to a file.
    cloud_password = os.getenv("CRICTRADER_AUTH_PASSWORD")
    cloud_hash = os.getenv("CRICTRADER_AUTH_PASSWORD_HASH")
    if cloud_hash:
        config["password_hash"] = cloud_hash
    elif cloud_password:
        config["password_hash"] = "env_plain$" + cloud_password
    return config


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000).hex()
    return f"pbkdf2_sha256${salt}${digest}"


def verify_password(password, stored):
    try:
        if stored.startswith("env_plain$"):
            return hmac.compare_digest(password, stored[len("env_plain$"):])
        algorithm, salt, expected = stored.split("$", 2)
        if algorithm != "pbkdf2_sha256": return False
        actual = hash_password(password, salt).split("$", 2)[2]
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def create_token(config, username):
    now = int(time.time())
    header = _b64(json.dumps({"alg":"HS256","typ":"JWT"}, separators=(",", ":")).encode())
    payload = _b64(json.dumps({"sub":username,"iat":now,"exp":now+JWT_TTL}, separators=(",", ":")).encode())
    signing = f"{header}.{payload}"
    signature = _b64(hmac.new(config["jwt_secret"].encode(), signing.encode(), hashlib.sha256).digest())
    return f"{signing}.{signature}"


def verify_token(config, token, username):
    try:
        header, payload, signature = token.split(".")
        signing = f"{header}.{payload}"
        expected = _b64(hmac.new(config["jwt_secret"].encode(), signing.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected): return False
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return data.get("sub") == username and int(data.get("exp", 0)) > int(time.time())
    except Exception:
        return False


def send_otp(config, otp):
    msg = EmailMessage()
    msg["Subject"] = "CricTrader login verification code"
    msg["From"] = config["smtp_email"]
    msg["To"] = config["otp_email"]
    msg.set_content(f"Your CricTrader verification code is {otp}. It expires in 5 minutes. Do not share this code.\n")
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as smtp:
        smtp.ehlo(); smtp.starttls(); smtp.login(config["smtp_email"], config["smtp_app_password"]); smtp.send_message(msg)


def generate_otp():
    return f"{secrets.randbelow(1_000_000):06d}"


def otp_digest(otp, salt):
    return hashlib.sha256((salt + otp).encode()).hexdigest()


def resolve_session_token(session_token, browser_cookie_token, force_login=False):
    """Choose the active token, unless an explicit logout requires login.

    Streamlit reruns immediately after CookieManager.delete(); its browser
    component can briefly report the old cookie during that rerun. The explicit
    force_login flag prevents that stale value from restoring the session.
    """
    if force_login:
        return ""
    return session_token or browser_cookie_token or ""
