"""Settlement period windows."""
from datetime import date, timedelta
from fastapi import HTTPException

def settlement_window(period: str, today: date | None = None):
    today=today or date.today()
    if period=="daily": return today,today
    if period=="monthly": return today.replace(day=1),today
    if period=="weekly":
        # Friday-to-Friday reporting, with the current Friday as the range end.
        days_since_friday=(today.weekday()-4)%7
        start=today-timedelta(days=days_since_friday)
        return start,start+timedelta(days=7)
    raise HTTPException(400,"period must be daily, weekly, or monthly")
