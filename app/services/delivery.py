"""Per-client delivery: live SMPP session push and HTTP webhook."""
import threading
import time

SESSIONS = {}  # client_id -> list of bound SMPP handlers
SLOCK = threading.Lock()
def dispatch(client_id, webhook, mid, src, dst, body, status="DELIVERED", charge=None, over_limit=False):
    with SLOCK: sess = list(SESSIONS.get(client_id, []))
    for h in sess:
        try: h.deliver(src, dst, body, over_limit=(status == "DELIVERED_OVER_LIMIT"))
        except OSError: pass
    if webhook: threading.Thread(target=post_webhook, args=(webhook, {"id": mid, "src": src, "dst": dst, "body": body, "status": status, "charge": charge, "over_limit": over_limit}), daemon=True).start()
def post_webhook(url, payload):
    import json, urllib.request
    if isinstance(url,bytes): url=url.decode("utf-8",errors="replace")
    for delay in (0, 2, 10, 30):
        time.sleep(delay)
        try:
            req = urllib.request.Request(url, json.dumps(payload, default=str).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                if r.status < 300: return
        except Exception as ex:
            continue
