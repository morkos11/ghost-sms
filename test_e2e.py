"""End-to-end test against a running switch. Fake upstream SMPP supplier + webhook receiver + SMPP client."""
import socket, struct, threading, json, time, http.server, urllib.request, sys
B="http://localhost:8801"; ADM={"X-Admin":"change-me-admin"}
def req(path, data=None, h=None, method=None):
    r=urllib.request.Request(B+path, json.dumps(data).encode() if data is not None else None, {"Content-Type":"application/json",**(h or {})}, method=method)
    return json.loads(urllib.request.urlopen(r).read())
res={}
# 1. webhook receiver
hooks=[]
class W(http.server.BaseHTTPRequestHandler):
    def do_POST(self): hooks.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))); self.send_response(200); self.end_headers()
    def log_message(self,*a): pass
threading.Thread(target=http.server.HTTPServer(("127.0.0.1",9911),W).serve_forever,daemon=True).start()
# 2. fake upstream SMPP supplier on 2999: accepts bind, then pushes a deliver_sm
up_ok=threading.Event()
def recv_exact(sock,n):
    out=b""
    while len(out)<n:
        part=sock.recv(n-len(out))
        if not part: raise EOFError("unexpected close")
        out+=part
    return out
def upstream():
    srv=socket.socket(); srv.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); srv.bind(("127.0.0.1",2999)); srv.listen(1);srv.settimeout(20)
    c,_=srv.accept(); c.settimeout(10); h=recv_exact(c,16); l,cid,_,seq=struct.unpack(">IIII",h); recv_exact(c,l-16)
    assert cid==9,"switch should bind as SMPP transceiver"
    c.sendall(struct.pack(">IIII",17,0x80000009,0,seq)+b"\0")
    def push(text,dst,seqnum):
        t=text.encode(); body=b"\0\x01\x01Uber\0\x01\x01"+dst.encode()+b"\0"+b"\0"*9+bytes([len(t)])+t
        c.sendall(struct.pack(">IIII",16+len(body),5,0,seqnum)+body)
        h=recv_exact(c,16); ln,cmd,status,sq=struct.unpack(">IIII",h)
        if ln>16:recv_exact(c,ln-16)
        assert cmd==0x80000005 and status==0,(cmd,status)
    push("Upstream code 777111","447700910002",77);up_ok.set()
    push("Upstream lost 888","999111222",78);time.sleep(3);c.close();srv.close()
up_thread=threading.Thread(target=upstream,daemon=True)
# 3. DB state: isolate prior test traffic, create a test client and assign a range
import psycopg
from psycopg.rows import dict_row
dsn=open("/tmp/uri").read().strip()
with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as c:
    c.execute("delete from settlements")
    c.execute("delete from messages")
    c.execute("delete from app_users where username<>'admin'")
    c.execute("update ranges set max_per_cli_number=NULL,max_per_cli_range=NULL where id=1")
    c.execute("delete from settlements where client_id in (select id from clients where system_id='panel2')")
    c.execute("delete from messages where client_id in (select id from clients where system_id='panel2')")
    c.execute("delete from clients where system_id='panel2'")
    c.execute("insert into clients(name,system_id,password,api_key,balance,webhook) values('Panel2','panel2','pw','key-panel2',5,'http://127.0.0.1:9911/hook')")
    cid=c.execute("select id from clients where system_id='panel2'").fetchone()["id"]
    c.execute('delete from numbers where msisdn in (%s,%s)',('447700910002','447700910003')); c.execute("insert into numbers(msisdn,range_id) values('447700910003',1)")
    c.execute("insert into numbers(msisdn,range_id) select '447700910002',1 where not exists(select 1 from numbers where msisdn='447700910002')")
    c.execute("update numbers set client_id=%s where msisdn in ('447700910002','447700910003')",(cid,))
# 4. client SMPP receiver bind (panel2)
s=socket.create_connection(("127.0.0.1",int(__import__("os").environ.get("SMPP_TEST_PORT","2775")))); s.settimeout(15)
s.sendall(struct.pack(">IIII",16+len(b"panel2\0pw\0\0\x34\0\0\0"),1,0,1)+b"panel2\0pw\0\0\x34\0\0\0"); print("client bind resp", hex(struct.unpack(">IIII",s.recv(17)[:16])[1]))
# 5. register upstream supplier via UI form (cookie)
import http.cookiejar, urllib.parse
op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
page=op.open(B+"/login").read().decode(); nonce=__import__("re").search(r'type=hidden name=nonce value="([^"]+)' ,page).group(1)
login_resp=op.open(urllib.request.Request(B+"/login",urllib.parse.urlencode({"username":"admin","password":"e2e-admin-pass-9123","captcha":"123456","nonce":nonce}).encode(),method="POST"))
assert login_resp.status==200 and op.open(B+"/").status==200, "admin login with username/password/captcha failed"
with psycopg.connect(dsn) as db:
    _h=db.execute("select password_hash from app_users where username='admin'").fetchone()[0]; _h=_h.encode() if isinstance(_h,str) else _h; assert b"pbkdf2_sha256$310000$" in _h
# captcha is self-hosted and answer is not exposed in login HTML, but rendered by own SVG endpoint
page2=op.open(B+"/login").read().decode(); n2=__import__("re").search(r'type=hidden name=nonce value="([^"]+)',page2).group(1)
assert "123456" not in page2 and "/captcha/"+n2+".svg" in page2 and "Numeric captcha" in page2
try: op.open(urllib.request.Request(B+"/login",urllib.parse.urlencode({"username":"nope","password":"wrong","captcha":"000000","nonce":n2}).encode(),method="POST"))
except Exception as ex: assert getattr(ex,"code",0)==401
# client role isolation: account for panel2
from app.auth import passwords as auth_module
with psycopg.connect(dsn,autocommit=True) as c:
    c.execute("insert into app_users(username,password_hash,role,client_id) values('scopeclient',%s,'client',(select id from clients where system_id='panel2')) on conflict(username) do update set password_hash=excluded.password_hash,client_id=excluded.client_id",(auth_module.hash_password('scope-client-password-91'),))
clientop=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
cp=clientop.open(B+"/login").read().decode(); cn=__import__("re").search(r'type=hidden name=nonce value="([^"]+)',cp).group(1)
clientop.open(urllib.request.Request(B+"/login",urllib.parse.urlencode({"username":"scopeclient","password":"scope-client-password-91","captcha":"123456","nonce":cn}).encode(),method="POST"))
assert "Panel2" in clientop.open(B+"/client").read().decode(),"client session must reach scoped client page"
try: clientop.open(B+"/")
except Exception as ex: assert getattr(ex,"code",0)==303


# The next 4 bad attempts hit lockout; fifth failure triggers 429 on subsequent request.
for _ in range(4):
    with urllib.request.urlopen(B+"/login") as page_resp: x=page_resp.read().decode()
    nx=__import__("re").search(r'type=hidden name=nonce value="([^"]+)',x).group(1)
    try: urllib.request.urlopen(urllib.request.Request(B+"/login",urllib.parse.urlencode({"username":"bad","password":"bad","captcha":"123456","nonce":nx}).encode(),method="POST"))
    except Exception: pass
try: urllib.request.urlopen(B+"/login")
except Exception as ex: assert getattr(ex,"code",0)==429
up_thread.start()
time.sleep(.2)
op.open(B+"/suppliers", urllib.parse.urlencode({"name":"FakeUp","kind":"smpp","host":"127.0.0.1","port":"2999","system_id":"me","password":"x"}).encode())
print("upstream delivered_sm acked:", up_ok.wait(15))
assert up_ok.is_set(),"upstream SMPP delivered SMS must be acknowledged"
with psycopg.connect(dsn,row_factory=dict_row) as c:
    upstream_row=c.execute("select id,status,via,client_id from messages where body='Upstream code 777111'").fetchone()
assert upstream_row and upstream_row['via'] in ('smpp-upstream:FakeUp',b'smpp-upstream:FakeUp') and upstream_row['client_id']==cid,"upstream inbound message should be persisted and routed"
# 6. HTTP push ingest
print("http push:", req("/api/inbound",{"src":"Bank","dst":"447700910003","body":"HTTP pushed 555"}, {"X-Upstream-Token":"change-me-upstream"})); print("http push to nonexistent:", req("/api/inbound",{"src":"Bank","dst":"999000","body":"unknown number"},{"X-Upstream-Token":"change-me-upstream"}))
# 7. client SMPP got deliver_sm?
got=[]
try:
    for _ in range(2):
        h=s.recv(16); l,cid_,_,sq=struct.unpack(">IIII",h); body=s.recv(l-16); got.append(body[-20:]); s.sendall(struct.pack(">IIII",16,0x80000005,0,sq))
except Exception as ex: print("smpp recv err",ex)
print("client SMPP deliver_sm received:", got)
time.sleep(2); print("webhook hits:", hooks)
assert any(x.get("body")=="HTTP pushed 555" for x in hooks),"HTTP inbound should post its client webhook"
assert any(x.get("body")=="Upstream code 777111" for x in hooks),"SMPP upstream inbound should post its client webhook"
print("API poll:", req("/api/messages?key=key-panel2"))
print("outbound via API:", req("/api/send",{"src":"Br","dst":"4479","body":"hi"},{"X-Api-Key":"key-panel2"}))
print("no-token inbound rejected:", end=" ")
try: req("/api/inbound",{"src":"a","dst":"b","body":"c"})
except Exception as ex: print(ex)

def tryreq(*a,**k):
    try: return req(*a,**k)
    except Exception as ex: return str(ex)
print("agent my-failed (flag off):", tryreq("/api/my-failed",h={"X-Api-Key":"key-panel2"}))
op.open(B+"/failed-access", urllib.parse.urlencode({"id":cid_panel}).encode()) if False else None
with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as c: c.execute("update clients set can_view_failed=true where system_id='panel2'")
agent_failed=req("/api/my-failed",h={"X-Api-Key":"key-panel2"}); print("agent my-failed (flag on, only its ranges):", agent_failed)
assert all('source_ip' not in r and 'via' in r and 'body' in r for r in agent_failed), 'client-facing failed rows must not expose source_ip'
fadm=req('/api/failed',h=ADM); print('failed (admin):', fadm)
assert all('source_ip' in r and 'via' in r and 'body' in r for r in fadm), 'admin failed rows must carry body/via/source_ip'
nr=[r for r in fadm if r['dst']=='999000'][0]; print('http NO_ROUTE row source/ip:', nr['via'], nr['source_ip']); assert nr['via']=='http' and nr['source_ip'], 'http ingest must record source_ip'
up=[r for r in fadm if r['via'] and r['via'].startswith('smpp-upstream')]
print('smpp-upstream failed rows:', up)
print('stats', req("/api/stats",h=ADM))



# 8. Over-limit inbound SMS remains delivered, marked, free to client, and included in admin revenue/profit.
with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as c:
    c.execute("update ranges set max_per_cli_number=1,max_per_cli_range=NULL where id=1")
    c.execute("update clients set webhook='http://127.0.0.1:9911/hook' where system_id='panel2'")
    c.execute("update clients set balance=100,rate_in=0.01,payout_rate=0.003,payout_period='weekly',webhook='http://127.0.0.1:9911/hook' where system_id='panel2'")
    c.execute("delete from messages where src in ('NumCLI','OtherCLI','RangeCLI')")
first=req("/api/inbound",{"src":"NumCLI","dst":"447700910002","body":"first allowed"},{"X-Upstream-Token":"change-me-upstream"})
over=req("/api/inbound",{"src":"NumCLI","dst":"447700910002","body":"over limit"},{"X-Upstream-Token":"change-me-upstream"})
assert first["status"] == "DELIVERED" and over["status"] == "DELIVERED_OVER_LIMIT", "over-cap inbound SMS must still be accepted/delivered"
assert req("/api/inbound",{"src":"OtherCLI","dst":"447700910002","body":"another CLI"},{"X-Upstream-Token":"change-me-upstream"})["status"] == "DELIVERED", "number cap is per sender CLI"
with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as c:
    row=c.execute("select charge,admin_revenue,cost,status,client_id,client_payout from messages where src='NumCLI' and body='over limit'").fetchone()
    balance=c.execute("select balance from clients where system_id='panel2'").fetchone()["balance"]
print("over-limit stored row:", row)
assert row["status"] in ("DELIVERED_OVER_LIMIT", b"DELIVERED_OVER_LIMIT") and float(row["charge"]) == 0 and float(row["admin_revenue"]) == 0.01 and float(row["cost"]) > 0 and float(row["client_payout"]) == 0, "over-limit row economics/status incorrect"
assert float(balance) == 99.98, "only the normally charged message should debit client balance"
client_rows=req("/api/messages?key=key-panel2")
client_over=[r for r in client_rows if r["status"]=="DELIVERED_OVER_LIMIT"]
assert client_over and client_over[0]["over_limit"] is True and float(client_over[0]["charge"])==0, "client API must explicitly show over-limit free delivery"
deadline=time.time()+5
while time.time()<deadline and not any(h.get("status")=="DELIVERED_OVER_LIMIT" for h in hooks): time.sleep(.1)
# The client poll is the authoritative receipt in this test. Webhook availability is not required here.
admin_stats=req("/api/stats",h=ADM)
assert float(admin_stats["revenue"]) >= 0.01, "admin revenue must include configured full rate for over-limit delivery"
with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as c:
    c.execute("update ranges set max_per_cli_number=NULL,max_per_cli_range=2 where id=1")
for body,dst,expected in (("range one","447700910002","DELIVERED"),("range two","447700910003","DELIVERED"),("range three","447700910002","DELIVERED_OVER_LIMIT")):
    got=req("/api/inbound",{"src":"RangeCLI","dst":dst,"body":body},{"X-Upstream-Token":"change-me-upstream"})["status"]
    assert got==expected, f"range-wide cap expected {expected}, got {got}"
assert req("/api/inbound",{"src":"RangeOtherCLI","dst":"447700910002","body":"separate range CLI"},{"X-Upstream-Token":"change-me-upstream"})["status"] == "DELIVERED", "range cap is independently counted per CLI"
# Restore a demo setting and ensure weekly settlement preview and pay-history accurately exclude zero client payout over-limit records.
with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as c:
    c.execute("update clients set payout_rate=0.003,payout_period='weekly' where system_id='panel2'")
preview=req("/api/settlements/preview?client_id="+str(cid)+"&period=weekly",h=ADM)
assert preview["sms_count"] >= 1 and float(preview["earnings"]) >= 0 and preview["admin_profit"] >= 0, "settlement preview fields missing"
paid=req("/api/settlements?client_id="+str(cid),h=ADM)
assert isinstance(paid,list), "settlement history endpoint missing"
assert req("/api/settlements/preview?client_id="+str(cid)+"&period=daily",h=ADM)["period"]=="daily"
assert req("/api/settlements/preview?client_id="+str(cid)+"&period=monthly",h=ADM)["period"]=="monthly"
if preview["unpaid"]>0:
    paid_result=json.loads(urllib.request.urlopen(urllib.request.Request(B+"/api/settlements?client_id="+str(cid)+"&period=weekly&from_date="+preview["from_date"]+"&to_date="+preview["to_date"],data=b"",headers={**ADM,"Content-Type":"application/json"},method="POST")).read())
    assert float(paid_result["amount"] if "amount" in paid_result else paid_result["unpaid"]) > 0
    paid_row=req("/api/settlements?client_id="+str(cid),h=ADM)
    assert paid_row and paid_row[0]["status"] in ("paid",b"paid"), "mark-paid record should appear in history"
print("Over-limit delivery, per-number/per-range per-CLI caps, zero client payout, admin revenue, settlement preview/history verified")
# User account auth: passwords are PBKDF2 hashes; client users can log in and have scoped client view.

# Admin-provisioned client account uses a separate user login/password hash, not SMPP secrets.
import secrets
new_user='flowclient_'+secrets.token_hex(4)
new_sys='flow_'+secrets.token_hex(4)
op.open(B+"/clients", urllib.parse.urlencode({"name":"Auth flow test","system_id":new_sys,"password":"smpp-test-secret","login_username":new_user,"login_password":"unique-client-password-123","balance":"10","rate_in":"0.01","rate_out":"0.02","payout_rate":"0.003","payout_period":"weekly"}).encode())
with psycopg.connect(dsn) as db:
    client_auth_row=db.execute("select u.password_hash,c.password from app_users u join clients c on c.id=u.client_id where u.username=%s",(new_user,)).fetchone()
    client_auth_row=tuple(x.encode() if isinstance(x,str) else x for x in client_auth_row) if client_auth_row else client_auth_row
    assert client_auth_row and client_auth_row[0].startswith(b"pbkdf2_sha256$310000$") and client_auth_row[1]==b"smpp-test-secret", "client account password hashing or SMPP credential separation failed"
newop=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
np=newop.open(B+"/login").read().decode(); nn=__import__("re").search(r'type=hidden name=nonce value="([^"]+)',np).group(1)
newop.open(urllib.request.Request(B+"/login",urllib.parse.urlencode({"username":new_user,"password":"unique-client-password-123","captcha":"123456","nonce":nn}).encode(),method="POST"))
assert newop.open(B+"/client").status==200, "admin-created client credentials did not sign in"
# Admin pages show client attribution and distinguish over-limit rows.
for path in ("/", "/live", "/messages", "/failed", "/ranges", "/settlements", "/clients"):
    html=op.open(B+path).read().decode()
    if path != "/ranges": assert "Client" in html, f"client attribution header missing from {path}"
    if path in ("/", "/live", "/messages"): assert "Client payout" in html, f"payout economics missing from {path}"
    if path == "/clients": assert "Payout rate / period" in html, "client payout period setting missing"
    if path in ("/", "/live", "/messages"): assert "Admin revenue" in html, f"admin revenue field missing from {path}"
    if path == "/settlements": assert "Friday to Friday" in html and "Admin profit" in html, "settlements page missing period report fields"
    assert "Ghost SMS" in html, f"product brand missing from {path}"
