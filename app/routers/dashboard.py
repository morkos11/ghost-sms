"""Dashboard, live feed and message log."""
from fastapi import APIRouter, Depends
from app.db import pool
from app.auth.deps import ui_auth
from app.util import ago, ser, sers

router = APIRouter(prefix="/api/ui", dependencies=[Depends(ui_auth)])

MSG_COLS = "m.id,m.ts,m.direction,m.src,m.dst,m.body,m.status,m.via,m.source_ip,m.admin_revenue,m.client_payout,coalesce(cl.name,'Unassigned') client_name,coalesce(s.name,m.via,'-') supplier_name"
MSG_FROM = "from messages m left join clients cl on cl.id=m.client_id left join suppliers s on s.name=m.via"

@router.get("/dashboard")
def dashboard():
    with pool.connection() as c:
        q = lambda s, p=(): c.execute(s, p).fetchone()["v"] or 0
        cards = {"messages": q("select count(*) v from messages"), "last_hour": q("select count(*) v from messages where ts>%s", (ago(3600),)),
                 "inbound": q("select count(*) v from messages where direction='IN'"), "outbound": q("select count(*) v from messages where direction='OUT'"),
                 "admin_revenue": float(q("select sum(admin_revenue) v from messages")), "supplier_cost": float(q("select sum(cost) v from messages")),
                 "numbers": q("select count(*) v from numbers"), "clients": q("select count(*) v from clients")}
        rows = c.execute(f"select {MSG_COLS} {MSG_FROM} order by m.id desc limit 10").fetchall()
    return {"cards": cards, "rows": sers(rows)}

@router.get("/feed")
def feed(since: int = 0):
    with pool.connection() as c:
        rows = c.execute(f"select {MSG_COLS} {MSG_FROM} where m.id>%s order by m.id desc limit 100", (since,)).fetchall()
        tot = c.execute("select count(case when ts>%s then 1 end) last60, count(case when ts>%s then 1 end) last5, count(*) total from messages", (ago(60), ago(5))).fetchone()
    out = sers(rows)
    for r in out: r["body"] = (r["body"] or "")[:80]
    return {"rows": out, "last60": tot["last60"], "last5": tot["last5"], "total": tot["total"]}

@router.get("/messages")
def messages():
    with pool.connection() as c: rows = c.execute(f"select {MSG_COLS} {MSG_FROM} order by m.id desc limit 200").fetchall()
    return sers(rows)
