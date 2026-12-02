"""SMPP 3.4 server for client binds."""
import secrets
import socketserver
import struct
import threading
from app.db import pool
from app.services.billing import send_outbound
from app.services.delivery import SESSIONS, SLOCK

class SMPP(socketserver.BaseRequestHandler):
    def recvn(self, n):
        b = b""
        while len(b) < n:
            d = self.request.recv(n - len(b))
            if not d: raise EOFError
            b += d
        return b
    def cstr(self, b, i): j = b.index(b"\0", i); return b[i:j].decode(errors="replace"), j + 1
    def pk(self, cid, status, seq, body=b""):
        with self.wlock: self.request.sendall(struct.pack(">IIII", 16 + len(body), cid, status, seq) + body)
    def deliver(self, src, dst, text, over_limit=False):
        if over_limit: text = "[OVER LIMIT · CLIENT EARNINGS $0] " + text
        t = text.encode()[:254]; self.seq += 1
        body = b"\0\x01\x01" + src.encode() + b"\0\x01\x01" + dst.encode() + b"\0" + b"\0\0\0\0\0\0\0\0\0" + bytes([len(t)]) + t
        self.pk(5, 0, self.seq, body)
    def finish(self):
        with SLOCK:
            for lst in SESSIONS.values():
                if self in lst: lst.remove(self)
    def handle(self):
        cl = None; self.request.settimeout(300); self.wlock = threading.Lock(); self.seq = 1000
        try:
            while True:
                ln, cid, _, seq = struct.unpack(">IIII", self.recvn(16))
                if ln < 16 or ln > 65536: return
                body = self.recvn(ln - 16) if ln > 16 else b""; resp = cid | 0x80000000
                if cid in (1, 2, 9):
                    sid, i = self.cstr(body, 0); pw, i = self.cstr(body, i)
                    with pool.connection() as c: cl = c.execute("select id from clients where system_id=%s and password=%s and active", (sid, pw)).fetchone()
                    if cl:
                        self.pk(resp, 0, seq, sid.encode() + b"\0")
                        if cid in (1, 9):
                            with SLOCK: SESSIONS.setdefault(cl["id"], []).append(self)
                    else: self.pk(resp, 0x0E, seq); return
                elif cid == 21: self.pk(resp, 0, seq)
                elif cid == 0x80000005: pass  # deliver_sm_resp from client
                elif cid == 6: self.pk(resp, 0, seq); return
                elif cid == 4 and cl:
                    _, i = self.cstr(body, 0); i += 2; src, i = self.cstr(body, i); i += 2; dst, i = self.cstr(body, i); i += 3
                    _, i = self.cstr(body, i); _, i = self.cstr(body, i); i += 4; l = body[i]; text = body[i + 1:i + 1 + l].decode(errors="replace")
                    s = send_outbound(cl["id"], src, dst, text, "smpp", self.request.getpeername()[0])
                    self.pk(resp, 0 if s == "SENT" else 0x45, seq, secrets.token_hex(4).encode() + b"\0")
                else: self.pk(resp, 3, seq)
        except (EOFError, OSError, ValueError, struct.error, IndexError): pass
class SMPPServer(socketserver.ThreadingTCPServer): allow_reuse_address = True; daemon_threads = True
