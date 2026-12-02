"""Inbound routing and billing of delivered messages."""
from app.db import pool
from app.services.caps import check_over_limit
from app.services.delivery import dispatch

def route_inbound(src, dst, body, via="http", source_ip=None):
    with pool.connection() as c:
        n = c.execute("select n.client_id,n.range_id,r.cost,r.max_per_cli_number,r.max_per_cli_range,cl.rate_in,cl.payout_rate,cl.active,cl.webhook from numbers n join ranges r on r.id=n.range_id left join clients cl on cl.id=n.client_id where n.msisdn=%s and r.active", (dst,)).fetchone()
        if not n:
            c.execute("insert into messages(direction,src,dst,body,status,via,source_ip) values('IN',%s,%s,%s,'NO_ROUTE',%s,%s)", (src,dst,body,via,source_ip)); return "NO_ROUTE"
        if not n["client_id"] or not n["active"]:
            c.execute("insert into messages(direction,src,dst,body,client_id,range_id,status,cost,via,source_ip) values('IN',%s,%s,%s,%s,%s,'UNASSIGNED',%s,%s,%s)", (src,dst,body,n["client_id"],n["range_id"],n["cost"],via,source_ip)); return "UNASSIGNED"
        over_limit=check_over_limit(c,n,src,dst)
        charge=0 if over_limit else n["rate_in"]; admin_revenue=n["rate_in"]; client_payout=0 if over_limit else n["payout_rate"]
        if not over_limit: c.execute("update clients set balance=balance-%s where id=%s",(n["rate_in"],n["client_id"]))
        status="DELIVERED_OVER_LIMIT" if over_limit else "DELIVERED"
        mid=c.execute("insert into messages(direction,src,dst,body,client_id,range_id,status,charge,admin_revenue,client_payout,cost,via,source_ip) values('IN',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id",(src,dst,body,n["client_id"],n["range_id"],status,charge,admin_revenue,client_payout,n["cost"],via,source_ip)).fetchone()["id"]
    dispatch(n["client_id"], n["webhook"].decode("utf-8",errors="replace") if isinstance(n["webhook"],bytes) else n["webhook"],mid,src,dst,body,status,charge,over_limit)
    return status
