"""End-to-end test against a running switch (works for the PostgreSQL and SQLite builds).

Start the server on a fresh database with:
  E2E_TEST_MODE=1 TEST_CAPTCHA_CODE=123456 ADMIN_PASSWORD=e2e-admin-pass-9123 ADMIN_TOKEN=change-me-admin UPSTREAM_TOKEN=change-me-upstream SMPP_PORT=2775 \
  uvicorn app.main:app --port 8801
then run:  python test_e2e.py   (same DATABASE_URL / DATABASE_PATH env as the server)
"""
import socket, struct, threading, json, time, http.server, urllib.request, urllib.error, http.cookiejar, os, secrets

B = "http://localhost:8801"; ADM = {"X-Admin": "change-me-admin"}; UP = {"X-Upstream-Token": "change-me-upstream"}
SMPP_PORT = int(os.environ.get("SMPP_TEST_PORT", "2775"))

def req(path, data=None, h=None, method=None, opener=None):
    r = urllib.request.Request(B + path, json.dumps(data).encode() if data is not None else None, {"Content-Type": "application/json", **(h or {})}, method=method)
    return json.loads((opener or urllib.request.build_opener()).open(r).read() or b"null")

def code_of(fn, *a, **k):
    try: fn(*a, **k); return 200
    except urllib.error.HTTPError as ex: return ex.code

def login(username, password, captcha="123456"):
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    c = req("/api/auth/captcha", opener=op)
    assert c["image"] == f"/captcha/{c['nonce']}.svg" and b"<svg" in op.open(B + c["image"]).read()
    return op, req("/api/auth/login", {"username": username, "password": password, "captcha": captcha, "nonce": c["nonce"]}, opener=op)

# webhook receiver
hooks = []
class W(http.server.BaseHTTPRequestHandler):
    def do_POST(self): hooks.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))); self.send_response(200); self.end_headers()
    def log_message(self, *a): pass
threading.Thread(target=http.server.HTTPServer(("127.0.0.1", 9911), W).serve_forever, daemon=True).start()

# fake upstream SMPP supplier on 2999: accepts bind, then pushes deliver_sm
up_ok = threading.Event()
def recv_exact(sock, n):
    out = b""
    while len(out) < n:
        part = sock.recv(n - len(out))
        if not part: raise EOFError("unexpected close")
        out += part
    return out
UP_NUMBER = {}
def upstream():
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); srv.bind(("127.0.0.1", 2999)); srv.listen(1); srv.settimeout(20)
    c, _ = srv.accept(); c.settimeout(10); h = recv_exact(c, 16); l, cid, _, seq = struct.unpack(">IIII", h); recv_exact(c, l - 16)
    assert cid == 9, "switch should bind as SMPP transceiver"
    c.sendall(struct.pack(">IIII", 17, 0x80000009, 0, seq) + b"\0")
    def push(text, dst, seqnum):
        t = text.encode(); body = b"\0\x01\x01Uber\0\x01\x01" + dst.encode() + b"\0" + b"\0" * 9 + bytes([len(t)]) + t
        c.sendall(struct.pack(">IIII", 16 + len(body), 5, 0, seqnum) + body)
        h = recv_exact(c, 16); ln, cmd, status, sq = struct.unpack(">IIII", h)
        if ln > 16: recv_exact(c, ln - 16)
        assert cmd == 0x80000005 and status == 0, (cmd, status)
    push("Upstream code 777111", UP_NUMBER["a"], 77); up_ok.set()
    push("Upstream lost 888", "999111222", 78); time.sleep(3); c.close(); srv.close()
up_thread = threading.Thread(target=upstream, daemon=True)

# SPA is served, API 404s are JSON, unknown client routes fall back to the app
html = urllib.request.urlopen(B + "/").read().decode(); assert '<div id="app">' in html and "/assets/" in html, "Vue app not served"
assert b'<div id="app">' in urllib.request.urlopen(B + "/clients").read(), "history-mode fallback missing"
assert code_of(urllib.request.urlopen, B + "/api/ui/nope") == 404
assert code_of(req, "/api/ui/clients") == 401, "admin UI API must require a session"
assert req("/health")["ok"] is True

# admin login (+ failures)
op, me = login("admin", "e2e-admin-pass-9123"); assert me["role"] == "admin"
assert req("/api/auth/me", opener=op)["role"] == "admin"
from app.db import pool
pool.open(wait=True, timeout=30)
with pool.connection() as c:
    h = c.execute("select password_hash from app_users where username='admin'").fetchone()["password_hash"]; assert h.startswith("pbkdf2_sha256$310000$")
n2 = req("/api/auth/captcha")["nonce"]
assert code_of(req, "/api/auth/login", {"username": "nope", "password": "wrong", "captcha": "000000", "nonce": n2}) == 401

# build inventory through the admin API
r1 = req("/api/ui/ranges", {"name": "UK-1", "prefix": "44770091", "country": "UK", "count": 4, "cost": 0.005}, opener=op)["id"]
assert code_of(req, "/api/ui/clients", {"name": "x", "system_id": "x", "password": "p", "login_username": "x", "login_password": "short"}, opener=op) == 400
cid = req("/api/ui/clients", {"name": "Panel2", "system_id": "panel2", "password": "pw", "login_username": "scopeclient", "login_password": "scope-client-password-91", "balance": 5}, opener=op)["id"]
clients = req("/api/ui/clients", opener=op); panel = [c for c in clients if c["id"] == cid][0]; key = panel["api_key"]
assert panel["balance"] == 5 and panel["can_view_failed"] is False or panel["can_view_failed"] == 0
with pool.connection() as c: c.execute("update clients set webhook='http://127.0.0.1:9911/hook' where id=%s", (cid,))
n_a, n_b, n_c = "447700911000", "447700911001", "447700911002"
req("/api/ui/assign", {"range_id": r1, "client_id": cid}, opener=op)
nums = req("/api/ui/numbers", opener=op); assert len(nums) == 4 and all(n["client_name"] == "Panel2" for n in nums)
UP_NUMBER["a"] = n_a

# client role isolation
cop, cme = login("scopeclient", "scope-client-password-91"); assert cme["role"] == "client"
cm = req("/api/ui/client/messages", opener=cop); assert cm["client"] == "Panel2"
assert code_of(req, "/api/ui/clients", opener=cop) == 401, "client session must not reach admin API"
assert code_of(req, "/api/ui/client/messages", opener=op) == 401, "admin session is not a client session"

# client SMPP receiver bind
s = socket.create_connection(("127.0.0.1", SMPP_PORT)); s.settimeout(15)
bind = b"panel2\0pw\0\0\x34\0\0\0"; s.sendall(struct.pack(">IIII", 16 + len(bind), 1, 0, 1) + bind)
_bl, bind_cmd, _bs, _bq = struct.unpack(">IIII", recv_exact(s, 16)); recv_exact(s, _bl - 16); print("client bind resp", hex(bind_cmd)); assert bind_cmd == 0x80000001

# upstream supplier registered via admin API
up_thread.start(); time.sleep(.2)
req("/api/ui/suppliers", {"name": "FakeUp", "kind": "smpp", "host": "127.0.0.1", "port": 2999, "system_id": "me", "password": "x"}, opener=op)
assert up_ok.wait(15), "upstream SMPP delivered SMS must be acknowledged"
time.sleep(.5)
with pool.connection() as c: row = c.execute("select status,via,client_id from messages where body='Upstream code 777111'").fetchone()
assert row and row["via"] == "smpp-upstream:FakeUp" and row["client_id"] == cid, "upstream inbound should be persisted and routed"

# HTTP push ingest
print("http push:", req("/api/inbound", {"src": "Bank", "dst": n_b, "body": "HTTP pushed 555"}, UP))
assert req("/api/inbound", {"src": "Bank", "dst": "999000", "body": "nowhere"}, UP)["status"] == "NO_ROUTE"
assert code_of(req, "/api/inbound", {"src": "a", "dst": "b", "body": "c"}) == 401

got = []
try:
    for _ in range(2):
        h = recv_exact(s, 16); l, _c, _, sq = struct.unpack(">IIII", h); body = recv_exact(s, l - 16); got.append(body[-20:]); s.sendall(struct.pack(">IIII", 16, 0x80000005, 0, sq))
except Exception as ex: print("smpp recv err", ex)
assert len(got) == 2, "client SMPP session should receive both deliver_sm"
time.sleep(2)
assert any(x.get("body") == "HTTP pushed 555" for x in hooks) and any(x.get("body") == "Upstream code 777111" for x in hooks), "webhooks must fire"
poll = req("/api/messages?key=" + key); assert len(poll) >= 2 and all(isinstance(r["over_limit"], bool) for r in poll)
assert req("/api/send", {"src": "Br", "dst": "4479", "body": "hi"}, {"X-Api-Key": key})["status"] == "SENT"
assert req("/api/numbers", h={"X-Api-Key": key}) and n_a in req("/api/numbers", h={"X-Api-Key": key})
assert code_of(req, "/api/my-failed", h={"X-Api-Key": key}) == 403
req(f"/api/ui/clients/{cid}/failed-access", method="POST", opener=op)
mf = req("/api/my-failed", h={"X-Api-Key": key}); assert all("source_ip" not in r for r in mf)
fadm = req("/api/failed", h=ADM); assert all("source_ip" in r and "via" in r for r in fadm)
nr = [r for r in fadm if r["dst"] == "999000"][0]; assert nr["via"] == "http" and nr["source_ip"], "http ingest must record source_ip"
assert [r for r in fadm if (r["via"] or "").startswith("smpp-upstream")], "upstream NO_ROUTE row expected"
st = req("/api/stats", h=ADM); assert st["by_status"]["NO_ROUTE"] >= 2 and st["revenue"] > 0
fui = req("/api/ui/failed", opener=op); assert fui["top"] and fui["rows"] and fui["top"][0]["reason"]
print("basic flow ok")

# over-limit caps
r2 = req("/api/ui/ranges", {"name": "Cap-num", "prefix": "44770092", "count": 2, "cost": 0.005, "max_per_cli_number": 1}, opener=op)["id"]
r3 = req("/api/ui/ranges", {"name": "Cap-range", "prefix": "44770093", "count": 2, "cost": 0.005, "max_per_cli_range": 2}, opener=op)["id"]
req("/api/ui/assign", {"range_id": r2, "client_id": cid}, opener=op); req("/api/ui/assign", {"range_id": r3, "client_id": cid}, opener=op)
req(f"/api/ui/clients/{cid}/topup", {"amount": 100}, opener=op)
with pool.connection() as c: c.execute("update clients set balance=100,rate_in=0.01,payout_rate=0.003 where id=%s", (cid,)); c.execute("delete from messages where status<>'x'")
d1, d2 = "447700921000", "447700921001"
first = req("/api/inbound", {"src": "NumCLI", "dst": d1, "body": "first allowed"}, UP); over = req("/api/inbound", {"src": "NumCLI", "dst": d1, "body": "over limit"}, UP)
assert first["status"] == "DELIVERED" and over["status"] == "DELIVERED_OVER_LIMIT"
assert req("/api/inbound", {"src": "OtherCLI", "dst": d1, "body": "another CLI"}, UP)["status"] == "DELIVERED", "number cap is per sender CLI"
with pool.connection() as c:
    row = c.execute("select charge,admin_revenue,cost,status,client_payout from messages where src='NumCLI' and body='over limit'").fetchone()
    balance = c.execute("select balance from clients where id=%s", (cid,)).fetchone()["balance"]
assert row["status"] == "DELIVERED_OVER_LIMIT" and float(row["charge"]) == 0 and abs(float(row["admin_revenue"]) - 0.01) < 1e-9 and float(row["cost"]) > 0 and float(row["client_payout"]) == 0
assert abs(float(balance) - 99.98) < 1e-6, f"only normally charged messages debit the balance, got {balance}"
over_rows = [r for r in req("/api/messages?key=" + key) if r["status"] == "DELIVERED_OVER_LIMIT"]
assert over_rows and over_rows[0]["over_limit"] is True and float(over_rows[0]["charge"]) == 0
r_a, r_b = "447700931000", "447700931001"
for body, dst, exp in (("range one", r_a, "DELIVERED"), ("range two", r_b, "DELIVERED"), ("range three", r_a, "DELIVERED_OVER_LIMIT")):
    assert req("/api/inbound", {"src": "RangeCLI", "dst": dst, "body": body}, UP)["status"] == exp, body
assert req("/api/inbound", {"src": "RangeOtherCLI", "dst": r_a, "body": "separate"}, UP)["status"] == "DELIVERED"
print("over-limit and caps ok")

# settlements (token API and session API)
pv = req(f"/api/settlements/preview?client_id={cid}&period=weekly", h=ADM)
assert pv["sms_count"] >= 1 and pv["earnings"] >= 0
for per in ("daily", "monthly"): assert req(f"/api/settlements/preview?client_id={cid}&period={per}", h=ADM)["period"] == per
pu = req(f"/api/ui/settlements/preview?client_id={cid}&period=daily", opener=op); assert pu["unpaid"] > 0, pu
paid = req(f"/api/ui/settlements?client_id={cid}&period=daily", method="POST", opener=op); assert paid["amount"] > 0 and paid["status"] == "paid"
assert req(f"/api/ui/settlements?client_id={cid}", opener=op)[0]["status"] == "paid"
assert req(f"/api/settlements?client_id={cid}", h=ADM)[0]["from_date"][:4].isdigit()
assert req(f"/api/ui/settlements/preview?client_id={cid}&period=daily", opener=op)["unpaid"] == 0
assert code_of(req, f"/api/ui/settlements?client_id={cid}&period=daily", method="POST", opener=op) == 400, "nothing left to pay"
print("settlements ok")

# admin screens' data
dash = req("/api/ui/dashboard", opener=op); assert dash["cards"]["messages"] > 0 and dash["cards"]["clients"] == 1 and dash["rows"]
feed = req("/api/ui/feed?since=0", opener=op); assert feed["total"] > 0 and feed["last60"] > 0 and feed["rows"] and "client_payout" in feed["rows"][0]
assert feed["rows"][0]["ts"].endswith("Z")
assert req("/api/ui/messages", opener=op)
assert req("/api/ui/simulate", {"src": "Sim", "dst": r_b, "body": "simulated"}, opener=op)["status"] in ("DELIVERED", "DELIVERED_OVER_LIMIT")
assert req("/api/ui/suppliers", opener=op)[0]["name"] == "FakeUp"
assert req("/api/ui/ranges", opener=op)[0]["n"] == 4
new_user = "flowclient_" + secrets.token_hex(4)
req("/api/ui/clients", {"name": "Auth flow", "system_id": "flow_" + secrets.token_hex(4), "password": "smpp-test-secret", "login_username": new_user, "login_password": "unique-client-password-123"}, opener=op)
_, me2 = login(new_user, "unique-client-password-123"); assert me2["role"] == "client"
with pool.connection() as c:
    r = c.execute("select u.password_hash,cl.password from app_users u join clients cl on cl.id=u.client_id where u.username=%s", (new_user,)).fetchone()
assert r["password_hash"].startswith("pbkdf2_sha256$310000$") and r["password"] == "smpp-test-secret"
assert req("/api/auth/logout", method="POST", opener=op) and code_of(req, "/api/ui/clients", opener=op) == 401, "logout must end the session"

# lockout (last: it locks this IP)
for _ in range(5):
    nx = req("/api/auth/captcha")["nonce"]
    code_of(req, "/api/auth/login", {"username": "bad", "password": "bad", "captcha": "123456", "nonce": nx})
assert code_of(req, "/api/auth/captcha") == 429, "lockout after repeated failures"
print("ALL E2E CHECKS PASSED")
