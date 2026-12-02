"""Suppliers."""
import threading
from fastapi import APIRouter, Depends, Form
from fastapi.responses import RedirectResponse
from app.db import pool
from app.auth.deps import ui_auth
from app.smpp.upstream import upstream_worker
from app.ui.components import page, tbl, e

router = APIRouter()

@router.get("/suppliers", dependencies=[Depends(ui_auth)])
def suppliers():
    with pool.connection() as c: rows = c.execute("select * from suppliers order by id").fetchall()
    f = "<form method=post action=/suppliers><input name=name placeholder=Name required><select name=kind><option>http</option><option>smpp</option></select><input name=host placeholder='SMPP host'><input name=port size=5 placeholder=port><input name=system_id placeholder=system_id><input name=password placeholder=password><button>Add supplier</button></form><p>HTTP suppliers push to <code>POST /api/inbound</code> with header <code>X-Upstream-Token</code>. SMPP suppliers are bound by the switch (restart app after adding).</p>"
    return page("<h2>Suppliers</h2>" + f + tbl(["ID", "Name", "Kind", "Host", "System ID"], [(r["id"], e(r["name"]), r["kind"], f"{e(r['host'] or '')}:{r['port'] or ''}", e(r["system_id"] or "")) for r in rows]))
@router.post("/suppliers", dependencies=[Depends(ui_auth)])
def suppliers_add(name: str = Form(...), kind: str = Form("http"), host: str = Form(""), port: str = Form(""), system_id: str = Form(""), password: str = Form("")):
    with pool.connection() as c: row = c.execute("insert into suppliers(name,kind,host,port,system_id,password) values(%s,%s,%s,%s,%s,%s) returning *", (name, kind, host, int(port) if port else None, system_id, password)).fetchone()
    if kind == "smpp" and host: threading.Thread(target=upstream_worker, args=(row,), daemon=True).start()
    return RedirectResponse("/suppliers", 303)
