"""Settlements: token API and admin session API."""
from datetime import date
from fastapi import APIRouter, Depends
from app.auth.deps import admin, ui_auth
from app.services import settlements as svc

router = APIRouter()

@router.get("/api/settlements/preview", dependencies=[Depends(admin)])
def preview_token(client_id: int, period: str = "weekly", from_date: date | None = None, to_date: date | None = None): return svc.preview(client_id, period, from_date, to_date)
@router.get("/api/settlements", dependencies=[Depends(admin)])
def history_token(client_id: int): return svc.history(client_id)
@router.post("/api/settlements", dependencies=[Depends(admin)])
def pay_token(client_id: int, period: str = "weekly", from_date: date | None = None, to_date: date | None = None, admin_id: str | None = None): return svc.mark_paid(client_id, period, from_date, to_date, admin_id)

@router.get("/api/ui/settlements/preview", dependencies=[Depends(ui_auth)])
def preview_ui(client_id: int, period: str = "weekly"): return svc.preview(client_id, period)
@router.get("/api/ui/settlements", dependencies=[Depends(ui_auth)])
def history_ui(client_id: int): return svc.history(client_id)
@router.post("/api/ui/settlements", dependencies=[Depends(ui_auth)])
def pay_ui(client_id: int, period: str = "weekly"): return svc.mark_paid(client_id, period)
