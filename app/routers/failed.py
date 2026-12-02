"""Failed SMS (admin only)."""
from fastapi import APIRouter, Depends
from app.db import pool
from app.auth.deps import ui_auth
from app.util import sers

router = APIRouter(prefix="/api/ui", dependencies=[Depends(ui_auth)])

FAILED = ("NO_ROUTE", "UNASSIGNED")
WHY = {"NO_ROUTE": "number not added on the switch", "UNASSIGNED": "number exists but is not routed to an active client"}

@router.get("/failed")
def failed():
    """Messages that reached the switch but whose number is not added (NO_ROUTE) or not routed to a client (UNASSIGNED)."""
    with pool.connection() as c:
        rows = c.execute("select m.id,m.ts,m.src,m.dst,m.body,m.status,m.via,m.source_ip,coalesce(cl.name,'Unassigned') client_name from messages m left join clients cl on cl.id=m.client_id where m.status in ('NO_ROUTE','UNASSIGNED') order by m.id desc limit 300").fetchall()
        top = c.execute("select g.dst,g.status,g.n,g.last,(select via from messages x where x.dst=g.dst and x.status=g.status order by x.id desc limit 1) via,(select source_ip from messages x where x.dst=g.dst and x.status=g.status order by x.id desc limit 1) ip from (select dst,status,count(*) n,max(ts) last from messages where status in ('NO_ROUTE','UNASSIGNED') group by dst,status) g order by g.n desc limit 20").fetchall()
    top = sers(top)
    for t in top: t["reason"] = WHY.get(t["status"], t["status"])
    return {"top": top, "rows": sers(rows)}
