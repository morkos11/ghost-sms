"""JSON API."""
from fastapi import APIRouter, Depends, HTTPException, Request
from app.db import pool
from app.auth.deps import admin, upstream, client_auth, caller_ip
from app.schemas import Inbound, Outbound
from app.services.routing import route_inbound
from app.services.billing import send_outbound
from app.util import sers

router = APIRouter()

@router.get("/health")
def health():
    with pool.connection() as c: c.execute("select 1")
    return {"ok": True}
@router.post("/api/inbound", dependencies=[Depends(upstream)])
def api_inbound(m: Inbound, request: Request): return {"status": route_inbound(m.src, m.dst, m.body, "http", caller_ip(request))}
@router.post("/api/send")
def api_send(m: Outbound, request: Request, cl=Depends(client_auth)): return {"status": send_outbound(cl["id"], m.src, m.dst, m.body, "http", caller_ip(request))}
@router.get("/api/messages")
def api_messages(since: int = 0, limit: int = 500, cl=Depends(client_auth)):
    with pool.connection() as c:
        rows = sers(c.execute("select id,ts,direction,src,dst,body,status,charge,client_payout,(status='DELIVERED_OVER_LIMIT') over_limit from messages where client_id=%s and id>%s order by id limit %s", (cl["id"], since, min(limit, 1000))).fetchall())
        for r in rows: r["over_limit"] = bool(r["over_limit"])
        return rows
@router.get("/api/numbers")
def api_numbers(cl=Depends(client_auth)):
    with pool.connection() as c: return [r["msisdn"] for r in c.execute("select msisdn from numbers where client_id=%s", (cl["id"],))]
@router.get("/api/stats", dependencies=[Depends(admin)])
def api_stats():
    with pool.connection() as c:
        return {"by_status": {r["status"]: r["n"] for r in c.execute("select status,count(*) n from messages group by 1")},
                "revenue": float(c.execute("select coalesce(sum(admin_revenue),0) v from messages").fetchone()["v"]), "cost": float(c.execute("select coalesce(sum(cost),0) v from messages").fetchone()["v"]), "profit": float(c.execute("select coalesce(sum(admin_revenue-cost),0) v from messages").fetchone()["v"])}
@router.get("/api/my-failed")
def my_failed(limit: int = 200, cl=Depends(client_auth)):
    """Agent-role users with the admin-enabled flag see only failed SMS to numbers inside ranges where they hold numbers."""
    if not cl["can_view_failed"]: raise HTTPException(403, "Failed SMS view not enabled for this account")
    with pool.connection() as c:
        return sers(c.execute("select m.id,m.ts,m.src,m.dst,m.body,m.status,m.via from messages m where m.status in ('NO_ROUTE','UNASSIGNED') and exists (select 1 from ranges r join numbers n on n.range_id=r.id where n.client_id=%s and m.dst like r.prefix||'%%') order by m.id desc limit %s", (cl["id"], min(limit, 1000))).fetchall())
@router.get("/api/failed", dependencies=[Depends(admin)])
def api_failed(limit: int = 200):
    with pool.connection() as c: return sers(c.execute("select id,ts,src,dst,body,status,via,source_ip from messages where status in ('NO_ROUTE','UNASSIGNED') order by id desc limit %s", (min(limit, 1000),)).fetchall())
