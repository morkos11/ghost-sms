# Ghost SMS (FastAPI + PostgreSQL)
    cp .env.example .env   # set DB_PASSWORD, ADMIN_PASSWORD, SESSION_SECRET, ADMIN_TOKEN, UPSTREAM_TOKEN
    docker compose up -d --build
Ghost SMS UI: http://HOST:8000 (login with ADMIN_USERNAME / ADMIN_PASSWORD). SMPP: HOST:2775 (client system_id/password). API docs: /docs.
Agent-role users with the admin-enabled flag see only failed SMS to numbers inside ranges where they hold numbers. The client-facing `/api/my-failed` returns message, source (`via`), and status, but never supplier IP. Sender IP is admin-only in the `/failed` page and `/api/failed`.
Put TLS (Caddy/nginx) in front before exposing publicly. Not covered yet: DLR receipts, multipart SMS, per-client webhook acknowledgements, and high-load validation.


Ghost SMS range limits: on the Ranges page, optionally set maximum inbound messages per sender ID (CLI) for each individual number and for the whole range. Blank means unlimited. Messages beyond either cap are still delivered and shown to the client with status `DELIVERED_OVER_LIMIT`, an explicit over-limit flag, and a zero client charge. Admin revenue is still credited at the configured inbound rate, and supplier cost is recorded. Admin Live traffic and Messages flag these messages; they are not listed as failed because they were delivered. Limit counts include all delivered inbound messages (including over-limit ones) for that CLI and range, so once a cap is reached further messages remain over-limit. Existing databases add the nullable limit and admin-revenue columns on restart. The client-facing `/api/messages` response includes the `over_limit` boolean and zero `charge`; there is no silent suppression.


Settlements mirror the supplied `panel-fastapi` pattern: earnings are previewed by client and explicit date window, a paid settlement record snapshots the unpaid amount, and settlement history remains visible. The admin marks a displayed period paid; statements are not automatically paid or scheduled. The source's admin report uses rolling periods with Friday-to-Friday weekly summaries; Ghost SMS provides four recent Friday-to-Friday weekly summaries and also adds daily and monthly period selectors. Per-client payout schedules and rates are Ghost SMS additions. Each statement reports delivered SMS count (including zero-payout over-limit deliveries), client earnings, settled/unpaid amounts, supplier cost, admin revenue, and admin profit. The default payout rate is zero; set the client payout rate on Clients before using statements. No drop-rate filter is included.


## Admin and client logins

Set `ADMIN_USERNAME`, a unique `ADMIN_PASSWORD`, and a random `SESSION_SECRET` in `.env` before starting the app. Startup refuses an empty or known-default admin password. Passwords are stored as PBKDF2-HMAC-SHA256 hashes; browser sessions use signed, HttpOnly, SameSite cookies. Login uses a self-hosted numeric captcha and limits repeated failures per IP. Client login credentials are created with the client in the admin Clients form. API keys and SMPP system ID/password remain separate machine credentials.


## Current development note

Upstream SMPP ingest and webhook delivery passed PostgreSQL end-to-end verification on the current build. Initial commit history notes these areas were under fix before the fixes were completed.


## Project layout

    app/
      main.py            app factory, router registration, startup (DB, SMPP server, upstream workers)
      config.py          environment settings
      db.py              connection pool, schema bootstrap (schema.sql)
      schemas.py         request models
      auth/              passwords, signed sessions, login state, auth dependencies
      services/          routing, billing, caps, delivery (webhook + SMPP push), settlements
      smpp/              server.py (client binds), upstream.py (supplier ESME)
      routers/           api, auth, dashboard, clients, inventory, messages, failed, suppliers, settlements
      ui/                theme.py, components.py (page, tables, badges)
      static/style.css   admin UI stylesheet
    test_e2e.py          end-to-end test against a running instance and PostgreSQL

## Run on Windows (cmd)

No Docker needed. Tested on Linux only; the steps below are the Windows equivalents.

1. Install Python 3.11 or newer from python.org. Tick "Add python.exe to PATH". Check with `python --version`.
2. Install PostgreSQL 14 or newer from postgresql.org (EDB installer). Remember the `postgres` password you set. Default port is 5432.
3. Create the database. Open cmd and run (use the PostgreSQL bin folder if psql is not on PATH, e.g. `cd "C:\Program Files\PostgreSQL\16\bin"`):

        psql -U postgres -c "CREATE USER switch WITH PASSWORD 'YOUR_DB_PASSWORD';"
        psql -U postgres -c "CREATE DATABASE switch OWNER switch;"

   Tables are created automatically on first start.
4. In the project folder run `setup.bat`. It creates `.venv`, installs `requirements.txt`, and copies `.env.example` to `.env`.
5. Edit `.env` in Notepad. Variables:

        DATABASE_URL=postgresql://switch:YOUR_DB_PASSWORD@localhost:5432/switch
        ADMIN_USERNAME=admin
        ADMIN_PASSWORD=<unique, long; startup refuses empty or default values>
        SESSION_SECRET=<long random string>
        ADMIN_TOKEN=<token for the X-Admin API header>
        UPSTREAM_TOKEN=<token suppliers send in X-Upstream-Token>
        SMPP_PORT=2775

   `DB_PASSWORD` is only used by Docker and can be ignored on Windows. Use no spaces around `=` and no quotes.
6. Run `run.bat`.
7. Open http://localhost:8000 and sign in with ADMIN_USERNAME / ADMIN_PASSWORD. SMPP clients bind to port 2775 (SMPP_PORT). Change the web port with `set PORT=9000` before `run.bat`.
8. Windows Firewall: allow inbound TCP 8000 and 2775 if other machines need to connect. Put TLS (Caddy/nginx) in front before exposing publicly.

Stop with Ctrl+C. Run again later with `run.bat`.
