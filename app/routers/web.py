"""Serve the built Vue app (app/web) with history-mode fallback."""
from pathlib import Path
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse

WEB = Path(__file__).resolve().parent.parent / "web"
router = APIRouter()
RESERVED = ("api/", "captcha/", "docs", "redoc", "openapi.json", "health")

@router.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith(RESERVED): raise HTTPException(404, "not found")
    f = (WEB / path).resolve()
    if path and f.is_file() and WEB.resolve() in f.parents: return FileResponse(f)
    index = WEB / "index.html"
    if index.exists(): return FileResponse(index, headers={"Cache-Control": "no-store"})
    return PlainTextResponse("Web UI not built. Run: cd frontend && npm install && npm run build", status_code=503)
