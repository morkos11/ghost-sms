"""Ranges and numbers."""
from fastapi import APIRouter, Depends, Form
from fastapi.responses import RedirectResponse
from app.db import pool
from app.auth.deps import ui_auth
from app.ui.components import page, tbl, e

router = APIRouter()

@router.get("/ranges", dependencies=[Depends(ui_auth)])
def ranges():
    with pool.connection() as c: rows = c.execute("select r.*,(select count(*) from numbers where range_id=r.id) n from ranges r order by id").fetchall()
    f = "<form method=post action=/ranges><input name=name placeholder='Range name' required><input name=country size=3 placeholder=CC><input name=prefix placeholder='Prefix' required><input name=count value=10 size=5><input name=cost value=0.005 size=6><input name=max_per_cli_number placeholder='Per-CLI/number cap' size=17><input name=max_per_cli_range placeholder='Per-CLI/range cap' size=17><button>Add range + generate numbers</button></form>"
    return page("<h2>Ranges</h2>" + f + tbl(["ID", "Name", "Country", "Prefix", "Cost/SMS", "Per-CLI/number cap", "Per-CLI/range cap", "Numbers"], [(r["id"], e(r["name"]), e(r["country"] or "-"), e(r["prefix"]), r["cost"], r["max_per_cli_number"] or "No limit", r["max_per_cli_range"] or "No limit", r["n"]) for r in rows]))
@router.post("/ranges", dependencies=[Depends(ui_auth)])
def ranges_add(name: str = Form(...), prefix: str = Form(...), country: str = Form(""), count: int = Form(0), cost: float = Form(0.005), max_per_cli_number: int | None = Form(None), max_per_cli_range: int | None = Form(None)):
    with pool.connection() as c:
        rid = c.execute("insert into ranges(name,country,prefix,cost,max_per_cli_number,max_per_cli_range) values(%s,%s,%s,%s,%s,%s) returning id", (name, country, prefix, cost,max_per_cli_number,max_per_cli_range)).fetchone()["id"]
        for i in range(min(count, 10000)): c.execute("insert into numbers(msisdn,range_id) values(%s,%s) on conflict do nothing", (f"{prefix}{1000+i}", rid))
    return RedirectResponse("/ranges", 303)
@router.get("/numbers", dependencies=[Depends(ui_auth)])
def numbers():
    with pool.connection() as c:
        rows = c.execute("select n.msisdn,r.name rn,cl.name cn from numbers n left join ranges r on r.id=n.range_id left join clients cl on cl.id=n.client_id order by n.id limit 1000").fetchall()
        opts = "<option value=''>(unassign)</option>" + "".join(f"<option value={x['id']}>{e(x['name'])}</option>" for x in c.execute("select id,name from clients"))
    return page("<h2>Numbers</h2><form method=post action=/assign><input name=range_id placeholder='Range ID' size=6><select name=client_id>" + opts + "</select><button>Route whole range to client</button></form>" + tbl(["Number", "Range", "Routed to"], [(r["msisdn"], e(r["rn"]), e(r["cn"] or "-")) for r in rows]))
@router.post("/assign", dependencies=[Depends(ui_auth)])
def assign(range_id: int = Form(...), client_id: str = Form("")):
    with pool.connection() as c: c.execute("update numbers set client_id=%s where range_id=%s", (int(client_id) if client_id else None, range_id))
    return RedirectResponse("/numbers", 303)
