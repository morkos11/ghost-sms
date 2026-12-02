"""Per-CLI inbound caps (per number and per range)."""
from app.db import lock_key

def check_over_limit(c, n, src, dst):
    over_limit = False
    if n["max_per_cli_number"] is not None or n["max_per_cli_range"] is not None:
        lock_key(c, f"sms-limit:{n['range_id']}:{src}")
        counts = c.execute("select coalesce(sum(case when dst=%s then 1 else 0 end),0) number_count,count(*) range_count from messages where direction='IN' and status in ('DELIVERED','DELIVERED_OVER_LIMIT') and range_id=%s and src=%s", (dst, n["range_id"], src)).fetchone()
        over_limit = ((n["max_per_cli_number"] is not None and counts["number_count"] >= n["max_per_cli_number"]) or (n["max_per_cli_range"] is not None and counts["range_count"] >= n["max_per_cli_range"]))
    return over_limit
