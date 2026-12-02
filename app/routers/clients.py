"""Clients and client portal."""
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from app.db import pool
from app.auth.passwords import hash_password
from app.auth.sessions import session_user
from app.auth.deps import ui_auth
from app.ui.theme import CSS, brand_icon
from app.ui.components import page, tbl, e, st

router = APIRouter()

@router.get("/client",response_class=HTMLResponse)
def client_home(request: Request):
    u=session_user(request)
    if not u or u['role']!='client':return RedirectResponse('/login',303)
    with pool.connection() as c:
        cl=c.execute("select id,name from clients where id=%s",(u['client_id'],)).fetchone()
        rows=c.execute("select ts,direction,src,dst,body,status,charge,client_payout from messages where client_id=%s order by id desc limit 100",(u['client_id'],)).fetchall()
    body=f"<h2>Client messages · {e(cl['name'])}</h2>"+tbl(["Time","Direction","From","To","Message","Status","Client charge","Earnings"],[(m['ts'].strftime('%Y-%m-%d %H:%M'),e(m['direction']),e(m['src']),e(m['dst']),e(m['body']),st(m['status']),f"${m['charge']:.4f}",f"${m['client_payout']:.4f}") for m in rows])
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><style>{CSS}</style><nav><b>{brand_icon()} Ghost SMS</b><form method=post action=/logout style='margin:0;padding:0;border:0;background:none'><button>Sign out</button></form></nav><main>{body}</main>")
@router.get("/clients", dependencies=[Depends(ui_auth)])
def clients():
    with pool.connection() as c: rows = c.execute("select cl.*,(select count(*) from numbers where client_id=cl.id) n from clients cl order by id").fetchall()
    f = "<form method=post action=/clients><input name=name placeholder=Name required><input name=system_id placeholder='SMPP system_id' required><input name=password placeholder='SMPP password' required><input name=login_username placeholder='Client login username' required><input name=login_password type=password placeholder='Client login password' required><input name=balance value=10 size=6><input name=rate_in value=0.01 size=6><input name=rate_out value=0.02 size=6><input name=payout_rate value=0.003 size=7 placeholder='Payout/SMS'><select name=payout_period><option>daily</option><option selected>weekly</option><option>monthly</option></select><button>Add client</button></form>"
    return page("<h2>Clients</h2>" + f + tbl(["ID", "Name", "SMPP user", "API key", "Balance", "Rate in/out", "Payout rate / period", "Numbers", "Failed SMS view", "Top up"], [(r["id"], e(r["name"]), e(r["system_id"]), f"<code>{e(r['api_key'])}</code>", f"${r['balance']:.3f}", f"{r['rate_in']}/{r['rate_out']}", f"${r['payout_rate']:.4f} / {e(r['payout_period'])}", r["n"], f"<form style='padding:0;margin:0' method=post action=/failed-access><input type=hidden name=id value={r['id']}><button style='background:{'#16a34a' if r['can_view_failed'] else '#475569'}'>{'ON' if r['can_view_failed'] else 'OFF'}</button></form>", f"<form style='padding:0;margin:0' method=post action=/topup><input type=hidden name=id value={r['id']}><input name=amount value=10 size=4><button>+</button></form>") for r in rows]))
@router.post("/clients", dependencies=[Depends(ui_auth)])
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
@router.post("/failed-access", dependencies=[Depends(ui_auth)])
def failed_access(id: int = Form(...)):
    with pool.connection() as c: c.execute("update clients set can_view_failed = not can_view_failed where id=%s", (id,))
    return RedirectResponse("/clients", 303)
@router.post("/topup", dependencies=[Depends(ui_auth)])
def topup(id: int = Form(...), amount: float = Form(...)):
    with pool.connection() as c: c.execute("update clients set balance=balance+%s where id=%s", (amount, id))
    return RedirectResponse("/clients", 303)
