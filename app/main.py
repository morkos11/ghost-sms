"""SMS routing & billing switch. FastAPI + PostgreSQL. HTTP API/admin UI + SMPP 3.4 server (bind, submit_sm, enquire_link)."""
import os, socket, secrets, socketserver, struct, threading, hmac, time, hashlib, base64
from html import escape
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Header, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel
from psycopg_pool import ConnectionPool
from psycopg.rows import dict_row

DSN = os.environ.get("DATABASE_URL", "postgresql://switch:switch@localhost:5432/switch")
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "change-me-admin")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
SESSION_SECRET = os.environ.get("SESSION_SECRET", ADMIN_TOKEN).encode()
CAPTCHAS = {}
LOGIN_FAILURES = {}
LOGIN_LOCK = threading.Lock()
SESSION_MAX_AGE = 12 * 60 * 60
UPSTREAM_TOKEN = os.environ.get("UPSTREAM_TOKEN", "change-me-upstream")
SMPP_PORT = int(os.environ.get("SMPP_PORT", 2775))
pool = ConnectionPool(DSN, min_size=2, max_size=20, kwargs={"row_factory": dict_row}, open=False)
app = FastAPI(title="Ghost SMS")

def init_db():
    with pool.connection() as c:
        c.execute(Path(__file__).with_name("schema.sql").read_text())
        c.execute("CREATE TABLE IF NOT EXISTS app_users(id BIGSERIAL PRIMARY KEY,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('admin','client')),client_id INT REFERENCES clients(id) ON DELETE CASCADE,active BOOLEAN NOT NULL DEFAULT true,created_at TIMESTAMPTZ NOT NULL DEFAULT now())")
        c.execute("CREATE INDEX IF NOT EXISTS app_users_client_idx ON app_users(client_id)")
        if not ADMIN_PASSWORD or ADMIN_PASSWORD in ("change-me-admin", "admin", "password"):
            raise RuntimeError("Set a unique ADMIN_PASSWORD in the environment before starting Ghost SMS")
        c.execute("INSERT INTO app_users(username,password_hash,role) VALUES(%s,%s,'admin') ON CONFLICT(username) DO UPDATE SET password_hash=excluded.password_hash,active=true", (ADMIN_USERNAME, hash_password(ADMIN_PASSWORD)))

def hash_password(password):
    salt=secrets.token_bytes(16); rounds=310000
    digest=hashlib.pbkdf2_hmac('sha256',password.encode(),salt,rounds)
    return f"pbkdf2_sha256${rounds}${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(digest).decode()}"
def verify_password(password, encoded):
    try:
        if isinstance(encoded,bytes): encoded=encoded.decode('ascii')
        alg,rounds,salt,digest=encoded.split('$'); candidate=hashlib.pbkdf2_hmac('sha256',password.encode(),base64.urlsafe_b64decode(salt),int(rounds))
        return alg=='pbkdf2_sha256' and hmac.compare_digest(candidate,base64.urlsafe_b64decode(digest))
    except Exception:return False
def make_session(uid):
    payload=f"{uid}.{int(time.time())}.{secrets.token_urlsafe(12)}"; sig=hmac.new(SESSION_SECRET,payload.encode(),hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}.{sig}".encode()).decode()
def session_user(request):
    try:
        raw=base64.urlsafe_b64decode(request.cookies.get('ghost_session','').encode()).decode(); uid,issued,nonce,sig=raw.split('.',3); payload=f"{uid}.{issued}.{nonce}"
        expect=hmac.new(SESSION_SECRET,payload.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig,expect) or time.time()-int(issued)>SESSION_MAX_AGE:return None
        with pool.connection() as c:
            row=c.execute("select * from app_users where id=%s and active",(int(uid),)).fetchone()
            if row:
                for key,val in row.items():
                    if isinstance(val,bytes): row[key]=val.decode('utf-8',errors='replace')
            return row
    except Exception:return None

# ---- core logic: each operation is one transaction, balance updates are atomic ----
def route_inbound(src, dst, body, via="http", source_ip=None):
    with pool.connection() as c:
        n = c.execute("select n.client_id,n.range_id,r.cost,r.max_per_cli_number,r.max_per_cli_range,cl.rate_in,cl.payout_rate,cl.active,cl.webhook from numbers n join ranges r on r.id=n.range_id left join clients cl on cl.id=n.client_id where n.msisdn=%s and r.active", (dst,)).fetchone()
        if not n:
            c.execute("insert into messages(direction,src,dst,body,status,via,source_ip) values('IN',%s,%s,%s,'NO_ROUTE',%s,%s)", (src,dst,body,via,source_ip)); return "NO_ROUTE"
        if not n["client_id"] or not n["active"]:
            c.execute("insert into messages(direction,src,dst,body,client_id,range_id,status,cost,via,source_ip) values('IN',%s,%s,%s,%s,%s,'UNASSIGNED',%s,%s,%s)", (src,dst,body,n["client_id"],n["range_id"],n["cost"],via,source_ip)); return "UNASSIGNED"
        over_limit=False
        if n["max_per_cli_number"] is not None or n["max_per_cli_range"] is not None:
            c.execute("select pg_advisory_xact_lock(hashtextextended(%s,0))",(f"sms-limit:{n['range_id']}:{src}",))
            counts=c.execute("select count(*) filter(where dst=%s) number_count,count(*) range_count from messages where direction='IN' and status in ('DELIVERED','DELIVERED_OVER_LIMIT') and range_id=%s and src=%s",(dst,n["range_id"],src)).fetchone()
            over_limit=((n["max_per_cli_number"] is not None and counts["number_count"]>=n["max_per_cli_number"]) or (n["max_per_cli_range"] is not None and counts["range_count"]>=n["max_per_cli_range"]))
        charge=0 if over_limit else n["rate_in"]; admin_revenue=n["rate_in"]; client_payout=0 if over_limit else n["payout_rate"]
        if not over_limit: c.execute("update clients set balance=balance-%s where id=%s",(n["rate_in"],n["client_id"]))
        status="DELIVERED_OVER_LIMIT" if over_limit else "DELIVERED"
        mid=c.execute("insert into messages(direction,src,dst,body,client_id,range_id,status,charge,admin_revenue,client_payout,cost,via,source_ip) values('IN',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id",(src,dst,body,n["client_id"],n["range_id"],status,charge,admin_revenue,client_payout,n["cost"],via,source_ip)).fetchone()["id"]
    dispatch(n["client_id"], n["webhook"].decode("utf-8",errors="replace") if isinstance(n["webhook"],bytes) else n["webhook"],mid,src,dst,body,status,charge,over_limit)
    return status

def send_outbound(client_id, src, dst, body, via="http", source_ip=None):
    with pool.connection() as c:
        r = c.execute("update clients set balance=balance-rate_out where id=%s and active and balance>=rate_out returning rate_out", (client_id,)).fetchone()
        st, ch = ("SENT", r["rate_out"]) if r else ("REJECTED_FUNDS", 0)
        c.execute("insert into messages(direction,src,dst,body,client_id,status,charge,admin_revenue,client_payout,via,source_ip) values('OUT',%s,%s,%s,%s,%s,%s,%s,0,%s,%s)", (src, dst, body, client_id, st, ch, ch, via, source_ip))
        return st

# ---- per-client delivery: live SMPP session push + HTTP webhook (with retry) ----
SESSIONS = {}  # client_id -> list of bound SMPP handlers
SLOCK = threading.Lock()
def dispatch(client_id, webhook, mid, src, dst, body, status="DELIVERED", charge=None, over_limit=False):
    with SLOCK: sess = list(SESSIONS.get(client_id, []))
    for h in sess:
        try: h.deliver(src, dst, body, over_limit=(status == "DELIVERED_OVER_LIMIT"))
        except OSError: pass
    if webhook: threading.Thread(target=post_webhook, args=(webhook, {"id": mid, "src": src, "dst": dst, "body": body, "status": status, "charge": charge, "over_limit": over_limit}), daemon=True).start()
def post_webhook(url, payload):
    import json, urllib.request
    if isinstance(url,bytes): url=url.decode("utf-8",errors="replace")
    for delay in (0, 2, 10, 30):
        time.sleep(delay)
        try:
            req = urllib.request.Request(url, json.dumps(payload, default=str).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                if r.status < 300: return
        except Exception as ex:
            continue

# ---- auth ----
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

# ---- JSON API ----
class Inbound(BaseModel): src: str; dst: str; body: str
class Outbound(BaseModel): src: str; dst: str; body: str
@app.get("/health")
def health():
    with pool.connection() as c: c.execute("select 1")
    return {"ok": True}
def caller_ip(request: Request):
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return fwd or (request.client.host if request.client else None)
@app.post("/api/inbound", dependencies=[Depends(upstream)])
def api_inbound(m: Inbound, request: Request): return {"status": route_inbound(m.src, m.dst, m.body, "http", caller_ip(request))}
@app.post("/api/send")
def api_send(m: Outbound, request: Request, cl=Depends(client_auth)): return {"status": send_outbound(cl["id"], m.src, m.dst, m.body, "http", caller_ip(request))}
@app.get("/api/messages")
def api_messages(since: int = 0, limit: int = 500, cl=Depends(client_auth)):
    with pool.connection() as c:
        return c.execute("select id,ts,direction,src,dst,body,status,charge,client_payout,(status='DELIVERED_OVER_LIMIT') over_limit from messages where client_id=%s and id>%s order by id limit %s", (cl["id"], since, min(limit, 1000))).fetchall()
@app.get("/api/numbers")
def api_numbers(cl=Depends(client_auth)):
    with pool.connection() as c: return [r["msisdn"] for r in c.execute("select msisdn from numbers where client_id=%s", (cl["id"],))]
@app.get("/api/stats", dependencies=[Depends(admin)])
def api_stats():
    with pool.connection() as c:
        return {"by_status": {e(r["status"]): r["n"] for r in c.execute("select status,count(*) n from messages group by 1")},
                "revenue": c.execute("select coalesce(sum(admin_revenue),0) v from messages").fetchone()["v"], "cost": c.execute("select coalesce(sum(cost),0) v from messages").fetchone()["v"], "profit": c.execute("select coalesce(sum(admin_revenue-cost),0) v from messages").fetchone()["v"]}

# ---- admin UI (login by admin token cookie) ----
CSS = """*{box-sizing:border-box}body{font:14px/1.55 Inter,system-ui,sans-serif;margin:0;min-height:100vh;background:radial-gradient(ellipse at 14% -8%,rgba(34,211,238,.13),transparent 33%),radial-gradient(ellipse at 92% 9%,rgba(139,92,246,.15),transparent 34%),#080d18;color:#e8edf8}nav{position:sticky;top:0;z-index:5;background:rgba(10,16,29,.9);border-bottom:1px solid rgba(148,163,184,.14);padding:13px clamp(18px,4vw,54px);display:flex;gap:8px;align-items:center;flex-wrap:wrap}nav b{display:flex;align-items:center;gap:10px;color:#f8fafc;font-size:18px;letter-spacing:-.04em;margin-right:auto}nav a{color:#9eacc3;text-decoration:none;padding:8px 11px;border-radius:10px}nav a:hover{color:#f8fafc;background:rgba(148,163,184,.12)}main{padding:34px clamp(18px,4vw,54px) 60px;max-width:1480px;margin:auto}h2{font-size:25px;letter-spacing:-.035em;margin:20px 0 16px;color:#f8fafc}.hero{display:flex;align-items:center;justify-content:space-between;gap:24px;padding:26px 30px;margin:0 0 25px;border:1px solid rgba(91,205,255,.22);border-radius:22px;background:linear-gradient(112deg,rgba(14,165,233,.18),rgba(79,70,229,.13) 58%,rgba(168,85,247,.12)),rgba(15,23,42,.65);box-shadow:0 20px 70px rgba(2,8,23,.25)}.hero h2{font-size:27px;margin:0 0 5px}.hero p{color:#aab8cd;margin:0;max-width:690px}.hero-art{width:210px;min-width:150px;filter:drop-shadow(0 12px 28px rgba(56,189,248,.24))}.eyebrow{font-size:11px;text-transform:uppercase;letter-spacing:.17em;color:#65e2ff;font-weight:750;margin:0 0 7px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:14px;margin-bottom:25px}.card{background:linear-gradient(145deg,rgba(24,37,59,.94),rgba(16,25,43,.92));border:1px solid rgba(148,163,184,.14);border-radius:16px;padding:18px 19px;box-shadow:0 12px 35px rgba(2,6,23,.18)}.card h3{margin:0;font-size:11px;color:#91a1ba;font-weight:650;text-transform:uppercase;letter-spacing:.09em}.card p{margin:9px 0 0;font-size:27px;line-height:1.1;font-weight:750;color:#76dcff}table{width:100%;border-collapse:separate;border-spacing:0;background:rgba(15,23,42,.82);border:1px solid rgba(148,163,184,.15);border-radius:15px;overflow:hidden;margin:12px 0 25px}th,td{padding:12px 14px;text-align:left;border-bottom:1px solid rgba(148,163,184,.1);vertical-align:top}th{background:#202d43;color:#91a1ba;font-size:10px;letter-spacing:.11em;text-transform:uppercase;white-space:nowrap}td{color:#dbe5f5}tr:last-child td{border-bottom:0}form{background:linear-gradient(145deg,rgba(24,37,59,.92),rgba(16,25,43,.86));border:1px solid rgba(148,163,184,.14);padding:16px;border-radius:15px;margin:12px 0 20px;display:flex;gap:9px;flex-wrap:wrap;align-items:center}input,select{background:#0b1220;border:1px solid #334155;color:#e2e8f0;padding:10px 12px;border-radius:9px;outline:none}button{background:linear-gradient(110deg,#06b6d4,#6366f1);border:0;color:#fff;padding:10px 15px;border-radius:9px;font-weight:700;cursor:pointer}.ok{display:inline-block;color:#71f0ba;background:rgba(16,185,129,.11);border:1px solid rgba(52,211,153,.24);padding:4px 8px;border-radius:999px;font-size:11px;font-weight:750}.warn{display:inline-block;color:#ffd27a;background:rgba(245,158,11,.12);border:1px solid rgba(251,191,36,.3);padding:4px 8px;border-radius:999px;font-size:11px;font-weight:750}.bad{display:inline-block;color:#ff8eaa;background:rgba(244,63,94,.12);border:1px solid rgba(251,113,133,.25);padding:4px 8px;border-radius:999px;font-size:11px;font-weight:750}code{background:#0b1220;color:#81e1ff;border:1px solid rgba(148,163,184,.14);padding:3px 7px;border-radius:7px}@media(max-width:850px){nav{gap:3px}nav a{padding:7px 8px;font-size:12px}.hero{padding:22px}.hero-art{width:135px}main{padding-top:22px}table{display:block;overflow-x:auto;white-space:nowrap}}@media(max-width:520px){nav b{width:100%;margin:0 0 4px}.hero-art{display:none}.hero{padding:20px}}"""
def ui_auth(request: Request):
    u=session_user(request)
    if not u or u['role']!='admin': raise HTTPException(303, headers={"Location": "/login"})
    request.state.user=u
def brand_icon():
    return '<svg viewBox="0 0 44 44" width="38" height="38" role="img" aria-label="Ghost SMS logo"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#22d3ee"/><stop offset="1" stop-color="#8b5cf6"/></linearGradient></defs><rect x="2" y="2" width="40" height="40" rx="13" fill="url(#g)"/><path d="M13 14.5A12 12 0 0 1 34 22v9l-3-2-3 2-3-2-3 2-3-2-3 2v-7.5a10 10 0 0 1 10-10" fill="none" stroke="white" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/><path d="M19 22h.1M26 22h.1" stroke="white" stroke-width="3.3" stroke-linecap="round"/></svg>'
def hero_art():
    return '<svg class="hero-art" viewBox="0 0 240 150" role="img" aria-label="Ghost SMS routing illustration"><defs><linearGradient id="art" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#22d3ee"/><stop offset="1" stop-color="#8b5cf6"/></linearGradient></defs><circle cx="174" cy="74" r="59" fill="rgba(99,102,241,.13)"/><path d="M96 34h94a18 18 0 0 1 18 18v42a18 18 0 0 1-18 18h-41l-22 17v-17H96a18 18 0 0 1-18-18V52a18 18 0 0 1 18-18" fill="url(#art)"/><path d="M102 60h75M102 76h54M102 92h40" stroke="white" stroke-width="7" stroke-linecap="round"/><circle cx="59" cy="89" r="27" fill="#111d31" stroke="#5ee6ff" stroke-width="2"/><path d="M47 82a14 14 0 0 1 25 8v11l-4-2-4 2-4-2-4 2-4-2v-8a12 12 0 0 1 12-12" fill="none" stroke="#a5f3fc" stroke-width="2.4" stroke-linecap="round"/></svg>'
def page(body):
    nav = "".join(f'<a href="{u}">{t}</a>' for u, t in [("/", "Dashboard"), ("/clients", "Clients"), ("/live", "Live traffic"), ("/failed", "Failed SMS"), ("/suppliers", "Suppliers"), ("/ranges", "Ranges"), ("/numbers", "Numbers"), ("/messages", "Messages"), ("/settlements", "Settlements"), ("/simulate", "Simulator"), ("/docs", "API docs")])
    return HTMLResponse(f"<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Ghost SMS</title><style>{CSS}</style></head><body><nav><b>{brand_icon()} Ghost SMS</b>{nav}</nav><main>{body}</main></body></html>")
def tbl(head, rows): return "<table><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>"
e = lambda x: escape(x.decode("utf-8",errors="replace") if isinstance(x,bytes) else str(x))
def st(s):
    v=s.decode("utf-8",errors="replace") if isinstance(s,bytes) else str(s)
    cls="warn" if v=="DELIVERED_OVER_LIMIT" else "ok" if v in ("DELIVERED","SENT") else "bad"
    label="OVER LIMIT · CLIENT $0" if v=="DELIVERED_OVER_LIMIT" else e(v)
    return f'<span class="{cls}">{label}</span>'
@app.get("/captcha/{nonce}.svg")
def captcha_svg(nonce: str):
    item=CAPTCHAS.get(nonce)
    if not item or item[1]<time.time(): raise HTTPException(404,"captcha expired")
    # The numeric answer is server state only, not embedded in the HTML source or image metadata.
    code=item[0]
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="170" height="54" viewBox="0 0 170 54"><rect width="170" height="54" rx="10" fill="#111d31"/><path d="M8 40L160 12M5 12L162 42" stroke="#42516d" stroke-width="2"/><text x="85" y="36" text-anchor="middle" font-size="25" font-family="monospace" letter-spacing="5" fill="#8eeaff">{code}</text></svg>'
    return HTMLResponse(svg,media_type="image/svg+xml",headers={"Cache-Control":"no-store"})
@app.get("/login", response_class=HTMLResponse)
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
@app.post("/login")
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
@app.post("/logout")
def logout():
    r=RedirectResponse('/login',303);r.delete_cookie('ghost_session');return r
@app.get("/client",response_class=HTMLResponse)
def client_home(request: Request):
    u=session_user(request)
    if not u or u['role']!='client':return RedirectResponse('/login',303)
    with pool.connection() as c:
        cl=c.execute("select id,name from clients where id=%s",(u['client_id'],)).fetchone()
        rows=c.execute("select ts,direction,src,dst,body,status,charge,client_payout from messages where client_id=%s order by id desc limit 100",(u['client_id'],)).fetchall()
    body=f"<h2>Client messages · {e(cl['name'])}</h2>"+tbl(["Time","Direction","From","To","Message","Status","Client charge","Earnings"],[(m['ts'].strftime('%Y-%m-%d %H:%M'),e(m['direction']),e(m['src']),e(m['dst']),e(m['body']),st(m['status']),f"${m['charge']:.4f}",f"${m['client_payout']:.4f}") for m in rows])
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><style>{CSS}</style><nav><b>{brand_icon()} Ghost SMS</b><form method=post action=/logout style='margin:0;padding:0;border:0;background:none'><button>Sign out</button></form></nav><main>{body}</main>")
@app.get("/", dependencies=[Depends(ui_auth)])
def dash():
    with pool.connection() as c:
        q = lambda s: c.execute(s).fetchone()["v"] or 0
        cards = [("Messages", q("select count(*) v from messages")), ("Last hour", q("select count(*) v from messages where ts>now()-interval '1 hour'")), ("Inbound", q("select count(*) v from messages where direction='IN'")), ("Outbound", q("select count(*) v from messages where direction='OUT'")), ("Admin revenue", f"${q('select sum(admin_revenue) v from messages'):.3f}"), ("Supplier cost", f"${q('select sum(cost) v from messages'):.3f}"), ("Numbers", q("select count(*) v from numbers")), ("Clients", q("select count(*) v from clients"))]
        rows = c.execute("select m.*,cl.name client_name,s.name supplier_name from messages m left join clients cl on cl.id=m.client_id left join suppliers s on s.name=m.via order by m.id desc limit 10").fetchall()
    hero='<section class=hero><div><p class=eyebrow>Operations overview</p><h2>Messaging, in focus.</h2><p>Live routing performance, client delivery and revenue at a glance.</p></div>'+hero_art()+'</section>'
    return page(hero+"<div class=cards>" + "".join(f"<div class=card><h3>{a}</h3><p>{e(b)}</p></div>" for a, b in cards) + "</div><h2>Live traffic</h2>" + tbl(["Time", "Dir", "Client", "Supplier / Via", "From", "To", "Body", "Status", "Admin revenue", "Client payout"], [(m["ts"].strftime("%H:%M:%S"), e(m["direction"]), e(m["client_name"] or "Unassigned"), e(m["supplier_name"] or m["via"] or "-"), e(m["src"]), e(m["dst"]), e(m["body"][:60]), st(m["status"]), f"${m['admin_revenue']:.4f}", f"${m['client_payout']:.4f}") for m in rows]) + "<script>setTimeout(()=>location.reload(),5000)</script>")
@app.get("/clients", dependencies=[Depends(ui_auth)])
def clients():
    with pool.connection() as c: rows = c.execute("select cl.*,(select count(*) from numbers where client_id=cl.id) n from clients cl order by id").fetchall()
    f = "<form method=post action=/clients><input name=name placeholder=Name required><input name=system_id placeholder='SMPP system_id' required><input name=password placeholder='SMPP password' required><input name=login_username placeholder='Client login username' required><input name=login_password type=password placeholder='Client login password' required><input name=balance value=10 size=6><input name=rate_in value=0.01 size=6><input name=rate_out value=0.02 size=6><input name=payout_rate value=0.003 size=7 placeholder='Payout/SMS'><select name=payout_period><option>daily</option><option selected>weekly</option><option>monthly</option></select><button>Add client</button></form>"
    return page("<h2>Clients</h2>" + f + tbl(["ID", "Name", "SMPP user", "API key", "Balance", "Rate in/out", "Payout rate / period", "Numbers", "Failed SMS view", "Top up"], [(r["id"], e(r["name"]), e(r["system_id"]), f"<code>{e(r['api_key'])}</code>", f"${r['balance']:.3f}", f"{r['rate_in']}/{r['rate_out']}", f"${r['payout_rate']:.4f} / {e(r['payout_period'])}", r["n"], f"<form style='padding:0;margin:0' method=post action=/failed-access><input type=hidden name=id value={r['id']}><button style='background:{'#16a34a' if r['can_view_failed'] else '#475569'}'>{'ON' if r['can_view_failed'] else 'OFF'}</button></form>", f"<form style='padding:0;margin:0' method=post action=/topup><input type=hidden name=id value={r['id']}><input name=amount value=10 size=4><button>+</button></form>") for r in rows]))
@app.post("/clients", dependencies=[Depends(ui_auth)])
def clients_add(name: str = Form(...), system_id: str = Form(...), password: str = Form(...), login_username: str = Form(...), login_password: str = Form(...), balance: float = Form(0), rate_in: float = Form(0.01), rate_out: float = Form(0.02), payout_rate: float = Form(0.003), payout_period: str = Form("weekly")):
    if payout_period not in ("daily", "weekly", "monthly"): raise HTTPException(400,"invalid payout period")
    if len(login_password)<12: raise HTTPException(400,"client login password must be at least 12 characters")
    with pool.connection() as c:
        try:
            with c.transaction():
                row=c.execute("insert into clients(name,system_id,password,api_key,balance,rate_in,rate_out,payout_rate,payout_period) values(%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id", (name, system_id, password, secrets.token_hex(32), balance, rate_in, rate_out,payout_rate,payout_period)).fetchone()
                c.execute("insert into app_users(username,password_hash,role,client_id) values(%s,%s,'client',%s)",(login_username,hash_password(login_password),row['id']))
        except Exception as ex:
            raise HTTPException(400,"client account could not be created; check unique system ID and login username") from ex
    return RedirectResponse("/clients", 303)
@app.post("/failed-access", dependencies=[Depends(ui_auth)])
def failed_access(id: int = Form(...)):
    with pool.connection() as c: c.execute("update clients set can_view_failed = not can_view_failed where id=%s", (id,))
    return RedirectResponse("/clients", 303)
@app.post("/topup", dependencies=[Depends(ui_auth)])
def topup(id: int = Form(...), amount: float = Form(...)):
    with pool.connection() as c: c.execute("update clients set balance=balance+%s where id=%s", (amount, id))
    return RedirectResponse("/clients", 303)
@app.get("/ranges", dependencies=[Depends(ui_auth)])
def ranges():
    with pool.connection() as c: rows = c.execute("select r.*,(select count(*) from numbers where range_id=r.id) n from ranges r order by id").fetchall()
    f = "<form method=post action=/ranges><input name=name placeholder='Range name' required><input name=country size=3 placeholder=CC><input name=prefix placeholder='Prefix' required><input name=count value=10 size=5><input name=cost value=0.005 size=6><input name=max_per_cli_number placeholder='Per-CLI/number cap' size=17><input name=max_per_cli_range placeholder='Per-CLI/range cap' size=17><button>Add range + generate numbers</button></form>"
    return page("<h2>Ranges</h2>" + f + tbl(["ID", "Name", "Country", "Prefix", "Cost/SMS", "Per-CLI/number cap", "Per-CLI/range cap", "Numbers"], [(r["id"], e(r["name"]), e(r["country"] or "-"), e(r["prefix"]), r["cost"], r["max_per_cli_number"] or "No limit", r["max_per_cli_range"] or "No limit", r["n"]) for r in rows]))
@app.post("/ranges", dependencies=[Depends(ui_auth)])
def ranges_add(name: str = Form(...), prefix: str = Form(...), country: str = Form(""), count: int = Form(0), cost: float = Form(0.005), max_per_cli_number: int | None = Form(None), max_per_cli_range: int | None = Form(None)):
    with pool.connection() as c:
        rid = c.execute("insert into ranges(name,country,prefix,cost,max_per_cli_number,max_per_cli_range) values(%s,%s,%s,%s,%s,%s) returning id", (name, country, prefix, cost,max_per_cli_number,max_per_cli_range)).fetchone()["id"]
        for i in range(min(count, 10000)): c.execute("insert into numbers(msisdn,range_id) values(%s,%s) on conflict do nothing", (f"{prefix}{1000+i}", rid))
    return RedirectResponse("/ranges", 303)
@app.get("/numbers", dependencies=[Depends(ui_auth)])
def numbers():
    with pool.connection() as c:
        rows = c.execute("select n.msisdn,r.name rn,cl.name cn from numbers n left join ranges r on r.id=n.range_id left join clients cl on cl.id=n.client_id order by n.id limit 1000").fetchall()
        opts = "<option value=''>(unassign)</option>" + "".join(f"<option value={x['id']}>{e(x['name'])}</option>" for x in c.execute("select id,name from clients"))
    return page("<h2>Numbers</h2><form method=post action=/assign><input name=range_id placeholder='Range ID' size=6><select name=client_id>" + opts + "</select><button>Route whole range to client</button></form>" + tbl(["Number", "Range", "Routed to"], [(r["msisdn"], e(r["rn"]), e(r["cn"] or "-")) for r in rows]))
@app.post("/assign", dependencies=[Depends(ui_auth)])
def assign(range_id: int = Form(...), client_id: str = Form("")):
    with pool.connection() as c: c.execute("update numbers set client_id=%s where range_id=%s", (int(client_id) if client_id else None, range_id))
    return RedirectResponse("/numbers", 303)
@app.get("/messages", dependencies=[Depends(ui_auth)])
def messages():
    with pool.connection() as c: rows = c.execute("select m.*,cl.name client_name,s.name supplier_name from messages m left join clients cl on cl.id=m.client_id left join suppliers s on s.name=m.via order by m.id desc limit 200").fetchall()
    return page("<h2>Message log</h2>" + tbl(["Time", "Dir", "Client", "Supplier / Via", "From", "To", "Body", "Status", "Admin revenue", "Client payout"], [(m["ts"].strftime("%H:%M:%S"), e(m["direction"]), e(m["client_name"] or "Unassigned"), e(m["supplier_name"] or m["via"] or "-"), e(m["src"]), e(m["dst"]), e(m["body"][:80]), st(m["status"]), f"${m['admin_revenue']:.4f}", f"${m['client_payout']:.4f}") for m in rows]))
@app.get("/simulate", dependencies=[Depends(ui_auth)])
def sim():
    with pool.connection() as c: nums = "".join(f"<option>{r['msisdn']}</option>" for r in c.execute("select msisdn from numbers limit 500"))
    return page(f"<h2>Inbound simulator</h2><form method=post action=/simulate><input name=src value=Sender><select name=dst>{nums}</select><input name=body value='Test message 123456' size=30><button>Send inbound</button></form>")
@app.post("/simulate", dependencies=[Depends(ui_auth)])
def sim_post(request: Request, src: str = Form(...), dst: str = Form(...), body: str = Form(...)):
    route_inbound(src, dst, body, "simulator", caller_ip(request)); return RedirectResponse("/messages", 303)

@app.get("/ui/feed", dependencies=[Depends(ui_auth)])
def feed(since: int = 0):
    with pool.connection() as c:
        rows = c.execute("select m.id,m.ts,m.direction,m.src,m.dst,left(m.body,80) body,m.status,m.via,coalesce(cl.name,'Unassigned') client_name,coalesce(s.name,m.via,'-') supplier_name,m.admin_revenue,m.client_payout from messages m left join clients cl on cl.id=m.client_id left join suppliers s on s.name=m.via where m.id>%s order by m.id desc limit 100", (since,)).fetchall()
        tot = c.execute("select count(*) filter (where ts>now()-interval '60 seconds') last60, count(*) filter (where ts>now()-interval '5 seconds') last5, count(*) total from messages").fetchone()
    return {"rows": [{**r, "ts": r["ts"].strftime("%H:%M:%S"), "direction":e(r["direction"]), "status":e(r["status"]), "client_name":e(r["client_name"]), "supplier_name":e(r["supplier_name"])} for r in rows], "last60": tot["last60"], "last5": tot["last5"], "total": tot["total"]}
@app.get("/live", dependencies=[Depends(ui_auth)])
def live():
    return page("""<section class=hero><div><p class=eyebrow>Streaming message feed</p><h2>Live traffic</h2><p>Every message mapped to its client and supplier source.</p></div>"""+hero_art()+"""</section><div class=cards><div class=card><h3>Total</h3><p id=t>0</p></div><div class=card><h3>Last 60s</h3><p id=m>0</p></div><div class=card><h3>Msgs/sec (5s avg)</h3><p id=r>0</p></div></div>
<table><thead><tr><th>Time</th><th>Dir</th><th>Client</th><th>Supplier / Via</th><th>From</th><th>To</th><th>Body</th><th>Status</th><th>Admin revenue</th><th>Client payout</th></tr></thead><tbody id=b></tbody></table>
<script>let last=0;const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
(async()=>{const d=await(await fetch('/ui/feed?since=0')).json();document.getElementById('t').textContent=d.total;document.getElementById('m').textContent=d.last60;document.getElementById('r').textContent=(d.last5/5).toFixed(1);const b=document.getElementById('b');for(const m of d.rows.reverse()){last=Math.max(last,m.id);const tr=document.createElement('tr');const badge=m.status=='DELIVERED_OVER_LIMIT'?'<span class="warn">OVER LIMIT · CLIENT $0</span>':`<span class="${m.status=='DELIVERED'||m.status=='SENT'?'ok':'bad'}">${esc(m.status)}</span>`;tr.innerHTML=`<td>${esc(m.ts)}</td><td>${esc(m.direction)}</td><td>${esc(m.client_name)}</td><td>${esc(m.supplier_name)}</td><td>${esc(m.src)}</td><td>${esc(m.dst)}</td><td>${esc(m.body)}</td><td>${badge}</td><td>$${Number(m.admin_revenue).toFixed(4)}</td><td>$${Number(m.client_payout).toFixed(4)}</td>`;b.prepend(tr)}})();
async function tick(){try{const d=await (await fetch('/ui/feed?since='+last)).json();document.getElementById('t').textContent=d.total;document.getElementById('m').textContent=d.last60;document.getElementById('r').textContent=(d.last5/5).toFixed(1);const b=document.getElementById('b');for(const m of d.rows.reverse()){last=Math.max(last,m.id);const tr=document.createElement('tr');const badge=m.status=='DELIVERED_OVER_LIMIT'?'<span class="warn">OVER LIMIT · CLIENT $0</span>':`<span class="${m.status=='DELIVERED'||m.status=='SENT'?'ok':'bad'}">${esc(m.status)}</span>`;tr.innerHTML=`<td>${esc(m.ts)}</td><td>${esc(m.direction)}</td><td>${esc(m.client_name)}</td><td>${esc(m.supplier_name)}</td><td>${esc(m.src)}</td><td>${esc(m.dst)}</td><td>${esc(m.body)}</td><td>${badge}</td><td>$${Number(m.admin_revenue).toFixed(4)}</td><td>$${Number(m.client_payout).toFixed(4)}</td>`;b.prepend(tr);}while(b.rows.length>200)b.deleteRow(-1);document.getElementById('dot')?.style.setProperty('color','#4ade80')}catch(e){}}tick();setInterval(tick,1000)</script>""")
FAILED = ("NO_ROUTE", "UNASSIGNED")
@app.get("/failed", dependencies=[Depends(ui_auth)])
def failed():
    """Admin only. Messages that reached the switch but whose number is not added (NO_ROUTE) or not routed to a client (UNASSIGNED)."""
    with pool.connection() as c:
        rows = c.execute("select m.*,cl.name client_name from messages m left join clients cl on cl.id=m.client_id where m.status=any(%s) order by m.id desc limit 300", (list(FAILED),)).fetchall()
        top = c.execute("select dst, status, count(*) n, max(ts) last, (array_agg(via order by ts desc))[1] via, (array_agg(source_ip order by ts desc))[1] ip from messages where status=any(%s) group by dst, status order by n desc limit 20", (list(FAILED),)).fetchall()
    why = {"NO_ROUTE": "number not added on the switch", "UNASSIGNED": "number exists but is not routed to an active client", b"NO_ROUTE": "number not added on the switch", b"UNASSIGNED": "number exists but is not routed to an active client"}
    return page("<h2>Failed SMS <small style='color:#94a3b8;font-size:13px'>admin only</small></h2><p>Messages that reached the switch but could not be delivered to any client, with the supplier channel and the IP the provider sent them from.</p><h3>Most hit numbers</h3>" + tbl(["Number", "Reason", "Count", "Last seen", "Source", "Sender IP"], [(e(r["dst"]), why[r["status"]], r["n"], r["last"].strftime("%Y-%m-%d %H:%M:%S"), e(r["via"] or "-"), e(r["ip"] or "-")) for r in top]) + "<h3>Latest</h3>" + tbl(["Time", "Client", "From", "To", "Message", "Reason", "Source", "Sender IP"], [(m["ts"].strftime("%H:%M:%S"), e(m["client_name"] or "Unassigned"), e(m["src"]), e(m["dst"]), e(m["body"]), st(m["status"]), e(m["via"] or "-"), e(m["source_ip"] or "-")) for m in rows]))
@app.get("/api/my-failed")
def my_failed(limit: int = 200, cl=Depends(client_auth)):
    """Agent-role users with the admin-enabled flag see only failed SMS to numbers inside ranges where they hold numbers."""
    if not cl["can_view_failed"]: raise HTTPException(403, "Failed SMS view not enabled for this account")
    with pool.connection() as c:
        return c.execute("select m.id,m.ts,m.src,m.dst,m.body,m.status,m.via from messages m where m.status=any(%s) and exists (select 1 from ranges r join numbers n on n.range_id=r.id where n.client_id=%s and m.dst like r.prefix||'%%') order by m.id desc limit %s", (list(FAILED), cl["id"], min(limit, 1000))).fetchall()
@app.get("/api/failed", dependencies=[Depends(admin)])
def api_failed(limit: int = 200):
    with pool.connection() as c: return c.execute("select id,ts,src,dst,body,status,via,source_ip from messages where status=any(%s) order by id desc limit %s", (list(FAILED), min(limit, 1000))).fetchall()
# Settlement rules follow the source panel: explicit date-range accrual less prior settlement records for that same range.
from datetime import date, timedelta
from decimal import Decimal
from calendar import monthrange
from fastapi import Query

def settlement_window(period: str, today: date | None = None):
    today=today or date.today()
    if period=="daily": return today,today
    if period=="monthly": return today.replace(day=1),today
    if period=="weekly":
        # Friday-to-Friday reporting, with the current Friday as the range end.
        days_since_friday=(today.weekday()-4)%7
        start=today-timedelta(days=days_since_friday)
        return start,start+timedelta(days=7)
    raise HTTPException(400,"period must be daily, weekly, or monthly")
@app.get("/api/settlements/preview",dependencies=[Depends(admin)])
def settlement_preview(client_id: int, period: str="weekly", from_date: date|None=None, to_date: date|None=None):
    default_from,default_to=settlement_window(period)
    start=from_date or default_from; end=to_date or default_to
    if start>end: raise HTTPException(400,"from_date must not be after to_date")
    with pool.connection() as c:
        cl=c.execute("select id,name,payout_rate,payout_period from clients where id=%s",(client_id,)).fetchone()
        if not cl: raise HTTPException(404,"client not found")
        accrued=c.execute("select count(*) sms_count,coalesce(sum(client_payout),0) earnings,coalesce(sum(admin_revenue-cost),0) admin_profit from messages where client_id=%s and direction='IN' and status in ('DELIVERED','DELIVERED_OVER_LIMIT') and ts::date >= %s and ts::date < %s",(client_id,start,end if period=="weekly" else end+timedelta(days=1))).fetchone()
        settled=c.execute("select coalesce(sum(amount),0) paid from settlements where client_id=%s and from_date=%s and to_date=%s and status='paid'",(client_id,start,end)).fetchone()["paid"]
    unpaid=max(Decimal(accrued["earnings"])-Decimal(settled),Decimal(0))
    return {"client_id":client_id,"client":cl["name"],"period":period,"from_date":str(start),"to_date":str(end),"sms_count":accrued["sms_count"],"earnings":float(accrued["earnings"]),"settled":float(settled),"unpaid":float(unpaid),"admin_profit":float(accrued["admin_profit"])}
@app.get("/api/settlements",dependencies=[Depends(admin)])
def settlement_history(client_id: int):
    with pool.connection() as c: return c.execute("select id,client_id,from_date,to_date,amount,currency,status,admin_id,created_at from settlements where client_id=%s order by created_at desc,id desc",(client_id,)).fetchall()
@app.post("/api/settlements",dependencies=[Depends(admin)])
def mark_settled(client_id: int,period: str="weekly",from_date: date|None=None,to_date: date|None=None,admin_id: str|None=None):
    preview=settlement_preview(client_id,period,from_date,to_date)
    if preview["unpaid"]<=0: raise HTTPException(400,"no unpaid amount for this date range")
    with pool.connection() as c:
        row=c.execute("insert into settlements(client_id,from_date,to_date,amount,currency,admin_id,status) values(%s,%s,%s,%s,'USD',%s,'paid') returning id,client_id,from_date,to_date,amount,currency,status,admin_id,created_at",(client_id,preview["from_date"],preview["to_date"],preview["unpaid"],admin_id)).fetchone()
    return row
@app.get("/settlements",dependencies=[Depends(ui_auth)])
def settlements_page():
    with pool.connection() as c:
        clients_rows=c.execute("select id,name,payout_rate,payout_period from clients order by name").fetchall()
    options="".join(f'<option value="{r["id"]}">{e(r["name"])}</option>' for r in clients_rows)
    return page(f"""<section class=hero><div><p class=eyebrow>Client payout tracking</p><h2>Settlements</h2><p>Review unpaid earnings, record payouts and check paid history. Weekly admin reporting follows Friday to Friday.</p></div>{hero_art()}</section>
<form id=filters><label>Client <select id=cid>{options}</select></label><label>Period <select id=period><option value=daily>Daily</option><option value=weekly selected>Weekly</option><option value=monthly>Monthly</option></select></label><button type=submit>Refresh preview</button></form><div id=summary class=cards></div><button id=pay>Mark displayed amount paid</button><h2>Paid history</h2><div id=history></div><script>
const $=id=>document.getElementById(id);async function refresh(){{let cid=$('cid').value,p=$('period').value;if(!cid){{$('summary').innerHTML='<div class=card><h3>No clients</h3><p>—</p></div>';return}}let d=await(await fetch(`/api/settlements/preview?client_id=${{cid}}&period=${{p}}`)).json();$('summary').innerHTML=[['Date range',d.from_date+' → '+d.to_date],['Messages',d.sms_count],['Earnings', '$'+Number(d.earnings).toFixed(4)],['Already paid', '$'+Number(d.settled).toFixed(4)],['Unpaid', '$'+Number(d.unpaid).toFixed(4)],['Admin profit', '$'+Number(d.admin_profit).toFixed(4)]].map(x=>`<div class=card><h3>${{x[0]}}</h3><p>${{x[1]}}</p></div>`).join('');$('pay').disabled=Number(d.unpaid)<=0;let h=await(await fetch('/api/settlements?client_id='+cid)).json();$('history').innerHTML=h.length?`<table><tr><th>Paid at</th><th>Period</th><th>Amount</th><th>Status</th></tr>${{h.map(x=>`<tr><td>${{new Date(x.created_at).toLocaleString()}}</td><td>${{x.from_date}} → ${{x.to_date}}</td><td>${{x.currency}} ${{Number(x.amount).toFixed(4)}}</td><td><span class=ok>${{x.status}}</span></td></tr>`).join('')}}</table>`:'<p>No paid settlements yet.</p>'}}$('filters').onsubmit=e=>{{e.preventDefault();refresh()}};$('cid').onchange=refresh;$('period').onchange=refresh;$('pay').onclick=async()=>{{let u='/api/settlements?client_id='+$('cid').value+'&period='+$('period').value;let r=await fetch(u,{{method:'POST'}});if(!r.ok)alert(await r.text());refresh()}};refresh();</script>""")
# ---- SMPP server ----
class SMPP(socketserver.BaseRequestHandler):
    def recvn(self, n):
        b = b""
        while len(b) < n:
            d = self.request.recv(n - len(b))
            if not d: raise EOFError
            b += d
        return b
    def cstr(self, b, i): j = b.index(b"\0", i); return b[i:j].decode(errors="replace"), j + 1
    def pk(self, cid, status, seq, body=b""):
        with self.wlock: self.request.sendall(struct.pack(">IIII", 16 + len(body), cid, status, seq) + body)
    def deliver(self, src, dst, text, over_limit=False):
        if over_limit: text = "[OVER LIMIT · CLIENT EARNINGS $0] " + text
        t = text.encode()[:254]; self.seq += 1
        body = b"\0\x01\x01" + src.encode() + b"\0\x01\x01" + dst.encode() + b"\0" + b"\0\0\0\0\0\0\0\0\0" + bytes([len(t)]) + t
        self.pk(5, 0, self.seq, body)
    def finish(self):
        with SLOCK:
            for lst in SESSIONS.values():
                if self in lst: lst.remove(self)
    def handle(self):
        cl = None; self.request.settimeout(300); self.wlock = threading.Lock(); self.seq = 1000
        try:
            while True:
                ln, cid, _, seq = struct.unpack(">IIII", self.recvn(16))
                if ln < 16 or ln > 65536: return
                body = self.recvn(ln - 16) if ln > 16 else b""; resp = cid | 0x80000000
                if cid in (1, 2, 9):
                    sid, i = self.cstr(body, 0); pw, i = self.cstr(body, i)
                    with pool.connection() as c: cl = c.execute("select id from clients where system_id=%s and password=%s and active", (sid, pw)).fetchone()
                    if cl:
                        self.pk(resp, 0, seq, sid.encode() + b"\0")
                        if cid in (1, 9):
                            with SLOCK: SESSIONS.setdefault(cl["id"], []).append(self)
                    else: self.pk(resp, 0x0E, seq); return
                elif cid == 21: self.pk(resp, 0, seq)
                elif cid == 0x80000005: pass  # deliver_sm_resp from client
                elif cid == 6: self.pk(resp, 0, seq); return
                elif cid == 4 and cl:
                    _, i = self.cstr(body, 0); i += 2; src, i = self.cstr(body, i); i += 2; dst, i = self.cstr(body, i); i += 3
                    _, i = self.cstr(body, i); _, i = self.cstr(body, i); i += 4; l = body[i]; text = body[i + 1:i + 1 + l].decode(errors="replace")
                    s = send_outbound(cl["id"], src, dst, text, "smpp", self.request.getpeername()[0])
                    self.pk(resp, 0 if s == "SENT" else 0x45, seq, secrets.token_hex(4).encode() + b"\0")
                else: self.pk(resp, 3, seq)
        except (EOFError, OSError, ValueError, struct.error, IndexError): pass
class SMPPServer(socketserver.ThreadingTCPServer): allow_reuse_address = True; daemon_threads = True
def upstream_worker(sup):
    """Bind to an upstream SMPP supplier as ESME (transceiver) and ingest deliver_sm as inbound SMS. Reconnects with backoff."""
    backoff = 2
    def as_text(v): return v.decode("utf-8",errors="replace") if isinstance(v,bytes) else str(v)
    while True:
        try:
            sock = socket.create_connection((as_text(sup["host"]), sup["port"]), timeout=15); sock.settimeout(60)
            def pk(cid, st, seq, b=b""): sock.sendall(struct.pack(">IIII", 16 + len(b), cid, st, seq) + b)
            pk(9, 0, 1, as_text(sup["system_id"]).encode() + b"\0" + as_text(sup["password"]).encode() + b"\0\0\x34\0\0\0")
            last = time.time(); seq = 2
            while True:
                try:
                    h = b""
                    while len(h) < 16:
                        d = sock.recv(16 - len(h))
                        if not d: raise EOFError
                        h += d
                    ln, cid, st, sq = struct.unpack(">IIII", h)
                    if ln < 16 or ln > 65536: raise ValueError(f"bad SMPP PDU length {ln}")
                    body = b""
                    while len(body) < ln - 16:
                        part=sock.recv(ln-16-len(body))
                        if not part: raise EOFError("upstream closed mid-PDU")
                        body += part
                except socket.timeout:
                    pk(21, 0, seq); seq += 1; continue
                if cid == 0x80000009:
                    if st != 0: raise ConnectionError(f"bind rejected {st}")
                    backoff = 2
                elif cid == 5:
                    def cs(i): j = body.index(b"\0", i); return body[i:j].decode(errors="replace"), j + 1
                    _, i = cs(0); i += 2; src, i = cs(i); i += 2; dst, i = cs(i); i += 3; _, i = cs(i); _, i = cs(i); i += 4
                    text = body[i + 1:i + 1 + body[i]].decode(errors="replace")
                    route_inbound(src, dst, text, "smpp-upstream:" + as_text(sup["name"]), as_text(sup["host"])); pk(0x80000005, 0, sq, b"\0")
                elif cid == 21: pk(0x80000015, 0, sq)
        except Exception as ex:
            time.sleep(backoff); backoff = min(backoff * 2, 60)
        with pool.connection() as c:
            if not c.execute("select 1 from suppliers where id=%s and active", (sup["id"],)).fetchone(): return
def start_upstreams():
    with pool.connection() as c: sups = c.execute("select * from suppliers where kind='smpp' and active").fetchall()
    for sp in sups: threading.Thread(target=upstream_worker, args=(sp,), daemon=True).start()
@app.get("/suppliers", dependencies=[Depends(ui_auth)])
def suppliers():
    with pool.connection() as c: rows = c.execute("select * from suppliers order by id").fetchall()
    f = "<form method=post action=/suppliers><input name=name placeholder=Name required><select name=kind><option>http</option><option>smpp</option></select><input name=host placeholder='SMPP host'><input name=port size=5 placeholder=port><input name=system_id placeholder=system_id><input name=password placeholder=password><button>Add supplier</button></form><p>HTTP suppliers push to <code>POST /api/inbound</code> with header <code>X-Upstream-Token</code>. SMPP suppliers are bound by the switch (restart app after adding).</p>"
    return page("<h2>Suppliers</h2>" + f + tbl(["ID", "Name", "Kind", "Host", "System ID"], [(r["id"], e(r["name"]), r["kind"], f"{e(r['host'] or '')}:{r['port'] or ''}", e(r["system_id"] or "")) for r in rows]))
@app.post("/suppliers", dependencies=[Depends(ui_auth)])
def suppliers_add(name: str = Form(...), kind: str = Form("http"), host: str = Form(""), port: str = Form(""), system_id: str = Form(""), password: str = Form("")):
    with pool.connection() as c: row = c.execute("insert into suppliers(name,kind,host,port,system_id,password) values(%s,%s,%s,%s,%s,%s) returning *", (name, kind, host, int(port) if port else None, system_id, password)).fetchone()
    if kind == "smpp" and host: threading.Thread(target=upstream_worker, args=(row,), daemon=True).start()
    return RedirectResponse("/suppliers", 303)
@app.on_event("startup")
def startup():
    pool.open(wait=True, timeout=30); init_db()
    threading.Thread(target=SMPPServer(("0.0.0.0", SMPP_PORT), SMPP).serve_forever, daemon=True).start()
    start_upstreams()
