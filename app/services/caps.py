"""Per-CLI inbound caps (per number and per range)."""

def check_over_limit(c, n, src, dst):
    over_limit=False
    if n["max_per_cli_number"] is not None or n["max_per_cli_range"] is not None:
        c.execute("select pg_advisory_xact_lock(hashtextextended(%s,0))",(f"sms-limit:{n['range_id']}:{src}",))
        counts=c.execute("select count(*) filter(where dst=%s) number_count,count(*) range_count from messages where direction='IN' and status in ('DELIVERED','DELIVERED_OVER_LIMIT') and range_id=%s and src=%s",(dst,n["range_id"],src)).fetchone()
        over_limit=((n["max_per_cli_number"] is not None and counts["number_count"]>=n["max_per_cli_number"]) or (n["max_per_cli_range"] is not None and counts["range_count"]>=n["max_per_cli_range"]))
    return over_limit
