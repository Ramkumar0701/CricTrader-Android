import re
import os
from html import escape
import sys
import subprocess
from pathlib import Path
from datetime import datetime, timedelta
import streamlit as st
import extra_streamlit_components as stx
from app.database import (
    init_db, save_selections, get_selected, remove_selection,
    update_match_config, get_trades, stop_all, get_trade_progress, update_trade_progress,
    get_strategy_defaults, save_strategy_defaults
)
from app.background_service import get_service
from app.paths import get_data_dir
from app.match_names import format_fixture_name
from app.auth import (load_config, verify_password, send_otp, generate_otp, otp_digest,
                      create_token, verify_token, resolve_session_token, OTP_TTL, OTP_RESEND_SECONDS)
import hashlib, hmac, secrets, time

st.set_page_config(page_title="CricTrader V73", page_icon="🏏", layout="wide")
if "ct_theme" not in st.session_state:
    st.session_state["ct_theme"] = "dark"
st.markdown("""
<style>
:root{--navy:#000000;--panel:#121212;--line:#303030;--blue:#147fe5;--cyan:#08a9d8}
.stApp{background:#000000;color:#f4f7fb}
 .block-container{padding-top:1rem;padding-bottom:1rem;max-width:1600px;min-height:calc(100vh - 2rem)}
[data-testid="stAppViewContainer"] .main{overflow-y:auto}
/* Hide Streamlit's fixed white app header/toolbar; keep CricTrader's own header. */
header[data-testid="stHeader"], header.stAppHeader,
[data-testid="stToolbar"]{display:none !important;height:0 !important;min-height:0 !important;
  padding:0 !important;margin:0 !important;border:0 !important;background:transparent !important;}
[data-testid="stAppViewContainer"] > .main{padding-top:0 !important;}
[data-testid="stMainBlockContainer"], .block-container{padding-top:.8rem !important;}
[data-testid="stVerticalBlock"]{gap:.55rem}
.stCaption, [data-testid="stCaptionContainer"]{margin-bottom:.55rem !important;line-height:1.35 !important}


h1,h2,h3{color:#f7f9fc}
label, [data-testid="stWidgetLabel"], [data-testid="stWidgetLabel"] p,
[data-testid="stMarkdownContainer"] p, [data-testid="stCaptionContainer"]{
  color:#eef4ff !important; font-weight:650 !important;
}
input, textarea, [data-baseweb="select"] > div{
  color:#f7fbff !important; background:#121212 !important;
}
div[data-testid="stVerticalBlockBorderWrapper"]{background:#121212;border:1px solid var(--line);border-radius:14px}
.match-panel{background:#121212;border:1px solid #303030;border-radius:15px;padding:14px 16px;margin:6px 0}
.match-title{font-weight:750;font-size:1rem;color:#f7faff}
.match-sub{font-size:.82rem;color:#a9bad1;margin-top:5px}
.odds-label{font-size:.7rem;letter-spacing:.08em;color:#c3d2e6;font-weight:800;text-align:center}
.odd-chip{display:inline-block;background:linear-gradient(135deg,#147fe5,#08a9d8);color:#fff;border-radius:8px;padding:9px 12px;margin:3px;font-weight:800;min-width:74px;text-align:center}
.odd-missing{color:#ffcc75;font-size:.78rem}
.saved-summary{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px 14px;
background:#121212;border:1px solid #303030;border-radius:10px;padding:14px;margin:10px 0 4px}
.saved-summary div{display:flex;flex-direction:column;gap:4px;min-width:0}
.saved-summary span{font-size:.72rem;color:#9fb3ce;font-weight:650}
.saved-summary b{font-size:.92rem;color:#f4f8ff;overflow-wrap:anywhere}
@media(max-width:900px){.saved-summary{grid-template-columns:repeat(2,minmax(0,1fr))}}
.scheduled-match-gap{height:14px;border-top:1px solid rgba(120,150,190,.24);margin:4px 0 12px 0}


.section-note{color:#aebed3;font-size:.85rem}
.ct-trade-comment{font-size:.9rem;font-weight:600;line-height:1.4;overflow-wrap:anywhere;color:inherit;}
.ct-trade-success{color:#35d07f !important;font-weight:800;}
.ct-trade-error{color:#ff7373 !important;font-weight:750;}
div.stButton>button[kind="primary"],div.stFormSubmitButton>button{border-radius:10px;font-weight:750;min-height:42px}
[data-testid="stTabs"] button{font-weight:700}
[data-testid="stButton"] button{min-height:46px;font-weight:900;border-radius:10px;letter-spacing:.025em}
div[data-testid="stVerticalBlockBorderWrapper"] > div{scrollbar-width:thin;scrollbar-color:#278bd8 #121212}
button:disabled{opacity:.72 !important}
button[kind="secondary"]{color:#f7fbff !important;background:#243650 !important;border:1px solid #59708f !important;}
/* Responsive layout shared by every page */
html, body, [data-testid="stAppViewContainer"], .stApp {max-width:100%; overflow-x:hidden !important;}
.block-container{width:100% !important;max-width:1600px !important;padding-left:clamp(12px,2.2vw,34px) !important;padding-right:clamp(12px,2.2vw,34px) !important;}
[data-testid="stHorizontalBlock"]{flex-wrap:wrap;gap:clamp(8px,1.2vw,18px) !important;}
[data-testid="stHorizontalBlock"] > [data-testid="column"]{min-width:min(100%,260px);}
[data-testid="stDataFrame"], [data-testid="stTable"]{max-width:100%;overflow-x:auto;}
[data-testid="stTabs"] [role="tablist"]{gap:clamp(3px,1vw,12px);flex-wrap:wrap;}
[data-testid="stTabs"] button{white-space:normal;min-height:42px;}
@media(max-width:760px){
 .block-container{padding: .65rem .65rem 1.5rem !important;}
 [data-testid="stHorizontalBlock"]{flex-direction:column !important;align-items:stretch !important;}
 [data-testid="stHorizontalBlock"] > [data-testid="column"]{width:100% !important;flex:1 1 100% !important;min-width:0 !important;}
 [data-testid="stTabs"] [role="tablist"]{overflow-x:auto;flex-wrap:nowrap;}
 [data-testid="stTabs"] button{font-size:.82rem;padding:.45rem .55rem;flex:0 0 auto;}
 .saved-summary{grid-template-columns:repeat(2,minmax(0,1fr)) !important;padding:10px !important;}
 .match-panel{padding:10px !important;}
 .odd-chip{min-width:58px;padding:7px 8px;}
 h1{font-size:1.55rem !important;} h2{font-size:1.3rem !important;} h3{font-size:1.1rem !important;}
}
@media(max-width:420px){.saved-summary{grid-template-columns:1fr !important;}.odd-chip{min-width:0;}}
/* High-contrast status/debug text: readable without selecting/highlighting. */
[data-testid="stAlert"]{background:#121212 !important;border:1px solid #ffffff !important;color:#ffffff !important;opacity:1 !important}
[data-testid="stAlert"] p,[data-testid="stAlert"] div,[data-testid="stAlert"] span{color:#ffffff !important;font-weight:800 !important;text-shadow:none !important}
[data-testid="stCode"]{background:#121212 !important;border:1px solid #55749d !important;border-radius:9px !important}
[data-testid="stCode"] pre,[data-testid="stCode"] code{color:#ffffff !important;background:#000000 !important;font-size:.9rem !important;line-height:1.6 !important}
[data-testid="stCaptionContainer"] p{color:#d8e5f5 !important;font-weight:650 !important}
.browser-status{background:#05080d;border:1px solid #ffffff;border-radius:9px;padding:12px;color:#ffffff;font-weight:800}

/* V72 responsive login design */
.ct-login-brand{display:flex;align-items:center;gap:14px;margin:1rem 0 1.3rem;}
.ct-logo-mark{font-size:2.3rem;font-weight:900;color:#ef3340;line-height:1;border:2px solid #ef3340;border-radius:12px;padding:5px 12px;box-shadow:0 0 22px #ef334044;}
.ct-brand{font-size:clamp(1.5rem,2.6vw,2.4rem);font-weight:900;letter-spacing:-.04em;color:#f6f8fc;}
.ct-brand span,.ct-card-brand span{color:#ef3340;font-style:italic;}
.ct-brand-sub{font-size:.9rem;color:#a9b5c7;}
.ct-hero{padding:clamp(12px,2.4vw,34px) clamp(4px,1.8vw,26px);min-height:480px;display:flex;flex-direction:column;justify-content:center;}
.ct-kicker{color:#ef3340;font-size:.76rem;letter-spacing:.16em;font-weight:850;margin-bottom:18px;}
.ct-hero h1{font-size:clamp(2rem,4.2vw,4rem);line-height:1.08;font-weight:900;letter-spacing:-.045em;margin:0 0 22px;color:#f7f9fc;}
.ct-hero h1 span{color:#ef3340;}
.ct-flow{display:flex;gap:clamp(8px,1.5vw,24px);flex-wrap:wrap;color:#c4cedb;font-weight:700;margin-bottom:26px;}
.ct-flow b{color:#ef3340;}
.ct-feature-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;}
.ct-feature{border:1px solid #394456;background:linear-gradient(145deg,#111a27,#10151e);border-radius:15px;padding:16px;min-width:0;}
.ct-feature strong{display:block;color:#f7f9fc;font-size:1rem;}
.ct-feature small{display:block;color:#a8b5c7;margin-top:6px;line-height:1.4;}
.ct-login-card-marker{height:0}.ct-login-card-marker{display:none}div[data-testid="stVerticalBlockBorderWrapper"]:has(.ct-login-card-marker){border:1px solid #445063!important;border-radius:24px!important;padding:clamp(18px,3vw,40px)!important;background:linear-gradient(145deg,rgba(15,24,36,.98),rgba(8,12,19,.98))!important;box-shadow:0 18px 55px #0007,0 0 24px #ef334022!important;max-width:680px;margin:0 auto;}
.ct-card-brand{text-align:center;font-size:2.1rem;font-weight:900;margin:0 0 4px;color:#f7f9fc;}
.ct-card-sub{text-align:center;color:#b8c3d2;font-size:1rem;margin-bottom:24px;}
.ct-login-card-marker~[data-testid="stForm"]{border:0;background:transparent;padding:0;}
.ct-login-card-marker~[data-testid="stForm"] input{border:1px solid #475366!important;border-radius:12px!important;background:#1c2634!important;min-height:48px;}
.ct-login-card-marker~[data-testid="stForm"] button[kind="primary"]{background:linear-gradient(90deg,#ef3340,#ff4b4b)!important;border:0!important;border-radius:12px!important;min-height:50px;font-weight:850;}
.ct-login-card-marker~button{border-radius:12px!important;}
.ct-login-footer{text-align:center;color:#8998ac;font-size:.72rem;letter-spacing:.1em;margin-top:20px;}
.ct-page-footer{text-align:center;color:#8998ac;font-size:.78rem;margin:1.4rem 0 0;}
@media(max-width:900px){.ct-hero{min-height:unset;padding:8px 4px 16px}.ct-hero h1{font-size:clamp(1.8rem,6vw,3rem)}.ct-login-card{max-width:100%;}}
@media(max-width:600px){.ct-login-brand{margin:.4rem 0 1rem}.ct-logo-mark{font-size:1.7rem;padding:4px 9px}.ct-brand{font-size:1.65rem}.ct-brand-sub{font-size:.78rem}.ct-feature-grid{gap:8px}.ct-feature{padding:12px}.ct-feature strong{font-size:.88rem}.ct-feature small{font-size:.75rem}div[data-testid="stVerticalBlockBorderWrapper"]:has(.ct-login-card-marker){padding:18px!important;border-radius:18px!important}.ct-card-brand{font-size:1.8rem}.ct-flow{margin-bottom:16px}.ct-page-footer{margin-top:1rem}}


/* Prevent section captions and card headings from colliding with Streamlit borders/dividers. */
[data-testid="stSubheader"]{margin-top:1.15rem !important;margin-bottom:.35rem !important;padding-bottom:.15rem !important;line-height:1.35 !important}
.section-note{display:block;position:relative;z-index:2;margin:0 0 .7rem 0;padding:2px 0 5px 0;
  line-height:1.45 !important;border:0 !important;text-decoration:none !important}
[data-testid="stCaptionContainer"]{position:relative;z-index:2;margin-top:3px !important;margin-bottom:9px !important;
  padding:2px 0 4px 0;line-height:1.45 !important;border:0 !important}
hr{margin:1.1rem 0 !important;opacity:.55}
.match-panel{margin:9px 0 13px 0 !important}
.saved-summary{margin-top:12px !important;margin-bottom:12px !important}


/* High-contrast status and diagnostics: dark surfaces with readable white text */
[data-testid="stAlert"], [data-testid="stAlert"] > div,
div[data-testid="stNotification"], div[data-testid="stNotification"] > div {
    background: #121212 !important;
    color: #ffffff !important;
    border: 1px solid #ffffff !important;
    opacity: 1 !important;
}
[data-testid="stAlert"] *, [data-testid="stNotification"] * {
    color: #ffffff !important;
    opacity: 1 !important;
    font-weight: 800 !important;
    text-shadow: none !important;
}
[data-testid="stCode"], [data-testid="stCode"] pre,
[data-testid="stCode"] code, pre, code {
    background: #121212 !important;
    color: #ffffff !important;
    opacity: 1 !important;
}
div[data-testid="stMarkdownContainer"] p,
div[data-testid="stCaptionContainer"] p,
div[data-testid="stMetricValue"] {
    color: #ffffff !important;
    opacity: 1 !important;
}

/* Theme toggle: stable contrast in normal, hover, focus and active states. */
.stApp button[kind="secondary"], .stApp button[kind="secondary"] * {color:#f7fbff !important;background:#243650 !important;}
.stApp button[kind="secondary"]:hover, .stApp button[kind="secondary"]:focus, .stApp button[kind="secondary"]:active,
.stApp button[kind="secondary"]:hover * {color:#ffffff !important;background:#14243b !important;}
/* Active trade expander/header uses an explicit dark surface and readable text. */
[data-testid="stExpander"] summary, [data-testid="stExpander"] summary *,
[data-testid="stExpander"] [data-testid="stMarkdownContainer"] * {color:#f7fbff !important;}
[data-testid="stExpander"] summary {background:#14243b !important;border:1px solid #526987 !important;border-radius:8px !important;}

/* V74.3 aligned top header: sport switch shares the actions row */
.st-key-ct_top_header [data-testid="column"]{min-width:0!important;}
.st-key-ct_top_header > [data-testid="stVerticalBlock"] > [data-testid="stHorizontalBlock"]{flex-wrap:nowrap!important;align-items:center!important;gap:10px!important;}
.st-key-ct_top_header [data-testid="stButton"] button{font-size:clamp(.66rem,.85vw,.86rem)!important;white-space:nowrap!important;padding-left:7px!important;padding-right:7px!important;}
@media(max-width:900px){
 .st-key-ct_top_header > [data-testid="stVerticalBlock"] > [data-testid="stHorizontalBlock"]{flex-wrap:wrap!important;}
 .st-key-ct_top_header > [data-testid="stVerticalBlock"] > [data-testid="stHorizontalBlock"] > [data-testid="column"]:first-child{flex:1 1 100%!important;width:100%!important;}
 .st-key-ct_top_header > [data-testid="stVerticalBlock"] > [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(2),
 .st-key-ct_top_header > [data-testid="stVerticalBlock"] > [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(3){flex:1 1 calc(50% - 8px)!important;width:calc(50% - 8px)!important;}
}
@media(max-width:480px){.st-key-ct_top_header [data-testid="stButton"] button{font-size:.68rem!important;min-height:42px!important;}}
</style>
""", unsafe_allow_html=True)

# Authentication gate: password -> email OTP -> signed JWT session.
auth_cfg = load_config()
if not auth_cfg.get("username") or not auth_cfg.get("password_hash") or not auth_cfg.get("smtp_app_password"):
    st.title("🔐 CricTrader Login Setup")
    st.warning("Authentication is not configured yet. For local use, run configure_auth.bat. For cloud hosting, add the CRICTRADER_AUTH_USERNAME, CRICTRADER_AUTH_PASSWORD, CRICTRADER_OTP_EMAIL, CRICTRADER_SMTP_EMAIL, CRICTRADER_SMTP_APP_PASSWORD and CRICTRADER_JWT_SECRET runtime variables.")
    if not os.getenv("CRICTRADER_CLOUD_MODE"):
        st.code("configure_auth.bat", language="bat")
    st.stop()

# Persist the signed authentication token in a browser cookie so a page refresh
# does not destroy the login. The JWT and cookie both expire after 30 minutes.
# The token is renewed on user-triggered reruns, but NOT on the 2.5s dashboard
# auto-refresh reruns; therefore background polling cannot keep an idle session alive.
cookie_manager = stx.CookieManager(key="ct_auth_cookie_manager")
try:
    browser_auth_token = cookie_manager.get("ct_auth_token")
except Exception:
    browser_auth_token = None

# An explicit logout takes precedence over a cookie value. CookieManager updates
# browser cookies asynchronously, so the old value can be visible for the rerun
# immediately following delete(). Never let that stale token reopen the dashboard.
auth_token = resolve_session_token(
    st.session_state.get("ct_auth_token", ""),
    browser_auth_token,
    force_login=bool(st.session_state.get("ct_force_login", False)),
)
if auth_token:
    st.session_state["ct_auth_token"] = auth_token
else:
    st.session_state.pop("ct_auth_token", None)
auth_valid = bool(auth_token and verify_token(auth_cfg, auth_token, auth_cfg["username"]))

if auth_valid:
    try:
        from streamlit_autorefresh import st_autorefresh
        refresh_counter = st_autorefresh(interval=2500, key="ct_ui_refresh")
    except Exception:
        refresh_counter = None

    previous_refresh_counter = st.session_state.get("ct_last_refresh_counter")
    is_background_refresh = (
        refresh_counter is not None
        and previous_refresh_counter is not None
        and refresh_counter != previous_refresh_counter
    )
    if refresh_counter is not None:
        st.session_state["ct_last_refresh_counter"] = refresh_counter

    if not is_background_refresh:
        # A user action or a full browser reload is activity. Extend the
        # sliding 30-minute inactivity window and persist the refreshed token.
        renewed_token = create_token(auth_cfg, auth_cfg["username"])
        st.session_state["ct_auth_token"] = renewed_token
        try:
            cookie_manager.set(
                "ct_auth_token",
                renewed_token,
                expires_at=datetime.now() + timedelta(minutes=30),
                key="ct_auth_cookie_refresh",
            )
        except Exception as cookie_exc:
            st.warning(f"Could not refresh persistent login cookie: {type(cookie_exc).__name__}")

else:
    st.session_state.pop("ct_auth_token", None)
    theme_col_a, theme_col_b = st.columns([10, 1])
    with theme_col_b:
        login_theme_label = "☀️" if st.session_state["ct_theme"] == "dark" else "🌙"
        if st.button(login_theme_label, key="ct_login_theme_toggle", help="Toggle light/dark theme"):
            st.session_state["ct_theme"] = "light" if st.session_state["ct_theme"] == "dark" else "dark"
            st.rerun()
    if st.session_state["ct_theme"] == "light":
        st.markdown("""<style>
        .stApp{background:linear-gradient(135deg,#edf2f7,#e4ebf3)!important;color:#172235!important}
        .ct-brand,.ct-hero h1,.ct-card-brand,.ct-feature strong{color:#172235!important}
        .ct-brand-sub,.ct-flow,.ct-feature small,.ct-card-sub{color:#53647a!important}
        .ct-feature{background:linear-gradient(145deg,#fff,#f4f7fb)!important;border-color:#d2dce8!important}
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.ct-login-card-marker){background:linear-gradient(145deg,#fff,#f4f7fb)!important;border-color:#cbd6e3!important;box-shadow:0 18px 50px #32445a22!important}
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.ct-login-card-marker) input{background:#fff!important;color:#172235!important;border-color:#c5d0de!important}
        .ct-login-footer,.ct-page-footer{color:#66778c!important}
        </style>""", unsafe_allow_html=True)
    st.markdown("""<div class='ct-login-brand'><div class='ct-logo-mark'>↗</div><div><div class='ct-brand'>Cric<span>Trader</span></div><div class='ct-brand-sub'>Cricket &amp; Tennis Trading Assistant</div></div></div>""", unsafe_allow_html=True)
    left, right = st.columns([1.05, 1.0], gap="large")
    with left:
        st.markdown("""<div class='ct-hero'><div class='ct-kicker'>SMART · AUTOMATED · CONTROLLED</div><h1>Automated Trading<br>for <span>Cricket &amp; Tennis</span></h1><div class='ct-flow'>Monitor <b>•</b> Analyze <b>•</b> Trade <b>•</b> Report</div><div class='ct-feature-grid'><div class='ct-feature'><strong>▦ &nbsp;Schedule Matches</strong><small>Plan trades in advance</small></div><div class='ct-feature'><strong>↗ &nbsp;Auto Monitoring</strong><small>Smart odds &amp; over tracking</small></div><div class='ct-feature'><strong>ϟ &nbsp;Strategy Trading</strong><small>BACK / LAY with rules</small></div><div class='ct-feature'><strong>▥ &nbsp;Trade Reports</strong><small>Email &amp; performance summary</small></div></div></div>""", unsafe_allow_html=True)
    with right:
        with st.container(border=True):
            st.markdown("<div class='ct-login-card-marker'></div><div class='ct-card-brand'>↗ <span>CricTrader</span></div><div class='ct-card-sub'>Login to your account</div>", unsafe_allow_html=True)
            if not st.session_state.get("ct_otp_pending"):
                with st.form("ct_login_form"):
                    username = st.text_input("Username / Mobile number", placeholder="Enter username or mobile number")
                    password = st.text_input("Password", type="password", placeholder="Enter password")
                    submitted = st.form_submit_button("➤  Login and Send OTP", type="primary", use_container_width=True)
                if submitted:
                    if username.strip() != auth_cfg["username"] or not verify_password(password, auth_cfg["password_hash"]):
                        st.error("Invalid username or password.")
                    else:
                        code = generate_otp(); salt = secrets.token_hex(16)
                        try:
                            send_otp(auth_cfg, code)
                            st.session_state["ct_otp_pending"] = {"digest":otp_digest(code,salt),"salt":salt,"created":time.time(),"last_sent":time.time(),"attempts":0}
                            st.success("OTP sent to your configured email address.")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"OTP email failed: {type(exc).__name__}. Check Gmail SMTP configuration.")
            else:
                pending=st.session_state["ct_otp_pending"]
                if time.time()-pending["created"] > OTP_TTL:
                    st.session_state.pop("ct_otp_pending",None); st.warning("OTP expired. Login again to request a new code.")
                    st.rerun()
                with st.form("ct_otp_form"):
                    otp=st.text_input("6-digit email OTP", max_chars=6, placeholder="Enter OTP sent to email")
                    verify=st.form_submit_button("Verify OTP", type="primary", use_container_width=True)
                if verify:
                    pending["attempts"] += 1
                    if pending["attempts"] > 5:
                        st.session_state.pop("ct_otp_pending",None); st.error("Too many attempts. Login again."); st.rerun()
                    elif hmac.compare_digest(otp_digest(otp,pending["salt"]), pending["digest"]):
                        token = create_token(auth_cfg, auth_cfg["username"])
                        st.session_state["ct_force_login"] = False
                        st.session_state["ct_auth_token"] = token
                        cookie_manager.set(
                            "ct_auth_token",
                            token,
                            expires_at=datetime.now() + timedelta(minutes=30),
                            key="ct_auth_cookie_login",
                        )
                        st.session_state.pop("ct_otp_pending",None); st.rerun()
                    else:
                        st.error("Incorrect OTP.")
                if time.time()-pending["last_sent"] >= OTP_RESEND_SECONDS:
                    if st.button("Resend OTP", use_container_width=True):
                        code=generate_otp(); salt=secrets.token_hex(16)
                        try:
                            send_otp(auth_cfg,code)
                            st.session_state["ct_otp_pending"]={"digest":otp_digest(code,salt),"salt":salt,"created":time.time(),"last_sent":time.time(),"attempts":0}
                            st.success("New OTP sent."); st.rerun()
                        except Exception as exc: st.error(f"OTP resend failed: {type(exc).__name__}")
                else:
                    st.caption(f"Resend available in {int(OTP_RESEND_SECONDS-(time.time()-pending['last_sent']))} seconds.")
                if st.button("Back to login", use_container_width=True):
                    st.session_state.pop("ct_otp_pending",None); st.rerun()
            st.markdown("<div class='ct-login-footer'>SECURE EMAIL VERIFICATION · JWT SESSION</div>", unsafe_allow_html=True)
    st.markdown("<div class='ct-page-footer'>CricTrader V73 &nbsp; | &nbsp; Automated Cricket &amp; Tennis Trading</div>", unsafe_allow_html=True)
    st.stop()

init_db()
service = get_service()
snap = service.snapshot()
# Keep the sport selector as two explicit, always-visible buttons.  The old
# collapsed horizontal radio could disappear against the app theme on some
# Streamlit/browser combinations, making the sport switch hard to discover.
if st.session_state.get("ct_sport_tab") not in ("cricket", "tennis"):
    previous = str(st.session_state.get("ct_sport_tab", ""))
    st.session_state["ct_sport_tab"] = "tennis" if previous.casefold().endswith("tennis") else "cricket"
active_sport = st.session_state.get("ct_sport_tab", "cricket")
live = snap["tennis_inplay"] if active_sport == "tennis" else snap["inplay"]
upcoming = snap["tennis_upcoming"] if active_sport == "tennis" else snap["upcoming"]
selected = [m for m in get_selected() if str(m.get("sport") or "cricket").casefold() == active_sport]
strategy_defaults = get_strategy_defaults(active_sport)

sport_label = "TENNIS" if active_sport == "tennis" else "CRICKET"
sport_icon = "🎾" if active_sport == "tennis" else "🏏"

with st.container(key="ct_top_header"):
    # Single balanced header row: brand on the left, sport switch and actions alongside it.
    brand_col, sport_col, action_col = st.columns([3.2, 2.3, 2.5], gap="small", vertical_alignment="center")
    with brand_col:
        st.markdown(f"""
        <div style="min-width:0;padding:5px 0 8px">
          <div style="font-size:clamp(1.45rem,2.4vw,2rem);font-weight:950;line-height:1.2;color:#fff">🏏 CricTrader</div>
          <div style="font-size:clamp(.68rem,1vw,.84rem);font-weight:850;letter-spacing:.045em;line-height:1.4;color:#b9cce5;margin-top:5px">{sport_icon} {sport_label} · PROTRADER LIVE ODDS DASHBOARD</div>
        </div>
        """, unsafe_allow_html=True)
    with sport_col:
        sport_a, sport_b = st.columns(2, gap="small")
        with sport_a:
            if st.button("🏏 CRICKET", key="select_cricket_sport", type="primary" if active_sport == "cricket" else "secondary", use_container_width=True):
                st.session_state["ct_sport_tab"] = "cricket"
                st.rerun()
        with sport_b:
            if st.button("🎾 TENNIS", key="select_tennis_sport", type="primary" if active_sport == "tennis" else "secondary", use_container_width=True):
                st.session_state["ct_sport_tab"] = "tennis"
                st.rerun()
    with action_col:
        theme_col, logout_col = st.columns([1.2, .8], gap="small")
        with theme_col:
            next_theme = "light" if st.session_state["ct_theme"] == "dark" else "dark"
            toggle_label = "☀️ Light mode" if next_theme == "light" else "🌙 Dark mode"
            if st.button(toggle_label, key="ct_theme_toggle", use_container_width=True):
                st.session_state["ct_theme"] = next_theme
                st.rerun()
        with logout_col:
            if st.button("Logout", key="ct_logout", use_container_width=True):
                # Lock the app to the login screen before attempting the async
                # browser-cookie deletion, preventing stale-cookie restoration.
                st.session_state["ct_force_login"] = True
                st.session_state.pop("ct_auth_token", None)
                st.session_state.pop("ct_last_refresh_counter", None)
                st.session_state.pop("ct_otp_pending", None)
                try:
                    cookie_manager.delete("ct_auth_token")
                except Exception:
                    pass
                st.rerun()
if st.session_state["ct_theme"] == "light":
    st.markdown("""
    <style>
    :root{--navy:#f4f7fb;--panel:#ffffff;--line:#d5deea;--blue:#1769aa;--cyan:#087e9e}
    .stApp{background:linear-gradient(135deg,#f7f9fc 0%,#edf2f8 60%,#e8eef6 100%);color:#172235}
    h1,h2,h3,[data-testid="stMarkdownContainer"] p,[data-testid="stWidgetLabel"],label{color:#172235 !important}
    [data-testid="stCaptionContainer"],.section-note,.match-sub{color:#52647b !important}
    input,textarea,[data-baseweb="select"]>div{color:#172235 !important;background:#fff !important}
    div[data-testid="stVerticalBlockBorderWrapper"]{background:#fff !important;border-color:#d5deea !important}
    .match-panel{background:#fff !important;border-color:#d5deea !important}
    .match-title{color:#172235 !important}.odds-label{color:#52647b !important}
    .saved-summary{background:#fff !important;border-color:#d5deea !important}
    .saved-summary span{color:#52647b !important}.saved-summary b{color:#172235 !important}
    [data-testid="stTabs"] button{color:#26364d !important}
    [data-testid="stCode"],[data-testid="stCode"] pre,[data-testid="stCode"] code,pre,code{background:#f0f3f8 !important;color:#172235 !important}
    [data-testid="stAlert"],[data-testid="stNotification"],[data-testid="stAlert"]>div{background:#fff !important;color:#172235 !important;border-color:#c8d3e1 !important}
    [data-testid="stAlert"] *,[data-testid="stNotification"] *{color:#172235 !important}
    hr{border-color:#d5deea !important}
    /* Light theme contrast override: neutralize dark-mode global white text rules. */
    .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"]{color:#172235 !important}
    [data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li,
    [data-testid="stWidgetLabel"], [data-testid="stWidgetLabel"] p,
    [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p,
    [data-testid="stMetricLabel"], [data-testid="stMetricValue"],
    [data-testid="stMarkdownContainer"] strong, label, h1,h2,h3,h4,h5,h6 {color:#172235 !important;}
    [data-testid="stAlert"], [data-testid="stNotification"], [data-testid="stAlert"] > div,
    [data-testid="stNotification"] > div {background:#fff !important;color:#172235 !important;border:1px solid #c8d3e1 !important;}
    [data-testid="stAlert"] *, [data-testid="stNotification"] * {color:#172235 !important;text-shadow:none !important;}
    [data-testid="stCode"], [data-testid="stCode"] pre, [data-testid="stCode"] code,
    pre, code {background:#f0f3f8 !important;color:#172235 !important;}
    .browser-status{background:#eef4fb !important;color:#172235 !important;border-color:#b9c9dc !important;}
    .match-panel{background:#fff !important;color:#172235 !important;border-color:#cbd8e8 !important;}
    .match-title,.saved-summary b{color:#172235 !important;}
    .match-sub,.saved-summary span,.section-note,.odds-label{color:#52647b !important;}
    .saved-summary{background:#fff !important;border-color:#cbd8e8 !important;}
    div[data-testid="stVerticalBlockBorderWrapper"]{background:#fff !important;border-color:#d5deea !important;}
    [data-testid="stTabs"] button{color:#172235 !important;}
    div.stButton>button, div.stFormSubmitButton>button{color:#172235 !important;border-color:#b8c9dc !important;}
    input,textarea,[data-baseweb="select"]>div{color:#172235 !important;background:#fff !important;}
    </style>
    """, unsafe_allow_html=True)
    st.markdown("""
    <style>
    /* Final high-specificity light palette overrides dark-mode global white text. */
    .stApp, .stApp p, .stApp span, .stApp label, .stApp li, .stApp small,
    .stApp [data-testid="stMarkdownContainer"] *, .stApp [data-testid="stWidgetLabel"] *,
    .stApp [data-testid="stCaptionContainer"] *, .stApp [data-testid="stMetric"] * {color:#172235 !important;text-shadow:none !important;}
    .stApp [data-testid="stCaptionContainer"] *, .stApp .match-sub, .stApp .section-note,
    .stApp .odds-label, .stApp .saved-summary span {color:#52647b !important;}
    .stApp button, .stApp button *, .stApp [role="button"], .stApp [role="button"] * {color:#172235 !important;}
    .stApp button[kind="secondary"] {background:#e7eef7 !important;border:1px solid #aebed1 !important;color:#172235 !important;}
    .stApp input, .stApp textarea, .stApp [data-baseweb="select"] *, .stApp [data-baseweb="input"] * {color:#172235 !important;background-color:#fff !important;}
    .stApp [data-testid="stAlert"], .stApp [data-testid="stNotification"], .stApp [data-testid="stCode"],
    .stApp pre, .stApp code {background:#f0f3f8 !important;color:#172235 !important;}
    .stApp .odd-chip, .stApp .odd-chip * {color:#fff !important;}
    div[data-testid="stVerticalBlockBorderWrapper"] {background:#fff !important;border-color:#d5deea !important;}
    /* User-requested pure black typography and high-contrast checkbox controls. */
    .stApp, .stApp p, .stApp span, .stApp label, .stApp small, .stApp li,
    .stApp [data-testid="stMarkdownContainer"] *, .stApp [data-testid="stWidgetLabel"] *,
    .stApp [data-testid="stCaptionContainer"] *, .stApp [data-testid="stMetric"] *,
    .stApp .match-sub, .stApp .section-note, .stApp .odds-label, .stApp .saved-summary span {
      color:#000000 !important; opacity:1 !important; text-shadow:none !important;
    }
    .stApp input[type="checkbox"] {accent-color:#000000 !important; outline:2px solid #000000 !important; outline-offset:1px !important;}
    .stApp [data-testid="stCheckbox"] label, .stApp [data-testid="stCheckbox"] label *,
    .stApp [data-testid="stCheckbox"] span, .stApp [data-testid="stCheckbox"] svg {color:#000000 !important; opacity:1 !important;}
    .stApp [data-testid="stCheckbox"] [role="checkbox"] {border:2px solid #000000 !important; background:#ffffff !important; opacity:1 !important;}
    .stApp [data-testid="stCheckbox"] [role="checkbox"][aria-checked="true"] {background:#000000 !important; border-color:#000000 !important;}
    .stApp [data-testid="stCheckbox"] [role="checkbox"][aria-checked="true"] svg {color:#ffffff !important; fill:#ffffff !important;}
    .stApp [data-testid="stExpander"] summary, .stApp [data-testid="stExpander"] summary * {color:#000000 !important;}
    .stApp [data-testid="stExpander"] summary {background:#ffffff !important;border:1px solid #000000 !important;}
    </style>
    """, unsafe_allow_html=True)
if snap["last_updated"]:
    st.caption("Updated " + snap["last_updated"].strftime("%I:%M:%S %p") + " · Odds poll every 40 seconds · status refresh every 2.5 seconds")
else:
    st.caption("Connecting to ProTrader247 · Odds poll every 40 seconds · status refresh every 2.5 seconds")

page_home, page_active, page_completed, page_settings, page_errors, page_debug = st.tabs(
    [
        f"🏠 {sport_label.title()} Home",
        f"📈 {sport_label.title()} Active Trades",
        f"✅ {sport_label.title()} Completed Trades",
        f"⚙️ {sport_label.title()} Settings",
        f"🛑 {sport_label.title()} Errors",
        "🖼️ Debug Viewer",
    ]
)

with page_home:
    def team_names(teams):
        parts = re.split(r"\s+v\s*/\s*s\s*|\s+vs?\.?\s*", teams or "", maxsplit=1, flags=re.I)
        return [p.strip() for p in parts if p.strip()] if len(parts) == 2 else ["Team A", "Team B"]

    def show_odds(m):
        vals = m.get("odds") or []
        names = team_names(m.get("teams", ""))
        if len(vals) < 2:
            st.markdown('<span class="odd-missing">BACK odds temporarily unavailable</span>', unsafe_allow_html=True)
            return
        cols = st.columns(2)
        for i, col in enumerate(cols):
            with col:
                st.markdown(f'<div class="odds-label">{names[i].upper()} · BACK</div><div class="odd-chip">{float(vals[i]):.2f}</div>', unsafe_allow_html=True)

    def render_match_panel(items, category, scheduled_keys):
        # Only the match rows live inside the bordered scrolling box.
        chosen = []
        if not snap["first_attempt_done"] and not items:
            with st.container(height=250, border=True):
                st.info("⏳ Fetching matches from ProTrader247…")
        elif not items:
            with st.container(height=250, border=True):
                st.info("No matches with odds are available right now.")
        else:
            with st.container(height=250, border=True):
                for m in items:
                    is_scheduled = m["match_key"] in scheduled_keys
                    match_progress = progress_by_key.get(m["match_key"], {})
                    is_completed = bool(match_progress.get("exit_taken"))
                    with st.container(border=False):
                        c1, c2 = st.columns([1.15, 1])
                        with c1:
                            if is_completed:
                                st.markdown('<div style="background:#e4f8ec;border-left:4px solid #20a464;border-radius:7px;padding:7px 9px;margin-bottom:5px"><span style="color:#126b40;font-weight:800">✓ COMPLETED</span></div>', unsafe_allow_html=True)
                            elif is_scheduled:
                                st.markdown('<div style="background:#173b35;border-left:4px solid #36d399;border-radius:7px;padding:7px 9px;margin-bottom:5px"><span style="color:#75efb5;font-weight:800">✓ SCHEDULED</span></div>', unsafe_allow_html=True)
                            checked = st.checkbox(
                                format_fixture_name(m["teams"]), key="pick_" + category + "_" + m["match_key"],
                                disabled=is_scheduled, value=False
                            )
                            st.caption("Starts: " + (m.get("match_start") or ("Live" if category == "inplay" else "Time not detected")))
                        with c2:
                            show_odds(m)
                        if checked and not is_scheduled:
                            chosen.append(m)
        # The action is deliberately outside the bordered/scrollable match list.
        if st.button("＋ Add selected matches", key="add_selected_" + category,
                     type="primary", use_container_width=True):
            if not chosen:
                # Re-read checkbox state because the list renderer's local list is
                # populated only on this rerun; this message guides selection.
                st.warning("Select one or more matches inside the list first, then click Add selected matches.")
            else:
                save_selections(chosen)
                st.success(f"{len(chosen)} match(es) added. Configure the strategy below, then click Save Strategy to launch the browser.")
                st.rerun()

    # Original layout: two equal panels on top, Scheduled Matches full-width below.
    progress_by_key = {m["match_key"]: get_trade_progress(m["match_key"]) for m in selected}
    scheduled_keys = {m["match_key"] for m in selected}
    col_live, col_today = st.columns(2, gap="small")

    with col_live:
        st.subheader(f"🔴 In-play ({len(live)})")
        st.markdown('<div class="section-note">Live matches · Minimum BACK odds</div>', unsafe_allow_html=True)
        render_match_panel(live, "inplay", scheduled_keys)

    with col_today:
        st.subheader(f"📅 Today's Upcoming Matches ({len(upcoming)})")
        st.markdown('<div class="section-note">Upcoming matches · Start time and BACK odds</div>', unsafe_allow_html=True)
        render_match_panel(upcoming, "upcoming", scheduled_keys)

    # A saved schedule is visible only while its fixture exists in the latest
    # In-play or Today's Upcoming feed. This prevents yesterday's stale rows
    # from remaining in Scheduled after the source no longer lists them.
    current_feed_keys = {x.get("match_key") for x in (live + upcoming) if x.get("match_key")}
    scheduled_display = [
        m for m in selected
        if m.get("match_key") in current_feed_keys
        and not progress_by_key.get(m["match_key"], {}).get("exit_taken")
        and not progress_by_key.get(m["match_key"], {}).get("match_completed")
    ]
    st.divider()
    st.subheader(f"🗓️ Scheduled Matches ({len(scheduled_display)})")
    st.markdown('<div class="section-note">Saved strategies stay locked. Use Edit to change settings or Delete to remove a match.</div>', unsafe_allow_html=True)
    with st.container(height=270, border=True):
        if not scheduled_display:
            st.info("No scheduled matches yet.")
        else:
            for index, m in enumerate(scheduled_display, start=1):
                if index > 1:
                    st.markdown('<div class="scheduled-match-gap"></div>', unsafe_allow_html=True)
                names = team_names(m["teams"])
                team_options = ["Favorites", *names]
                if not bool(m.get("strategy_saved", 0)):
                    saved_team = strategy_defaults["entry_team"]
                    if saved_team == "Team A":
                        saved_team = names[0]
                    elif saved_team == "Team B":
                        saved_team = names[1] if len(names) > 1 else names[0]
                else:
                    saved_team = m.get("entry_team") or names[0]
                    if saved_team == "Team A":
                        saved_team = names[0]
                    elif saved_team == "Team B":
                        saved_team = names[1] if len(names) > 1 else names[0]
                    if saved_team not in team_options:
                        saved_team = names[0]
                key = m["match_key"]
                is_saved = bool(m.get("strategy_saved", 0))
                editing = st.session_state.get("editing_match_key") == key
                with st.container(border=False):
                    head, edit_col, delete_col = st.columns([8, 1, 1])
                    with head:
                        st.markdown(f"**{index}. {format_fixture_name(m['teams'])}**")
                        status_text = "✓ STRATEGY SAVED" if is_saved else "Configuration not saved"
                        st.caption(f"{status_text} · {str(m.get('sport') or 'cricket').title()} · Start: {m.get('match_start') or 'Not detected'} · {'In-play' if m.get('category') == 'inplay' else 'Today'}")
                    with edit_col:
                        if is_saved and not editing:
                            if st.button("✏️", key="edit_" + key, help="Edit strategy"):
                                st.session_state["editing_match_key"] = key
                                st.rerun()
                    with delete_col:
                        if st.button("🗑️", key="delete_" + key, help="Delete scheduled match"):
                            service.stop_strategy(key)
                            remove_selection(key)
                            if st.session_state.get("editing_match_key") == key:
                                st.session_state.pop("editing_match_key", None)
                            st.rerun()

                    if is_saved and not editing:
                        # Read-only summary: no disabled dropdowns or input widgets are shown.
                        is_tennis_match = str(m.get("sport") or "cricket").casefold() == "tennis"
                        team_value = m.get("entry_team") or names[0]
                        min_value = float(m.get("entry_min_odds", 1.13))
                        max_value = float(m.get("entry_max_odds", 1.20))
                        exit_value = float(m.get("exit_odds", 1.03))
                        stake_value = float(m.get("stake", 100))
                        monitor = snap.get("monitoring", {}).get(key, {})
                        browser_state = snap.get("browser_review", {}).get(key)
                        time_value = browser_state or "Waiting for browser launch status"
                        sport_fields = (f'<div><span>Entry Player</span><b>{team_value}</b></div>' if is_tennis_match else
                                        f'<div><span>Innings</span><b>{m.get("innings") or "Second Innings"}</b></div>'
                                        f'<div><span>Target Over</span><b>{int(m.get("over_number",16))}</b></div>'
                                        f'<div><span>Entry Team (ProTrader)</span><b>{team_value}</b></div>'
                                        f'<div><span>CREX Team Names</span><b>{m.get("crex_team1","")} / {m.get("crex_team2","")}</b></div>')
                        st.markdown(
                            f'<div class="saved-summary">{sport_fields}'
                            f'<div><span>Entry Odds Range</span><b>{min_value:.2f} – {max_value:.2f}</b></div>'
                            f'<div><span>Exit Odds</span><b>{exit_value:.2f}</b></div>'
                            f'<div><span>Stake</span><b>₹{stake_value:.2f}</b></div>'
                            f'<div><span>Monitoring</span><b>{time_value}</b></div>'
                            f'</div>', unsafe_allow_html=True)
                        status = monitor.get("status", "WAITING_FOR_MONITOR")
                        status_labels = {
                            "WAITING_FOR_LIVE_STATE": "Waiting for live odds data",
                            "CREX_UNAVAILABLE": monitor.get("message", "CREX live card unavailable"),
                            "CREX_UNAVAILABLE": monitor.get("message", "CREX live card unavailable"),
                            "PRELOGIN_READY": monitor.get("message", "Browser pre-login threshold reached"),
                            "LIVE_STATE_UNAVAILABLE": "Live innings/over unavailable from source",
                            "MATCH_NOT_INPLAY": "Waiting for match to become in-play",
                            "MATCH_NOT_IN_FEED": "Selected match is not in the current In-play/Today feed",
                            "WAITING_FOR_INNINGS": monitor.get("message", "Waiting for selected innings"),
                            "COUNTDOWN_TO_TARGET": monitor.get("message", "Countdown active"),
                            "TARGET_OVER_REACHED": monitor.get("message", "Target over reached"),
                            "ENTRY_CONDITION_MATCHED": monitor.get("message", "Selected-team odds condition matched"),
                            "ENTRY_CONDITIONS_MATCHED": monitor.get("message", "Selected-team odds condition matched"),
                            "WAITING_FOR_ODDS": monitor.get("message", "Waiting for live odds"),
                            "ODDS_UNAVAILABLE": monitor.get("message", "Selected team BACK odds unavailable"),
                            "ODDS_UNVERIFIED": monitor.get("message", "Verified third BACK prices unavailable; waiting safely"),
                            "ODDS_OUTSIDE_RANGE": monitor.get("message", "Odds outside configured range"),
                            "ENTRY_RANGE_REACHED": monitor.get("message", "Tennis player odds reached the configured entry range"),
                            "WAITING_FOR_TARGET_OVER": monitor.get("message", "Waiting for configured innings/over"),
                            "INVALID_ODDS_RANGE": monitor.get("message", "Invalid minimum/maximum odds range"),
                        }
                        st.markdown("**Trade report**")
                        trade_progress = get_trade_progress(key)
                        milestones = [
                            ("entry_monitoring_started", "Entry monitoring starts"),
                            ("entry_taken", "Entry taken"),
                            ("exit_monitoring_started", "Exit monitoring starts"),
                            ("exit_taken", "Exit taken — Trade closed"),
                        ]
                        if trade_progress.get("match_completed"):
                            st.success("Scheduled status: COMPLETED")
                            st.warning(trade_progress.get("completion_note") or "Match completed; exit was not matched.")
                        elif trade_progress.get("exit_taken"):
                            st.success("Scheduled status: COMPLETED — Entry and Exit matched successfully")
                        for field, label_text in milestones:
                            done = bool(trade_progress.get(field))
                            detail = ""
                            if field == "entry_taken" and done:
                                detail = f" · {trade_progress.get('entry_team','')} @ {float(trade_progress.get('entry_odds') or 0):.2f} · ₹{float(trade_progress.get('entry_stake') or 0):.2f}"
                            elif field == "exit_taken" and done:
                                detail = f" · {trade_progress.get('exit_team','')} @ {float(trade_progress.get('exit_odds') or 0):.2f} · ₹{float(trade_progress.get('exit_stake') or 0):.2f}"
                            st.markdown(("🟢 **" if done else "⚪ ") + label_text + ("**" if done else "") + detail)
                        monitor_path = monitor.get("monitor_log_path")
                        if monitor_path and Path(monitor_path).exists():
                            try:
                                with st.expander(("ProTrader tennis odds monitoring log" if str(m.get("sport") or "cricket").casefold() == "tennis" else "CREX + odds monitoring log"), expanded=False):
                                    st.code("\n".join(Path(monitor_path).read_text(encoding="utf-8", errors="replace").splitlines()[-12:]), language="text")
                            except Exception as exc:
                                st.error(f"Could not read monitoring log: {type(exc).__name__}: {exc}")
                        browser_path = snap.get("browser_log_paths", {}).get(key)
                        if browser_path and Path(browser_path).exists():
                            try:
                                with st.expander("BACK entry + LAY exit execution log", expanded=False):
                                    st.code("\n".join(Path(browser_path).read_text(encoding="utf-8", errors="replace").splitlines()[-20:]), language="text")
                            except Exception as exc:
                                st.error(f"Could not read browser log: {type(exc).__name__}: {exc}")
                        process_state = snap.get("browser_processes", {}).get(key)
                        if process_state:
                            exit_code, pid = process_state
                            if exit_code is None:
                                st.caption(f"Browser process: RUNNING · PID {pid}")
                            else:
                                st.caption(f"Browser process: EXITED · PID {pid} · exit code {exit_code} · check Settings → Debug Log")
                    else:
                        with st.form("config_" + key):
                            is_tennis = str(m.get("sport") or "cricket").casefold() == "tennis"
                            a,b,c,dcol = st.columns(4)
                            if is_tennis:
                                innings = "Second Innings"
                                target_over = 16
                                with a:
                                    entry_team = st.selectbox("Favourite / Entry Player", team_options, index=team_options.index(saved_team), key="entry_" + key)
                                with b:
                                    min_default = float(m.get("entry_min_odds",1.13) if is_saved else strategy_defaults["entry_min_odds"])
                                    min_odds = st.number_input("Minimum Entry Odds", 1.01, 1000.0, min_default, step=.01, format="%.2f", key="min_" + key)
                                with c:
                                    max_default = float(m.get("entry_max_odds",1.20) if is_saved else strategy_defaults["entry_max_odds"])
                                    max_odds = st.number_input("Maximum Entry Odds", 1.01, 1000.0, max_default, step=.01, format="%.2f", key="max_" + key)
                                    exit_default = float(m.get("exit_odds",1.03) if is_saved else strategy_defaults["exit_odds"])
                                    exit_odds = st.number_input("Exit Odds", 1.01, 1000.0, exit_default, step=.01, format="%.2f", key="exit_" + key)
                                with dcol:
                                    stake_default = float(m.get("stake",100) if is_saved else strategy_defaults["stake"])
                                    stake = st.number_input("Stake (₹)", 1.0, 5000.0, stake_default, step=1.0, key="stake_" + key)
                                    st.markdown("**Monitoring**")
                                    st.caption("ProTrader tennis odds only · no CREX / target over")
                                crex_team1 = crex_team2 = ""
                                prelogin_buffer = float(m.get("prelogin_buffer",0.50) if is_saved else strategy_defaults["prelogin_buffer"])
                            else:
                                innings_options = ["First Innings", "Second Innings"]
                                saved_innings = (m.get("innings") or "Second Innings") if is_saved else strategy_defaults["innings"]
                                innings_idx = innings_options.index(saved_innings) if saved_innings in innings_options else 1
                                with a:
                                    innings = st.selectbox("Innings", innings_options, index=innings_idx, key="innings_" + key)
                                    entry_team = st.selectbox("Entry Team", team_options, index=team_options.index(saved_team), key="entry_" + key)
                                with b:
                                    target_default = int(m.get("over_number",16) if is_saved else strategy_defaults["target_over"])
                                    target_over = st.number_input("Target Over", 1, 50, target_default, key="over_" + key)
                                    min_default = float(m.get("entry_min_odds",1.13) if is_saved else strategy_defaults["entry_min_odds"])
                                    min_odds = st.number_input("Minimum Entry Odds", 1.01, 1000.0, min_default, step=.01, format="%.2f", key="min_" + key)
                                with c:
                                    max_default = float(m.get("entry_max_odds",1.20) if is_saved else strategy_defaults["entry_max_odds"])
                                    max_odds = st.number_input("Maximum Entry Odds", 1.01, 1000.0, max_default, step=.01, format="%.2f", key="max_" + key)
                                    exit_default = float(m.get("exit_odds",1.03) if is_saved else strategy_defaults["exit_odds"])
                                    exit_odds = st.number_input("Exit Odds", 1.01, 1000.0, exit_default, step=.01, format="%.2f", key="exit_" + key)
                                with dcol:
                                    stake_default = float(m.get("stake",100) if is_saved else strategy_defaults["stake"])
                                    stake = st.number_input("Stake (₹)", 1.0, 5000.0, stake_default, step=1.0, key="stake_" + key)
                                    st.markdown("**Monitoring Time**")
                                    st.caption("CREX innings/over check + pre-login at max odds plus buffer")
                                st.markdown("**CREX live-score team names (type exactly as shown on CREX)**")
                                crex_c1, crex_c2, crex_buf = st.columns([1, 1, 1])
                                with crex_c1:
                                    crex_team1 = st.text_input("CREX Team 1", value=m.get("crex_team1", ""), placeholder="e.g. PAK U19", key="crex1_" + key)
                                with crex_c2:
                                    crex_team2 = st.text_input("CREX Team 2", value=m.get("crex_team2", ""), placeholder="e.g. NEP U19", key="crex2_" + key)
                                with crex_buf:
                                    prelogin_buffer = st.number_input("Pre-login buffer", min_value=0.0, max_value=5.0, value=float(m.get("prelogin_buffer", 0.50) if is_saved else strategy_defaults["prelogin_buffer"]), step=0.10, format="%.2f", key="prelogin_buffer_" + key)
                                st.caption("Example: maximum entry odds 4.80 + buffer 0.50 = browser pre-login threshold 5.30. Entry still waits for the exact configured odds range.")
                            enabled = st.checkbox("Enable this match configuration", value=True if not is_saved else bool(m.get("enabled",0)), key="enabled_" + key)
                            if st.form_submit_button("Save Strategy & Launch ProTrader", type="primary", use_container_width=True):
                                if min_odds > max_odds:
                                    st.error("Minimum entry odds cannot exceed maximum entry odds.")
                                else:
                                    if not is_tennis and (not crex_team1.strip() or not crex_team2.strip()):
                                        st.error("Enter both CREX team names exactly as displayed on the CREX live-score card.")
                                    else:
                                        service.stop_strategy(key)
                                        update_match_config(key, target_over, min_odds, max_odds, exit_odds,
                                                            stake, entry_team, enabled, "AUTO", innings,
                                                            crex_team1, crex_team2, prelogin_buffer)
                                        update_trade_progress(key, "entry_monitoring_started")
                                        st.session_state.pop("editing_match_key", None)
                                        st.success("Tennis strategy saved. ProTrader odds-only monitoring is enabled." if is_tennis else "Strategy saved. Monitoring will use the configured CREX innings/target-over gate and ProTrader odds.")
                                        st.rerun()




def _latest_match_log_line(match_key, snap, data_dir):
    """Return exactly one newest log line for this match, across its own logs."""
    candidates = []
    for mapping_name in ("browser_log_paths",):
        value = snap.get(mapping_name, {}).get(match_key)
        if value:
            candidates.append(Path(value))
    monitor = snap.get("monitoring", {}).get(match_key, {})
    if monitor.get("monitor_log_path"):
        candidates.append(Path(monitor["monitor_log_path"]))
    if data_dir.exists():
        candidates.extend(data_dir.glob(f"browser_{match_key}_*.log"))
        candidates.extend(data_dir.glob(f"monitor_{match_key}_*.log"))
    unique = {}
    for path in candidates:
        try:
            if path.exists() and path.is_file():
                unique[str(path.resolve())] = path
        except OSError:
            continue
    newest = None
    newest_mtime = -1
    for path in unique.values():
        try:
            mtime = path.stat().st_mtime
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            if lines and mtime >= newest_mtime:
                newest_mtime = mtime
                newest = lines[-1]
        except (OSError, UnicodeError):
            continue
    return newest or "Waiting for the first match log update."


with page_active:
    # Active trades are shown in a compact table-like layout. Keep the live
    # status and latest log in Comments without changing trade lifecycle logic.
    active_items = []
    for match in selected:
        progress_state = get_trade_progress(match["match_key"])
        if progress_state.get("entry_taken") and not progress_state.get("exit_taken") and not progress_state.get("match_completed"):
            active_items.append((match, progress_state))
    st.subheader(f"📈 Active Trades ({len(active_items)})")
    st.caption("Open positions waiting for their exit. Latest monitoring information appears in Comments.")
    data_dir = get_data_dir()
    active_header = st.columns([2.5, 1, 1, 3.5])
    for col, label in zip(active_header, ("Match Name", "Entry", "Exit", "Comments")):
        with col:
            st.markdown(f"**{label}**")
    st.divider()
    if not active_items:
        st.info("No active trades. A match appears here after its BACK entry is confirmed matched.")
    for match, progress_state in active_items:
        teams = format_fixture_name(match.get("teams", "Selected match"))
        entry_team = progress_state.get("entry_team") or match.get("entry_team") or "—"
        entry_odds = progress_state.get("entry_odds")
        entry_stake = progress_state.get("entry_stake")
        exit_target = match.get("exit_odds", 1.03)
        latest_line = _latest_match_log_line(match["match_key"], snap, data_dir)
        row = st.columns([2.5, 1, 1, 3.5])
        with row[0]:
            st.markdown(f"**{teams}**")
        with row[1]:
            st.markdown(f"**{float(entry_odds):.2f}**" if entry_odds is not None else "—")
            st.caption(f"{entry_team} · ₹{float(entry_stake):,.2f}" if entry_stake is not None else str(entry_team))
        with row[2]:
            st.markdown(f"**{float(exit_target):.2f}**" if exit_target is not None else "—")
            st.caption("Target")
        with row[3]:
            st.markdown("🟡 **WAITING FOR EXIT**")
            st.caption(latest_line)
        st.divider()

with page_completed:
    # Keep completed-trade history isolated by the selected sport.
    completed_items = []
    for match in selected:
        progress_state = get_trade_progress(match["match_key"])
        if progress_state.get("exit_taken") or progress_state.get("match_completed"):
            completed_items.append((match, progress_state))
    st.subheader(f"✅ Completed Trades ({len(completed_items)})")
    st.caption("Completed trades — successful exits and strategies closed after match completion or a persistent error.")
    header_cols = st.columns([2.5, 1, 1, 3.5, 0.65])
    for col, label in zip(header_cols, ("Match Name", "Entry", "Exit", "Comments", "Delete")):
        with col:
            st.markdown(f"**{label}**")
    st.divider()
    if completed_items:
        for match, progress_state in completed_items:
            key = match["match_key"]
            c_match, c_entry, c_exit, c_status, c_delete = st.columns([2.5, 1, 1, 3.5, 0.65])
            with c_match:
                st.write(format_fixture_name(match.get("teams", "—")))
            with c_entry:
                value = progress_state.get("entry_odds")
                st.write(f"{float(value):.2f}" if value is not None else "—")
            with c_exit:
                value = progress_state.get("exit_odds")
                st.write(f"{float(value):.2f}" if value is not None else "—")
            with c_status:
                if progress_state.get("exit_taken"):
                    st.markdown("<span class='ct-trade-comment ct-trade-success'>SUCCESS</span>", unsafe_allow_html=True)
                elif str(progress_state.get("completion_status") or "").startswith("ERROR"):
                    note = progress_state.get("completion_note") or "ERROR"
                    st.markdown(f"<span class='ct-trade-comment ct-trade-error'>{escape(str(note))}</span>", unsafe_allow_html=True)
                else:
                    note = progress_state.get("completion_note") or "Match completed; exit not executed"
                    st.markdown(f"<span class='ct-trade-comment'>{escape(str(note))}</span>", unsafe_allow_html=True)
            with c_delete:
                if st.button("🗑️", key="delete_completed_" + key, help="Permanently delete completed trade"):
                    get_service().stop_strategy(key)
                    remove_selection(key)
                    st.rerun()
            st.divider()
    else:
        st.info("No completed trades yet. Trades appear here after a matched LAY exit, confirmed match completion, or an error that remains unresolved for 15 minutes.")

with page_settings:
    st.subheader(f"{sport_label.title()} Settings")
    st.write("Odds polling: 40 seconds.")
    st.markdown("### Default Schedule Strategy")
    st.caption(f"These defaults apply only to newly configured {sport_label.title()} matches. Existing saved schedules are not changed.")
    with st.form(f"strategy_defaults_form_{active_sport}"):
        d = get_strategy_defaults(active_sport)
        dc1, dc2, dc3, dc4 = st.columns(4)
        if active_sport == "tennis":
            default_innings = d["innings"]
            default_target_over = int(d["target_over"])
            default_prelogin_buffer = float(d["prelogin_buffer"])
            with dc1:
                default_entry_team = st.selectbox("Default Favourite / Entry Player", ["Favorites", "Team A", "Team B"], index=["Favorites", "Team A", "Team B"].index(d["entry_team"]))
            with dc2:
                default_stake = st.number_input("Default Stake (₹)", min_value=1.0, max_value=5000.0, value=float(d["stake"]), step=1.0)
            with dc3:
                default_min_odds = st.number_input("Default Minimum Entry Odds", min_value=1.01, max_value=1000.0, value=float(d["entry_min_odds"]), step=0.01, format="%.2f")
            with dc4:
                default_max_odds = st.number_input("Default Maximum Entry Odds", min_value=1.01, max_value=1000.0, value=float(d["entry_max_odds"]), step=0.01, format="%.2f")
                default_exit_odds = st.number_input("Default Exit Odds", min_value=1.01, max_value=1000.0, value=float(d["exit_odds"]), step=0.01, format="%.2f")
            st.caption("Tennis uses ProTrader odds only. CREX, innings and target-over settings do not apply.")
        else:
            with dc1:
                default_innings = st.selectbox("Default Innings", ["First Innings", "Second Innings"], index=0 if d["innings"] == "First Innings" else 1)
                default_target_over = st.number_input("Default Target Over", min_value=1, max_value=50, value=int(d["target_over"]))
            with dc2:
                default_entry_team = st.selectbox("Default Entry Team", ["Favorites", "Team A", "Team B"], index=["Favorites", "Team A", "Team B"].index(d["entry_team"]))
                default_stake = st.number_input("Default Stake (₹)", min_value=1.0, max_value=5000.0, value=float(d["stake"]), step=1.0)
            with dc3:
                default_min_odds = st.number_input("Default Minimum Entry Odds", min_value=1.01, max_value=1000.0, value=float(d["entry_min_odds"]), step=0.01, format="%.2f")
                default_max_odds = st.number_input("Default Maximum Entry Odds", min_value=1.01, max_value=1000.0, value=float(d["entry_max_odds"]), step=0.01, format="%.2f")
            with dc4:
                default_exit_odds = st.number_input("Default Exit Odds", min_value=1.01, max_value=1000.0, value=float(d["exit_odds"]), step=0.01, format="%.2f")
                default_prelogin_buffer = st.number_input("Default Pre-login Buffer", min_value=0.0, max_value=5.0, value=float(d["prelogin_buffer"]), step=0.10, format="%.2f")
        if st.form_submit_button("Save Default Values", type="primary", use_container_width=True):
            try:
                save_strategy_defaults({
                    "innings": default_innings, "target_over": default_target_over,
                    "entry_team": default_entry_team, "stake": default_stake,
                    "entry_min_odds": default_min_odds, "entry_max_odds": default_max_odds,
                    "exit_odds": default_exit_odds, "prelogin_buffer": default_prelogin_buffer,
                }, sport=active_sport)
                # Refresh only unsaved schedules for this sport.
                for scheduled_match in selected:
                    if not bool(scheduled_match.get("strategy_saved", 0)):
                        match_key = scheduled_match["match_key"]
                        for prefix in ("innings_", "entry_", "over_", "min_", "max_", "exit_", "stake_", "prelogin_buffer_"):
                            st.session_state.pop(prefix + match_key, None)
                st.success(f"{sport_label.title()} default schedule values saved. They will apply only to newly configured {sport_label.title()} matches.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
    st.divider()
    st.markdown("### ProTrader247 browser")
    st.caption("Browser windows open visibly for you to review; no Command Prompt window is opened. Diagnostics are available in the Errors tab.")
    st.info("Save Strategy & Launch starts the selected match workflow. CricTrader signs in, dismisses supported pop-ups, opens the selected match and prepares the Bet Slip with your configured team and stake. Default stake is ₹100; you can change it per match.")
    if st.button("🧪 Test browser launch + login", type="primary", use_container_width=True):
        try:
            app_dir = Path(__file__).resolve().parent
            env_file = app_dir / ".env"
            if not env_file.exists():
                st.error("The .env file is missing. Create it from .env.example and enter credentials locally.")
            else:
                data_dir = get_data_dir()
                stamp = __import__("time").strftime("%Y%m%d_%H%M%S")
                log_path = data_dir / f"login_test_{stamp}.log"
                with log_path.open("a", encoding="utf-8") as log_handle:
                    log_handle.write(f"[{stamp}] LOGIN TEST REQUESTED\\n")
                    log_handle.flush()
                    kwargs = {
                        "cwd": str(app_dir), "stdout": log_handle,
                        "stderr": subprocess.STDOUT, "close_fds": True
                    }
                    if os.name == "nt":
                        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                        startupinfo = subprocess.STARTUPINFO()
                        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                        startupinfo.wShowWindow = 0
                        kwargs["startupinfo"] = startupinfo
                    else:
                        kwargs["start_new_session"] = True
                    proc = subprocess.Popen(
                        [sys.executable, "-u", "-m", "app.browser_runner", "--login-only"],
                        **kwargs
                    )
                st.session_state["ct_latest_test_log"] = str(log_path)
                st.session_state["ct_latest_test_sport"] = active_sport
                st.success(f"Browser test started (PID {proc.pid}). See {sport_label.title()} Errors tab for output.")
        except Exception as exc:
            st.error(f"Could not start browser: {type(exc).__name__}: {exc}")
    st.warning("CricTrader can prepare the selected match Bet Slip and fill the configured stake, but it will not submit the final Place Bet action automatically. Review the match, team, odds and amount, then confirm manually.")
    if st.button("⛔ Stop All Monitoring", type="primary"):
        stop_all()
        st.success("All match monitoring disabled.")
        st.rerun()

with page_errors:
    st.subheader("🛑 Errors & Diagnostics")
    st.caption(f"Only {sport_label.title()} match logs are shown here. No Command Prompt is opened.")
    data_dir = get_data_dir()
    log_paths = []
    active_match_keys = {str(m.get("match_key", "")) for m in selected if m.get("match_key")}
    browser_path_map = snap.get("browser_log_paths", {})
    for match_key in active_match_keys:
        value = browser_path_map.get(match_key)
        if value:
            log_paths.append(Path(value))
        if data_dir.exists():
            log_paths.extend(data_dir.glob(f"browser_{match_key}_*.log"))
            log_paths.extend(data_dir.glob(f"monitor_{match_key}_*.log"))
    # A manually launched diagnostic test has no match association; show it
    # only on the sport tab from which it was started.
    latest_test = st.session_state.get("ct_latest_test_log")
    if latest_test and st.session_state.get("ct_latest_test_sport", active_sport) == active_sport:
        log_paths.append(Path(latest_test))

    # Empty files are intentionally excluded. This also hides the match/log
    # headings after a user clears a file, while allowing them to reappear
    # automatically when the still-running process writes new content.
    unique_logs = []
    seen = set()
    for path in log_paths:
        try:
            key_path = str(path.resolve())
            if key_path not in seen and path.is_file() and path.stat().st_size > 0:
                seen.add(key_path)
                unique_logs.append(path)
        except OSError:
            continue

    clear_col, count_col = st.columns([1, 5])
    with clear_col:
        if st.button("🗑️ Clear all logs", key="clear_all_diagnostic_logs", type="secondary"):
            cleared = 0
            for path in unique_logs:
                try:
                    path.write_text("", encoding="utf-8")
                    cleared += 1
                except OSError:
                    try:
                        path.unlink(missing_ok=True)
                        cleared += 1
                    except OSError:
                        pass
            try:
                service.clear_error()
            except Exception:
                pass
            st.success(f"Cleared {cleared} log file(s) and the current background error. Active monitoring remains running.")
            st.rerun()
    with count_col:
        st.caption(f"{len(unique_logs)} non-empty diagnostic log file(s) found")

    error_entries = []
    rendered = []
    for path in unique_logs:
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
            if not content.strip():
                continue
            rendered.append((path, content[-10000:]))
            for line in content.splitlines():
                upper = line.upper()
                if any(token in upper for token in ("ERROR", "TRACEBACK", "EXCEPTION", "FAILED", "PERMISSION DENIED", "TARGETCLOSED")):
                    error_entries.append(f"{path.name}: {line}")
        except Exception as exc:
            error_entries.append(f"{path.name}: Could not read log: {type(exc).__name__}: {exc}")

    if error_entries or snap.get("error"):
        st.error("Errors detected")
        if snap.get("error"):
            st.code("Background service: " + str(snap["error"]), language="text")
        st.code("\n".join(error_entries[-80:]) if error_entries else "No browser error lines found.", language="text")
    else:
        st.success("NO ERRORS")

    st.markdown("### Match-wise Logs")
    st.caption("Only matches whose monitoring has started are listed. Expand a match to see its own full logs. Active Trades shows only the latest single line.")
    started_count = 0
    shown_match_log_count = 0
    browser_paths = snap.get("browser_log_paths", {})
    for match in selected:
        match_key = match.get("match_key", "")
        progress_state = get_trade_progress(match_key)
        has_started = bool(progress_state.get("entry_monitoring_started") or progress_state.get("exit_monitoring_started"))
        if not has_started:
            continue
        started_count += 1
        match_log_paths = []
        if browser_paths.get(match_key):
            match_log_paths.append(("ProTrader browser", Path(browser_paths[match_key])))
        monitor_info = snap.get("monitoring", {}).get(match_key, {})
        if monitor_info.get("monitor_log_path"):
            match_log_paths.append(("CREX / odds monitoring", Path(monitor_info["monitor_log_path"])))
        if data_dir.exists():
            for candidate in sorted(data_dir.glob(f"browser_{match_key}_*.log"), key=lambda p: p.stat().st_mtime, reverse=True):
                match_log_paths.append(("ProTrader browser", candidate))
            for candidate in sorted(data_dir.glob(f"monitor_{match_key}_*.log"), key=lambda p: p.stat().st_mtime, reverse=True):
                match_log_paths.append(("CREX / odds monitoring", candidate))
        unique_match_logs = []
        seen_match_logs = set()
        for label, candidate in match_log_paths:
            try:
                resolved = str(candidate.resolve())
                if (resolved not in seen_match_logs and candidate.is_file()
                        and candidate.stat().st_size > 0):
                    seen_match_logs.add(resolved)
                    unique_match_logs.append((label, candidate))
            except OSError:
                continue

        # Do not leave a stale match header after its final log has been cleared.
        if not unique_match_logs:
            continue
        shown_match_log_count += 1
        with st.expander(f"🏏 {format_fixture_name(match.get('teams', 'Scheduled match'))}", expanded=False):
            for label, candidate in unique_match_logs:
                log_col, delete_col = st.columns([10, 0.7])
                with log_col:
                    st.markdown(f"**{label} · {candidate.name}**")
                with delete_col:
                    if st.button("🗑️", key="delete_match_log_" + candidate.name, help="Delete this log and hide its heading"):
                        try:
                            candidate.write_text("", encoding="utf-8")
                            st.success(f"Cleared {candidate.name}")
                        except OSError as exc:
                            st.error(f"Could not clear log: {type(exc).__name__}: {exc}")
                        st.rerun()
                try:
                    content = candidate.read_text(encoding="utf-8", errors="replace")
                    if content.strip():
                        st.code(content, language="text")
                except Exception as exc:
                    st.error(f"Could not read {label} log: {type(exc).__name__}: {exc}")

    if not started_count:
        st.info("No matches have started monitoring yet. Started matches will appear here automatically.")
    elif not shown_match_log_count:
        st.info("Monitoring is still active. Cleared log headings will reappear when new log entries are written.")

    # Hide the entire expander when all logs and detected errors have been cleared.
    if rendered or error_entries:
        with st.expander("All errors and full diagnostic logs", expanded=bool(error_entries)):
            if error_entries:
                st.markdown("**Detected errors**")
                st.code("\n".join(error_entries), language="text")
            for path, content in rendered[:50]:
                log_col, delete_col = st.columns([10, 0.7])
                with log_col:
                    st.markdown(f"**{path.name}**")
                with delete_col:
                    if st.button("🗑️", key="delete_diagnostic_log_" + path.name, help="Delete this log and hide its heading"):
                        try:
                            path.write_text("", encoding="utf-8")
                            st.success(f"Cleared {path.name}")
                        except OSError as exc:
                            st.error(f"Could not clear log: {type(exc).__name__}: {exc}")
                        st.rerun()
                st.code(content, language="text")

    if st.button("🔄 Refresh error status"):
        st.rerun()


if snap["error"]:
    with st.expander("Background refresh details"):
        st.error(snap["error"])

with page_debug:
    import shutil

    st.subheader("🖼️ Cloud Browser Debug Viewer")
    st.caption("View screenshots and diagnostic logs captured for scheduled-match browser sessions.")

    debug_root = (get_data_dir() / "debug_sessions").resolve()
    debug_root.mkdir(parents=True, exist_ok=True)

    # Cleanup controls: nothing is deleted automatically. The user chooses when
    # to remove old PNGs or an entire selected debug session.
    with st.expander("🧹 Screenshot storage cleanup", expanded=False):
        st.caption("Screenshots use disk storage. Cleanup is manual; logs are retained unless you delete the whole session.")
        retention_days = st.number_input(
            "Delete screenshots older than (days)",
            min_value=1, max_value=365, value=14, step=1,
            key="ct_debug_retention_days",
        )
        confirm_old = st.checkbox(
            f"I understand this permanently deletes PNG screenshots older than {int(retention_days)} days",
            key="ct_confirm_old_debug_screenshots",
        )
        if st.button("🗑️ Delete old screenshots", key="ct_delete_old_debug_screenshots", disabled=not confirm_old):
            cutoff = time.time() - int(retention_days) * 86400
            removed = 0
            for candidate in debug_root.glob("*/*.png"):
                try:
                    candidate.resolve().relative_to(debug_root)
                    if candidate.is_file() and candidate.stat().st_mtime < cutoff:
                        candidate.unlink()
                        removed += 1
                except (OSError, ValueError):
                    pass
            st.success(f"Deleted {removed} old screenshot(s). Debug logs were kept.")
            st.rerun()

    sessions = []
    try:
        sessions = sorted(
            [p for p in debug_root.iterdir() if p.is_dir()],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    except OSError as exc:
        st.error(f"Could not list debug sessions: {type(exc).__name__}: {exc}")

    if not sessions:
        st.info("No browser debug sessions found yet. Schedule a match and wait for its browser workflow to start.")
    else:
        session_labels = {
            f"{p.name} · {datetime.fromtimestamp(p.stat().st_mtime).strftime('%d %b %Y %I:%M:%S %p')}": p
            for p in sessions
        }
        selected_label = st.selectbox(
            "Select match debug session (latest first)",
            list(session_labels.keys()),
            index=0,
            key="ct_debug_session_select",
        )
        session_dir = session_labels[selected_label].resolve()

        try:
            session_dir.relative_to(debug_root)
            safe_session = session_dir.is_dir()
        except (ValueError, OSError):
            safe_session = False

        if not safe_session:
            st.error("Invalid debug session path.")
        else:
            files = sorted(
                [p for p in session_dir.iterdir() if p.is_file()],
                key=lambda p: p.name.lower(),
            )
            screenshots = [p for p in files if p.suffix.lower() == ".png"]
            log_file = session_dir / "browser_debug.log"

            metric_a, metric_b, metric_c = st.columns(3)
            metric_a.metric("Screenshots", len(screenshots))
            metric_b.metric("Session files", len(files))
            metric_c.metric("Session", "Latest" if sessions and session_dir == sessions[0] else "Previous")

            if screenshots:
                st.markdown("### Browser screenshots")
                for image_path in screenshots:
                    try:
                        image_path.resolve().relative_to(debug_root)
                        image_col, delete_col = st.columns([10, 0.8], vertical_alignment="top")
                        with image_col:
                            st.markdown(f"**📷 {image_path.name}**")
                            st.image(str(image_path), use_column_width=True)
                            image_bytes = image_path.read_bytes()
                            st.download_button(
                                f"⬇️ Download {image_path.name}",
                                data=image_bytes,
                                file_name=image_path.name,
                                mime="image/png",
                                key="download_debug_image_" + session_dir.name + "_" + image_path.name,
                            )
                        with delete_col:
                            st.markdown(" ")
                            if st.button(
                                "🗑️",
                                key="delete_debug_image_" + session_dir.name + "_" + image_path.name,
                                help=f"Permanently delete {image_path.name}",
                                type="secondary",
                            ):
                                try:
                                    image_path.resolve().relative_to(session_dir)
                                    image_path.unlink(missing_ok=True)
                                    st.success(f"Deleted {image_path.name}")
                                    st.rerun()
                                except (ValueError, OSError) as exc:
                                    st.error(f"Could not delete {image_path.name}: {type(exc).__name__}: {exc}")
                    except (ValueError, OSError):
                        st.warning(f"Skipped an unsafe or unavailable image: {image_path.name}")
            else:
                st.info("No PNG screenshots have been captured for this session.")

            st.markdown("### Browser debug log")
            if log_file.is_file():
                try:
                    log_text = log_file.read_text(encoding="utf-8", errors="replace")
                    st.code(log_text[-50000:] if log_text else "Log file is empty.", language="text")
                    st.download_button(
                        "⬇️ Download browser_debug.log",
                        data=log_text,
                        file_name=f"{session_dir.name}_browser_debug.log",
                        mime="text/plain",
                        key="download_debug_log_" + session_dir.name,
                    )
                except OSError as exc:
                    st.error(f"Could not read debug log: {type(exc).__name__}: {exc}")
            else:
                st.info("browser_debug.log has not been created for this session.")

            # Detailed CORS/network metadata is stored separately so it can be
            # inspected without parsing the human-readable event log.
            network_file = session_dir / "network_events.jsonl"
            environment_file = session_dir / "environment.json"
            st.markdown("### Detailed network diagnostics")
            if network_file.is_file():
                try:
                    network_text = network_file.read_text(encoding="utf-8", errors="replace")
                    st.caption("Includes API OPTIONS preflight and POST request/response metadata. Sensitive headers and bodies are excluded.")
                    st.code(network_text[-40000:] if network_text else "No API network events were captured.", language="json")
                    st.download_button(
                        "⬇️ Download network_events.jsonl",
                        data=network_text,
                        file_name=f"{session_dir.name}_network_events.jsonl",
                        mime="application/x-ndjson",
                        key="download_debug_network_" + session_dir.name,
                    )
                except OSError as exc:
                    st.warning(f"Could not read network diagnostics: {type(exc).__name__}: {exc}")
            else:
                st.info("Detailed network capture is not available in this older session.")

            connectivity_file = session_dir / "connectivity_probe.json"
            storage_file = session_dir / "storage_diagnostics.json"
            for diagnostic_path, title, download_label in (
                (connectivity_file, "Independent server connectivity probe", "connectivity_probe.json"),
                (storage_file, "Persistent storage diagnostics", "storage_diagnostics.json"),
            ):
                if diagnostic_path.is_file():
                    try:
                        diagnostic_text = diagnostic_path.read_text(encoding="utf-8", errors="replace")
                        with st.expander(title, expanded=diagnostic_path == connectivity_file):
                            st.code(diagnostic_text, language="json")
                        st.download_button(
                            f"⬇️ Download {download_label}",
                            data=diagnostic_text,
                            file_name=f"{session_dir.name}_{download_label}",
                            mime="application/json",
                            key=f"download_{download_label}_{session_dir.name}",
                        )
                    except OSError as exc:
                        st.warning(f"Could not read {download_label}: {type(exc).__name__}: {exc}")

            if environment_file.is_file():
                try:
                    environment_text = environment_file.read_text(encoding="utf-8", errors="replace")
                    with st.expander("Browser and runtime environment details", expanded=False):
                        st.code(environment_text, language="json")
                    st.download_button(
                        "⬇️ Download environment.json",
                        data=environment_text,
                        file_name=f"{session_dir.name}_environment.json",
                        mime="application/json",
                        key="download_debug_environment_" + session_dir.name,
                    )
                except OSError as exc:
                    st.warning(f"Could not read environment details: {type(exc).__name__}: {exc}")

            try:
                import io
                import zipfile
                bundle = io.BytesIO()
                with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                    for item in sorted(session_dir.iterdir()):
                        if item.is_file():
                            try:
                                item.resolve().relative_to(debug_root)
                                archive.write(item, arcname=item.name)
                            except (ValueError, OSError):
                                continue
                st.download_button(
                    "⬇️ Download complete debug session (ZIP)",
                    data=bundle.getvalue(),
                    file_name=f"{session_dir.name}_debug.zip",
                    mime="application/zip",
                    key="download_debug_bundle_" + session_dir.name,
                )
            except Exception as exc:
                st.warning(f"Could not prepare session ZIP: {type(exc).__name__}: {exc}")

            st.divider()
            st.markdown("### Delete selected debug session")
            st.caption("This permanently deletes all screenshots and logs inside the selected session folder.")
            confirm_session = st.checkbox(
                f"Confirm deletion of {session_dir.name}",
                key="ct_confirm_delete_session_" + session_dir.name,
            )
            if st.button(
                "🗑️ Delete entire selected session",
                key="ct_delete_debug_session_" + session_dir.name,
                type="secondary",
                disabled=not confirm_session,
            ):
                try:
                    session_dir.resolve().relative_to(debug_root)
                    shutil.rmtree(session_dir)
                    st.success("Selected debug session deleted.")
                    st.rerun()
                except (OSError, ValueError) as exc:
                    st.error(f"Could not delete session: {type(exc).__name__}: {exc}")

    if st.button("🔄 Refresh debug sessions", key="refresh_debug_viewer"):
        st.rerun()
