import hmac
from fastapi import HTTPException, Header, Request
from app.config import ADMIN_TOKEN, UPSTREAM_TOKEN
from app.db import pool
from app.auth.sessions import session_user

def admin(authorization: str = Header(None), x_admin: str = Header(None)):
    tok = x_admin or (authorization or "").removeprefix("Bearer ")
    if not hmac.compare_digest(tok or "", ADMIN_TOKEN): raise HTTPException(401, "admin token required")
def upstream(x_upstream_token: str = Header(None)):
    if not hmac.compare_digest(x_upstream_token or "", UPSTREAM_TOKEN): raise HTTPException(401, "upstream token required")
def client_auth(key: str = None, x_api_key: str = Header(None)):
    with pool.connection() as c:
        cl = c.execute("select * from clients where api_key=%s and active", (x_api_key or key,)).fetchone()
    if not cl: raise HTTPException(401, "bad api key")
    return cl
def caller_ip(request: Request):
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return fwd or (request.client.host if request.client else None)
def ui_auth(request: Request):
    """Admin web session (cookie). 401 JSON so the Vue app can send the user to the login page."""
    u = session_user(request)
    if not u or u["role"] != "admin": raise HTTPException(401, "login required")
    request.state.user = u
    return u
def client_session(request: Request):
    u = session_user(request)
    if not u or u["role"] != "client": raise HTTPException(401, "login required")
    return u
