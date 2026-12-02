"""Ghost SMS: SMS routing and billing switch. FastAPI + PostgreSQL, JSON API + Vue admin UI + SMPP 3.4 server."""
import threading
from fastapi import FastAPI
from app.config import SMPP_PORT
from app.db import pool, init_db
from app.smpp.server import SMPP, SMPPServer
from app.smpp.upstream import start_upstreams
from app.routers import api, auth, dashboard, clients, inventory, failed, suppliers, simulator, settlements, web

app = FastAPI(title="Ghost SMS")
for _m in (api, auth, dashboard, clients, inventory, failed, suppliers, simulator, settlements, web):
    app.include_router(_m.router)

@app.on_event("startup")
def startup():
    pool.open(wait=True, timeout=30); init_db()
    threading.Thread(target=SMPPServer(("0.0.0.0", SMPP_PORT), SMPP).serve_forever, daemon=True).start()
    start_upstreams()
