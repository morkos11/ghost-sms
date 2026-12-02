"""Upstream SMPP supplier client (ESME)."""
import socket
import struct
import threading
import time
from app.db import pool
from app.services.routing import route_inbound

def upstream_worker(sup):
    """Bind to an upstream SMPP supplier as ESME (transceiver) and ingest deliver_sm as inbound SMS. Reconnects with backoff."""
    backoff = 2
    def as_text(v): return v.decode("utf-8",errors="replace") if isinstance(v,bytes) else str(v)
    while True:
        try:
            sock = socket.create_connection((as_text(sup["host"]), sup["port"]), timeout=15); sock.settimeout(60)
            def pk(cid, st, seq, b=b""): sock.sendall(struct.pack(">IIII", 16 + len(b), cid, st, seq) + b)
            pk(9, 0, 1, as_text(sup["system_id"]).encode() + b"\0" + as_text(sup["password"]).encode() + b"\0\0\x34\0\0\0")
            last = time.time(); seq = 2
            while True:
                try:
                    h = b""
                    while len(h) < 16:
                        d = sock.recv(16 - len(h))
                        if not d: raise EOFError
                        h += d
                    ln, cid, st, sq = struct.unpack(">IIII", h)
                    if ln < 16 or ln > 65536: raise ValueError(f"bad SMPP PDU length {ln}")
                    body = b""
                    while len(body) < ln - 16:
                        part=sock.recv(ln-16-len(body))
                        if not part: raise EOFError("upstream closed mid-PDU")
                        body += part
                except socket.timeout:
                    pk(21, 0, seq); seq += 1; continue
                if cid == 0x80000009:
                    if st != 0: raise ConnectionError(f"bind rejected {st}")
                    backoff = 2
                elif cid == 5:
                    def cs(i): j = body.index(b"\0", i); return body[i:j].decode(errors="replace"), j + 1
                    _, i = cs(0); i += 2; src, i = cs(i); i += 2; dst, i = cs(i); i += 3; _, i = cs(i); _, i = cs(i); i += 4
                    text = body[i + 1:i + 1 + body[i]].decode(errors="replace")
                    route_inbound(src, dst, text, "smpp-upstream:" + as_text(sup["name"]), as_text(sup["host"])); pk(0x80000005, 0, sq, b"\0")
                elif cid == 21: pk(0x80000015, 0, sq)
        except Exception as ex:
            time.sleep(backoff); backoff = min(backoff * 2, 60)
        with pool.connection() as c:
            if not c.execute("select 1 from suppliers where id=%s and active", (sup["id"],)).fetchone(): return
def start_upstreams():
    with pool.connection() as c: sups = c.execute("select * from suppliers where kind='smpp' and active").fetchall()
    for sp in sups: threading.Thread(target=upstream_worker, args=(sp,), daemon=True).start()
