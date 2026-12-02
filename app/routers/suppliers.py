"""Suppliers."""
import threading
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from app.db import pool
from app.auth.deps import ui_auth
from app.smpp.upstream import upstream_worker
from app.util import sers

router = APIRouter(prefix="/api/ui", dependencies=[Depends(ui_auth)])

class NewSupplier(BaseModel):
    name: str
    kind: str = "http"
    host: str = ""
    port: int | None = None
    system_id: str = ""
    password: str = ""

@router.get("/suppliers")
def suppliers():
    with pool.connection() as c: rows = c.execute("select id,name,kind,host,port,system_id,active from suppliers order by id").fetchall()
    return sers(rows)

@router.post("/suppliers")
def suppliers_add(b: NewSupplier):
    with pool.connection() as c: row = c.execute("insert into suppliers(name,kind,host,port,system_id,password) values(%s,%s,%s,%s,%s,%s) returning *", (b.name, b.kind, b.host, b.port, b.system_id, b.password)).fetchone()
    if b.kind == "smpp" and b.host: threading.Thread(target=upstream_worker, args=(row,), daemon=True).start()
    return {"id": row["id"]}
