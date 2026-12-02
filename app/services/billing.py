"""Outbound send and balance deduction."""
from app.db import pool

def send_outbound(client_id, src, dst, body, via="http", source_ip=None):
    with pool.connection() as c:
        r = c.execute("update clients set balance=balance-rate_out where id=%s and active and balance>=rate_out returning rate_out", (client_id,)).fetchone()
        st, ch = ("SENT", r["rate_out"]) if r else ("REJECTED_FUNDS", 0)
        c.execute("insert into messages(direction,src,dst,body,client_id,status,charge,admin_revenue,client_payout,via,source_ip) values('OUT',%s,%s,%s,%s,%s,%s,%s,0,%s,%s)", (src, dst, body, client_id, st, ch, ch, via, source_ip))
        return st
