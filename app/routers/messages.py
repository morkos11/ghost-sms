"""Message log and simulator."""
from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import RedirectResponse
from app.db import pool
from app.auth.deps import ui_auth, caller_ip
from app.services.routing import route_inbound
from app.ui.components import page, tbl, e, st

router = APIRouter()

@router.get("/messages", dependencies=[Depends(ui_auth)])
def messages():
    with pool.connection() as c: rows = c.execute("select m.*,cl.name client_name,s.name supplier_name from messages m left join clients cl on cl.id=m.client_id left join suppliers s on s.name=m.via order by m.id desc limit 200").fetchall()
    return page("<h2>Message log</h2>" + tbl(["Time", "Dir", "Client", "Supplier / Via", "From", "To", "Body", "Status", "Admin revenue", "Client payout"], [(m["ts"].strftime("%H:%M:%S"), e(m["direction"]), e(m["client_name"] or "Unassigned"), e(m["supplier_name"] or m["via"] or "-"), e(m["src"]), e(m["dst"]), e(m["body"][:80]), st(m["status"]), f"${m['admin_revenue']:.4f}", f"${m['client_payout']:.4f}") for m in rows]))
@router.get("/simulate", dependencies=[Depends(ui_auth)])
def sim():
    with pool.connection() as c: nums = "".join(f"<option>{r['msisdn']}</option>" for r in c.execute("select msisdn from numbers limit 500"))
    return page(f"<h2>Inbound simulator</h2><form method=post action=/simulate><input name=src value=Sender><select name=dst>{nums}</select><input name=body value='Test message 123456' size=30><button>Send inbound</button></form>")
@router.post("/simulate", dependencies=[Depends(ui_auth)])
def sim_post(request: Request, src: str = Form(...), dst: str = Form(...), body: str = Form(...)):
    route_inbound(src, dst, body, "simulator", caller_ip(request)); return RedirectResponse("/messages", 303)
