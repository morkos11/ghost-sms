import secrets
import hmac
import time
import hashlib
import base64
from app.config import SESSION_SECRET, SESSION_MAX_AGE
from app.db import pool

def make_session(uid):
    payload=f"{uid}.{int(time.time())}.{secrets.token_urlsafe(12)}"; sig=hmac.new(SESSION_SECRET,payload.encode(),hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}.{sig}".encode()).decode()
def session_user(request):
    try:
        raw=base64.urlsafe_b64decode(request.cookies.get('ghost_session','').encode()).decode(); uid,issued,nonce,sig=raw.split('.',3); payload=f"{uid}.{issued}.{nonce}"
        expect=hmac.new(SESSION_SECRET,payload.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig,expect) or time.time()-int(issued)>SESSION_MAX_AGE:return None
        with pool.connection() as c:
            row=c.execute("select * from app_users where id=%s and active",(int(uid),)).fetchone()
            if row:
                for key,val in row.items():
                    if isinstance(val,bytes): row[key]=val.decode('utf-8',errors='replace')
            return row
    except Exception:return None
