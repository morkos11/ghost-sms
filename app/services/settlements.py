"""Settlement windows, preview and payout records."""
from datetime import date, timedelta
from decimal import Decimal
from fastapi import HTTPException
from app.db import pool
from app.util import day_start, ser, sers

def settlement_window(period: str, today: date | None = None):
    today = today or date.today()
    if period == "daily": return today, today
    if period == "monthly": return today.replace(day=1), today
    if period == "weekly":
        # Friday-to-Friday reporting, with the current Friday as the range end.
        days_since_friday = (today.weekday() - 4) % 7
        start = today - timedelta(days=days_since_friday)
        return start, start + timedelta(days=7)
    raise HTTPException(400, "period must be daily, weekly, or monthly")

def preview(client_id: int, period: str = "weekly", from_date: date | None = None, to_date: date | None = None):
    default_from, default_to = settlement_window(period)
    start = from_date or default_from; end = to_date or default_to
    if start > end: raise HTTPException(400, "from_date must not be after to_date")
    end_excl = end if period == "weekly" else end + timedelta(days=1)
    with pool.connection() as c:
        cl = c.execute("select id,name,payout_rate,payout_period from clients where id=%s", (client_id,)).fetchone()
        if not cl: raise HTTPException(404, "client not found")
        acc = c.execute("select count(*) sms_count,coalesce(sum(client_payout),0) earnings,coalesce(sum(admin_revenue-cost),0) admin_profit from messages where client_id=%s and direction='IN' and status in ('DELIVERED','DELIVERED_OVER_LIMIT') and ts >= %s and ts < %s", (client_id, day_start(start), day_start(end_excl))).fetchone()
        settled = c.execute("select coalesce(sum(amount),0) paid from settlements where client_id=%s and from_date=%s and to_date=%s and status='paid'", (client_id, start, end)).fetchone()["paid"]
    unpaid = max(Decimal(str(acc["earnings"])) - Decimal(str(settled)), Decimal(0))
    return {"client_id": client_id, "client": cl["name"], "period": period, "from_date": str(start), "to_date": str(end), "sms_count": acc["sms_count"], "earnings": float(acc["earnings"]), "settled": float(settled), "unpaid": float(unpaid), "admin_profit": float(acc["admin_profit"])}

def history(client_id: int):
    with pool.connection() as c:
        return sers(c.execute("select id,client_id,from_date,to_date,amount,currency,status,admin_id,created_at from settlements where client_id=%s order by created_at desc,id desc", (client_id,)).fetchall())

def mark_paid(client_id: int, period: str = "weekly", from_date: date | None = None, to_date: date | None = None, admin_id: str | None = None):
    p = preview(client_id, period, from_date, to_date)
    if p["unpaid"] <= 0: raise HTTPException(400, "no unpaid amount for this date range")
    with pool.connection() as c:
        row = c.execute("insert into settlements(client_id,from_date,to_date,amount,currency,admin_id,status) values(%s,%s,%s,%s,'USD',%s,'paid') returning id,client_id,from_date,to_date,amount,currency,status,admin_id,created_at", (client_id, date.fromisoformat(p["from_date"]), date.fromisoformat(p["to_date"]), p["unpaid"], admin_id)).fetchone()
    return ser(row)
