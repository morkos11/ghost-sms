"""Failed SMS page."""
from fastapi import APIRouter, Depends
from app.db import pool
from app.auth.deps import ui_auth
from app.ui.components import page, tbl, e, st

router = APIRouter()

FAILED = ("NO_ROUTE", "UNASSIGNED")
@router.get("/failed", dependencies=[Depends(ui_auth)])
def failed():
    """Admin only. Messages that reached the switch but whose number is not added (NO_ROUTE) or not routed to a client (UNASSIGNED)."""
    with pool.connection() as c:
        rows = c.execute("select m.*,cl.name client_name from messages m left join clients cl on cl.id=m.client_id where m.status=any(%s) order by m.id desc limit 300", (list(FAILED),)).fetchall()
        top = c.execute("select dst, status, count(*) n, max(ts) last, (array_agg(via order by ts desc))[1] via, (array_agg(source_ip order by ts desc))[1] ip from messages where status=any(%s) group by dst, status order by n desc limit 20", (list(FAILED),)).fetchall()
    why = {"NO_ROUTE": "number not added on the switch", "UNASSIGNED": "number exists but is not routed to an active client", b"NO_ROUTE": "number not added on the switch", b"UNASSIGNED": "number exists but is not routed to an active client"}
    return page("<h2>Failed SMS <small style='color:#94a3b8;font-size:13px'>admin only</small></h2><p>Messages that reached the switch but could not be delivered to any client, with the supplier channel and the IP the provider sent them from.</p><h3>Most hit numbers</h3>" + tbl(["Number", "Reason", "Count", "Last seen", "Source", "Sender IP"], [(e(r["dst"]), why[r["status"]], r["n"], r["last"].strftime("%Y-%m-%d %H:%M:%S"), e(r["via"] or "-"), e(r["ip"] or "-")) for r in top]) + "<h3>Latest</h3>" + tbl(["Time", "Client", "From", "To", "Message", "Reason", "Source", "Sender IP"], [(m["ts"].strftime("%H:%M:%S"), e(m["client_name"] or "Unassigned"), e(m["src"]), e(m["dst"]), e(m["body"]), st(m["status"]), e(m["via"] or "-"), e(m["source_ip"] or "-")) for m in rows]))
