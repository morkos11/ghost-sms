import secrets
import hmac
import hashlib
import base64

def hash_password(password):
    salt=secrets.token_bytes(16); rounds=310000
    digest=hashlib.pbkdf2_hmac('sha256',password.encode(),salt,rounds)
    return f"pbkdf2_sha256${rounds}${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(digest).decode()}"
def verify_password(password, encoded):
    try:
        if isinstance(encoded,bytes): encoded=encoded.decode('ascii')
        alg,rounds,salt,digest=encoded.split('$'); candidate=hashlib.pbkdf2_hmac('sha256',password.encode(),base64.urlsafe_b64decode(salt),int(rounds))
        return alg=='pbkdf2_sha256' and hmac.compare_digest(candidate,base64.urlsafe_b64decode(digest))
    except Exception:return False
