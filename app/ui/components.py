from html import escape
from fastapi.responses import HTMLResponse
from app.ui.theme import CSS, brand_icon

def page(body):
    nav = "".join(f'<a href="{u}">{t}</a>' for u, t in [("/", "Dashboard"), ("/clients", "Clients"), ("/live", "Live traffic"), ("/failed", "Failed SMS"), ("/suppliers", "Suppliers"), ("/ranges", "Ranges"), ("/numbers", "Numbers"), ("/messages", "Messages"), ("/settlements", "Settlements"), ("/simulate", "Simulator"), ("/docs", "API docs")])
    return HTMLResponse(f"<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Ghost SMS</title><style>{CSS}</style></head><body><nav><b>{brand_icon()} Ghost SMS</b>{nav}</nav><main>{body}</main></body></html>")
def tbl(head, rows): return "<table><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>"
e = lambda x: escape(x.decode("utf-8",errors="replace") if isinstance(x,bytes) else str(x))
def st(s):
    v=s.decode("utf-8",errors="replace") if isinstance(s,bytes) else str(s)
    cls="warn" if v=="DELIVERED_OVER_LIMIT" else "ok" if v in ("DELIVERED","SENT") else "bad"
    label="OVER LIMIT · CLIENT $0" if v=="DELIVERED_OVER_LIMIT" else e(v)
    return f'<span class="{cls}">{label}</span>'
