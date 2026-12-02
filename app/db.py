"""PostgreSQL connection pool and schema bootstrap."""
from pathlib import Path
from psycopg_pool import ConnectionPool
from psycopg.rows import dict_row
from app.config import DSN, ADMIN_USERNAME, ADMIN_PASSWORD
from app.auth.passwords import hash_password

pool = ConnectionPool(DSN, min_size=2, max_size=20, kwargs={"row_factory": dict_row}, open=False)

def lock_key(c, key):
    """Serialise concurrent work on one key inside the current transaction."""
    c.execute("select pg_advisory_xact_lock(hashtextextended(%s,0))", (key,))

def init_db():
    with pool.connection() as c:
        c.execute(Path(__file__).with_name("schema.sql").read_text())
        c.execute("CREATE TABLE IF NOT EXISTS app_users(id BIGSERIAL PRIMARY KEY,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('admin','client')),client_id INT REFERENCES clients(id) ON DELETE CASCADE,active BOOLEAN NOT NULL DEFAULT true,created_at TIMESTAMPTZ NOT NULL DEFAULT now())")
        c.execute("CREATE INDEX IF NOT EXISTS app_users_client_idx ON app_users(client_id)")
        if not ADMIN_PASSWORD or ADMIN_PASSWORD in ("change-me-admin", "admin", "password") or ADMIN_PASSWORD.startswith("replace-with"):
            raise RuntimeError("Set a unique ADMIN_PASSWORD in the environment before starting Ghost SMS")
        c.execute("INSERT INTO app_users(username,password_hash,role) VALUES(%s,%s,'admin') ON CONFLICT(username) DO UPDATE SET password_hash=excluded.password_hash,active=true", (ADMIN_USERNAME, hash_password(ADMIN_PASSWORD)))
