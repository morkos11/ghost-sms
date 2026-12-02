import threading

CAPTCHAS = {}
LOGIN_FAILURES = {}
LOGIN_LOCK = threading.Lock()
