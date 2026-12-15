from getpass import getpass
from pathlib import Path
import json, secrets
from app.auth import hash_password

path=Path(__file__).resolve().parent / "auth_config.json"
username=input("CricTrader login username (mobile number): ").strip()
password=getpass("Set CricTrader password: ")
confirm=getpass("Confirm password: ")
if not username or not password or password != confirm:
    raise SystemExit("Username/password missing or passwords do not match.")
email=input("OTP recipient Gmail [ramkumarrs07011999@gmail.com]: ").strip() or "ramkumarrs07011999@gmail.com"
smtp_email=input("Gmail SMTP account [same as recipient]: ").strip() or email
app_password=getpass("Gmail App Password (16 characters; spaces allowed): ").replace(" ","")
if len(app_password) != 16:
    raise SystemExit("App Password must be 16 characters. Nothing was saved.")
config={"username":username,"password_hash":hash_password(password),"otp_email":email,
        "smtp_email":smtp_email,"smtp_app_password":app_password,"jwt_secret":secrets.token_hex(32)}
path.write_text(json.dumps(config,indent=2),encoding="utf-8")
print("Auth configuration saved locally. Keep auth_config.json private; it is excluded from ZIP/source control.")
