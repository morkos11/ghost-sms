"""Ranges and numbers."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from app.db import pool
from app.auth.deps import ui_auth
from app.util import sers

router = APIRouter(prefix="/api/ui", dependencies=[Depends(ui_auth)])

class NewRange(BaseModel):
    name: str
    prefix: str
    country: str = ""
    count: int = 0
    cost: float = 0.005
    max_per_cli_number: int | None = None
    max_per_cli_range: int | None = None

class Assign(BaseModel):
    range_id: int
    client_id: int | None = None

@router.get("/ranges")
def ranges():
    with pool.connection() as c: rows = c.execute("select r.id,r.name,r.country,r.prefix,r.cost,r.max_per_cli_number,r.max_per_cli_range,(select count(*) from numbers where range_id=r.id) n from ranges r order by id").fetchall()
    return sers(rows)

@router.post("/ranges")
def ranges_add(b: NewRange):
    with pool.connection() as c:
        rid = c.execute("insert into ranges(name,country,prefix,cost,max_per_cli_number,max_per_cli_range) values(%s,%s,%s,%s,%s,%s) returning id", (b.name, b.country, b.prefix, b.cost, b.max_per_cli_number or None, b.max_per_cli_range or None)).fetchone()["id"]
        for i in range(min(b.count, 10000)): c.execute("insert into numbers(msisdn,range_id) values(%s,%s) on conflict do nothing", (f"{b.prefix}{1000+i}", rid))
    return {"id": rid}

@router.get("/numbers")
def numbers(limit: int = 1000):
    with pool.connection() as c:
        rows = c.execute("select n.msisdn,n.range_id,r.name range_name,cl.name client_name from numbers n left join ranges r on r.id=n.range_id left join clients cl on cl.id=n.client_id order by n.id limit %s", (min(limit, 5000),)).fetchall()
    return sers(rows)

@router.post("/assign")
def assign(b: Assign):
    with pool.connection() as c: c.execute("update numbers set client_id=%s where range_id=%s", (b.client_id, b.range_id))
    return {"ok": True}
