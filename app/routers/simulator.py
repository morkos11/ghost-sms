"""Inbound simulator."""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from app.auth.deps import ui_auth, caller_ip
from app.services.routing import route_inbound

router = APIRouter(prefix="/api/ui", dependencies=[Depends(ui_auth)])

class Sim(BaseModel):
    src: str = "Sender"
    dst: str
    body: str

@router.post("/simulate")
def simulate(b: Sim, request: Request):
    return {"status": route_inbound(b.src, b.dst, b.body, "simulator", caller_ip(request))}
