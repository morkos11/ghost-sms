"""Environment configuration."""
import os

DSN = os.environ.get("DATABASE_URL", "postgresql://switch:switch@localhost:5432/switch")
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "change-me-admin")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
SESSION_SECRET = os.environ.get("SESSION_SECRET", ADMIN_TOKEN).encode()
SESSION_MAX_AGE = 12 * 60 * 60
UPSTREAM_TOKEN = os.environ.get("UPSTREAM_TOKEN", "change-me-upstream")
SMPP_PORT = int(os.environ.get("SMPP_PORT", 2775))
