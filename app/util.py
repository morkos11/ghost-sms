"""Small helpers shared by routers: UTC time, JSON-safe rows."""
from datetime import datetime, date, timezone, timedelta
from decimal import Decimal

TS_KEYS = {"ts", "created_at", "last"}

def now(): return datetime.now(timezone.utc)
def ago(seconds): return now() - timedelta(seconds=seconds)
def day_start(d): return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)

def iso(v):
    if v is None: return None
    if isinstance(v, datetime):
        return (v if v.tzinfo else v.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(v, date): return v.isoformat()
    s = str(v)
    return s.replace(" ", "T") + "Z" if len(s) > 10 else s

def ser(row):
    """Make one DB row JSON-friendly: datetimes to ISO UTC, Decimal to float, bytes to text."""
    if row is None: return None
    out = {}
    for k, v in row.items():
        if k in TS_KEYS or isinstance(v, (datetime, date)): v = iso(v)
        elif isinstance(v, Decimal): v = float(v)
        elif isinstance(v, bytes): v = v.decode("utf-8", errors="replace")
        out[k] = v
    return out

def sers(rows): return [ser(r) for r in rows]
