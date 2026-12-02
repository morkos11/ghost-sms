"""Admin client management and the client portal data."""
import secrets
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from app.db import pool
from app.auth.passwords import hash_password
from app.auth.deps import ui_auth, client_session
from app.util import ser, sers

router = APIRouter(prefix="/api/ui")

class NewClient(BaseModel):
    name: str
    system_id: str
    password: str
    login_username: str
    login_password: str
    balance: float = 0
    rate_in: float = 0.01
    rate_out: float = 0.02
    payout_rate: float = 0.003
    payout_period: str = "weekly"

class Amount(BaseModel):
    amount: float

@router.get("/clients", dependencies=[Depends(ui_auth)])
def clients():
    with pool.connection() as c:
        rows = c.execute("select cl.id,cl.name,cl.system_id,cl.api_key,cl.balance,cl.rate_in,cl.rate_out,cl.payout_rate,cl.payout_period,cl.can_view_failed,cl.active,cl.webhook,(select count(*) from numbers where client_id=cl.id) n from clients cl order by id").fetchall()
    return sers(rows)

@router.post("/clients", dependencies=[Depends(ui_auth)])
def clients_add(b: NewClient):
    if b.payout_period not in ("daily", "weekly", "monthly"): raise HTTPException(400, "invalid payout period")
    if len(b.login_password) < 12: raise HTTPException(400, "client login password must be at least 12 characters")
    try:
        with pool.connection() as c:
            row = c.execute("insert into clients(name,system_id,password,api_key,balance,rate_in,rate_out,payout_rate,payout_period) values(%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id", (b.name, b.system_id, b.password, secrets.token_hex(32), b.balance, b.rate_in, b.rate_out, b.payout_rate, b.payout_period)).fetchone()
            c.execute("insert into app_users(username,password_hash,role,client_id) values(%s,%s,'client',%s)", (b.login_username, hash_password(b.login_password), row["id"]))
    except Exception as ex:
        raise HTTPException(400, "client account could not be created; check unique system ID and login username") from ex
    return {"id": row["id"]}

@router.post("/clients/{cid}/failed-access", dependencies=[Depends(ui_auth)])
def failed_access(cid: int):
    with pool.connection() as c:
        c.execute("update clients set can_view_failed = not can_view_failed where id=%s", (cid,))
        return {"can_view_failed": bool(c.execute("select can_view_failed v from clients where id=%s", (cid,)).fetchone()["v"])}

@router.post("/clients/{cid}/topup", dependencies=[Depends(ui_auth)])
def topup(cid: int, b: Amount):
    with pool.connection() as c:
        r = c.execute("update clients set balance=balance+%s where id=%s returning balance", (b.amount, cid)).fetchone()
    if not r: raise HTTPException(404, "client not found")
    return {"balance": float(r["balance"])}

@router.get("/client/messages")
def client_messages(u=Depends(client_session)):
    with pool.connection() as c:
        cl = c.execute("select id,name from clients where id=%s", (u["client_id"],)).fetchone()
        rows = c.execute("select ts,direction,src,dst,body,status,charge,client_payout from messages where client_id=%s order by id desc limit 100", (u["client_id"],)).fetchall()
    return {"client": cl["name"], "rows": sers(rows)}
