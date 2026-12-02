"""Login, logout, captcha, current user."""
import os
import secrets
import hmac
import time
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from app.config import SESSION_MAX_AGE
from app.db import pool
from app.auth.passwords import verify_password
from app.auth.sessions import make_session, session_user
from app.auth.state import CAPTCHAS, LOGIN_FAILURES, LOGIN_LOCK
from app.auth.deps import caller_ip

router = APIRouter()

class Login(BaseModel):
    username: str
    password: str
    captcha: str
    nonce: str

@router.get("/captcha/{nonce}.svg")
def captcha_svg(nonce: str):
    item = CAPTCHAS.get(nonce)
    if not item or item[1] < time.time(): raise HTTPException(404, "captcha expired")
    code = item[0]  # the answer lives only in server state and in this image
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="170" height="54" viewBox="0 0 170 54"><rect width="170" height="54" rx="10" fill="#111d31"/><path d="M8 40L160 12M5 12L162 42" stroke="#42516d" stroke-width="2"/><text x="85" y="36" text-anchor="middle" font-size="25" font-family="monospace" letter-spacing="5" fill="#8eeaff">{code}</text></svg>'
    return HTMLResponse(svg, media_type="image/svg+xml", headers={"Cache-Control": "no-store"})

@router.get("/api/auth/captcha")
def new_captcha(request: Request):
    ip = caller_ip(request) or "unknown"; now = time.time()
    with LOGIN_LOCK:
        failed = [t for t in LOGIN_FAILURES.get(ip, []) if now - t < 900]; LOGIN_FAILURES[ip] = failed
        wait = max(1, int(900 - (now - failed[0]))) if len(failed) >= 5 else 0
    if wait: raise HTTPException(429, f"Sign in temporarily locked. Try again in {wait // 60 + 1} minutes.")
    nonce = secrets.token_urlsafe(18)
    code = os.environ.get("TEST_CAPTCHA_CODE") if os.environ.get("E2E_TEST_MODE") == "1" else None
    code = code or f"{secrets.randbelow(1000000):06d}"
    CAPTCHAS[nonce] = (code, now + 300, ip)
    for k in [k for k, v in CAPTCHAS.items() if v[1] < now]: CAPTCHAS.pop(k, None)
    return {"nonce": nonce, "image": f"/captcha/{nonce}.svg"}

@router.post("/api/auth/login")
def login(body: Login, request: Request, response: Response):
    ip = caller_ip(request) or "unknown"; now = time.time()
    with LOGIN_LOCK:
        failed = [t for t in LOGIN_FAILURES.get(ip, []) if now - t < 900]
        if len(failed) >= 5: raise HTTPException(429, "too many attempts; try again later")
    challenge = CAPTCHAS.pop(body.nonce, None)
    with pool.connection() as c: user = c.execute("select * from app_users where username=%s and active", (body.username,)).fetchone()
    valid_captcha = bool(challenge and challenge[1] > now and challenge[2] == ip and hmac.compare_digest(challenge[0], body.captcha))
    valid_password = bool(user and verify_password(body.password, user["password_hash"]))
    if not valid_captcha or not valid_password:
        with LOGIN_LOCK: LOGIN_FAILURES.setdefault(ip, []).append(now)
        raise HTTPException(401, "invalid username, password, or captcha")
    with LOGIN_LOCK: LOGIN_FAILURES.pop(ip, None)
    response.set_cookie("ghost_session", make_session(user["id"]), httponly=True, samesite="strict", secure=request.url.scheme == "https", max_age=SESSION_MAX_AGE)
    return {"role": user["role"], "username": user["username"]}

@router.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie("ghost_session"); return {"ok": True}

@router.get("/api/auth/me")
def me(request: Request):
    u = session_user(request)
    if not u: raise HTTPException(401, "login required")
    name = None
    if u["role"] == "client":
        with pool.connection() as c: name = (c.execute("select name from clients where id=%s", (u["client_id"],)).fetchone() or {}).get("name")
    return {"username": u["username"], "role": u["role"], "client_name": name}
