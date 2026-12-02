"""Login, logout and captcha."""
import os
import secrets
import hmac
import time
from fastapi import APIRouter, HTTPException, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from app.config import SESSION_MAX_AGE
from app.db import pool
from app.auth.passwords import verify_password
from app.auth.sessions import make_session
from app.auth.state import CAPTCHAS, LOGIN_FAILURES, LOGIN_LOCK
from app.auth.deps import caller_ip
from app.ui.theme import CSS, brand_icon, hero_art

router = APIRouter()

@router.get("/captcha/{nonce}.svg")
def captcha_svg(nonce: str):
    item=CAPTCHAS.get(nonce)
    if not item or item[1]<time.time(): raise HTTPException(404,"captcha expired")
    # The numeric answer is server state only, not embedded in the HTML source or image metadata.
    code=item[0]
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="170" height="54" viewBox="0 0 170 54"><rect width="170" height="54" rx="10" fill="#111d31"/><path d="M8 40L160 12M5 12L162 42" stroke="#42516d" stroke-width="2"/><text x="85" y="36" text-anchor="middle" font-size="25" font-family="monospace" letter-spacing="5" fill="#8eeaff">{code}</text></svg>'
    return HTMLResponse(svg,media_type="image/svg+xml",headers={"Cache-Control":"no-store"})
@router.get("/login", response_class=HTMLResponse)
def login(request: Request):
    ip=caller_ip(request) or 'unknown'; now=time.time()
    with LOGIN_LOCK:
        failed=[t for t in LOGIN_FAILURES.get(ip,[]) if now-t<900];LOGIN_FAILURES[ip]=failed
        if len(failed)>=5: wait=max(1,int(900-(now-failed[0])))
        else: wait=0
    if wait: return HTMLResponse(f"<style>{CSS}</style><main><h2>Sign in temporarily locked</h2><p>Try again in {wait//60+1} minutes.</p></main>",status_code=429)
    nonce=secrets.token_urlsafe(18); code=os.environ.get("TEST_CAPTCHA_CODE") if os.environ.get("E2E_TEST_MODE")=="1" else f"{secrets.randbelow(1000000):06d}"
    if not code: code=f"{secrets.randbelow(1000000):06d}"
    CAPTCHAS[nonce]=(code,now+300,ip)
    return HTMLResponse(f"""<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Sign in · Ghost SMS</title><style>{CSS}.login-shell{{min-height:100vh;display:grid;grid-template-columns:1.1fr .9fr;align-items:center;gap:60px;max-width:1250px;margin:auto;padding:42px}}.login-copy h1{{font-size:clamp(38px,5vw,62px);line-height:1.03;letter-spacing:-.06em;margin:17px 0}}.login-copy p{{font-size:16px;color:#aab8cd;max-width:540px}}.login-card{{padding:30px;background:linear-gradient(145deg,rgba(24,37,59,.96),rgba(11,18,32,.96));border:1px solid rgba(148,163,184,.18);border-radius:22px;box-shadow:0 25px 80px rgba(2,6,23,.35)}}.login-card h2{{margin:0 0 6px}}.login-card p{{color:#91a1ba;margin:0 0 22px}}.login-card form{{display:grid;margin:0}}.login-card input{{width:100%;padding:13px;margin:9px 0 14px}}.login-card button{{padding:13px}}.captcha{{margin:4px 0 8px}}@media(max-width:850px){{.login-shell{{grid-template-columns:1fr;max-width:540px;padding:26px}}.login-visual{{width:220px;margin:8px auto}}}}</style><main class=login-shell><section class=login-copy><b>{brand_icon()} Ghost SMS</b><p class=eyebrow>Messaging infrastructure · live</p><h1>Messages in motion.<br><span style='background:linear-gradient(90deg,#67e8f9,#a78bfa);background-clip:text;color:transparent'>Control in your hands.</span></h1><p>Sign in to your secure routing workspace. Track suppliers, clients and message economics from one clear view.</p>{hero_art()}<p>Private operations workspace · Ghost SMS</p></section><section class=login-card><h2>Welcome back</h2><p>Sign in with your account to continue.</p><form method=post action=/login><input type=hidden name=nonce value="{nonce}"><label for=username>Username</label><input id=username name=username autocomplete=username required><label for=password>Password</label><input id=password type=password name=password autocomplete=current-password required><label>Numeric captcha</label><div class=captcha><img src="/captcha/{nonce}.svg" width="170" height="54" alt="Enter the numeric challenge shown"></div><input name=captcha placeholder="Enter the 6-digit number" inputmode=numeric pattern="[0-9]{{6}}" required><button type=submit>Sign in →</button></form><p>Protected admin and client access</p></section></main>""")
@router.post("/login")
def login_post(request: Request, username: str = Form(...), password: str = Form(...), captcha: str = Form(...), nonce: str = Form(...)):
    ip=caller_ip(request) or 'unknown'; now=time.time()
    with LOGIN_LOCK:
        failed=[t for t in LOGIN_FAILURES.get(ip,[]) if now-t<900]
        if len(failed)>=5: raise HTTPException(429,"too many attempts; try again later")
    challenge=CAPTCHAS.pop(nonce,None)
    with pool.connection() as c: user=c.execute("select * from app_users where username=%s and active",(username,)).fetchone()
    if user:
        for key,val in user.items():
            if isinstance(val,bytes): user[key]=val.decode('utf-8',errors='replace')
    valid_captcha=bool(challenge and challenge[1]>now and challenge[2]==ip and hmac.compare_digest(challenge[0],captcha))
    valid_password=bool(user and verify_password(password,user['password_hash']))
    if not valid_captcha or not valid_password:
        with LOGIN_LOCK: LOGIN_FAILURES.setdefault(ip,[]).append(now)
        raise HTTPException(401,"invalid username, password, or captcha")
    with LOGIN_LOCK: LOGIN_FAILURES.pop(ip,None)
    r=RedirectResponse("/" if user['role']=='admin' else "/client",303);r.set_cookie("ghost_session",make_session(user['id']),httponly=True,samesite="strict",secure=request.url.scheme=="https",max_age=SESSION_MAX_AGE);return r
@router.post("/logout")
def logout():
    r=RedirectResponse('/login',303);r.delete_cookie('ghost_session');return r
