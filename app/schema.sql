CREATE TABLE IF NOT EXISTS clients(
 id SERIAL PRIMARY KEY, name TEXT NOT NULL, system_id TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
 api_key TEXT UNIQUE NOT NULL, balance NUMERIC(14,5) NOT NULL DEFAULT 0, rate_in NUMERIC(10,5) NOT NULL DEFAULT 0.01,
 rate_out NUMERIC(10,5) NOT NULL DEFAULT 0.02, webhook TEXT, active BOOLEAN NOT NULL DEFAULT true, created_at TIMESTAMPTZ DEFAULT now(), payout_period TEXT NOT NULL DEFAULT 'weekly', payout_rate NUMERIC(10,5) NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS ranges(
 id SERIAL PRIMARY KEY, name TEXT NOT NULL, country TEXT, prefix TEXT NOT NULL, cost NUMERIC(10,5) NOT NULL DEFAULT 0.005, active BOOLEAN NOT NULL DEFAULT true, max_per_cli_number INT CHECK (max_per_cli_number IS NULL OR max_per_cli_number > 0), max_per_cli_range INT CHECK (max_per_cli_range IS NULL OR max_per_cli_range > 0));
CREATE TABLE IF NOT EXISTS numbers(
 id SERIAL PRIMARY KEY, msisdn TEXT UNIQUE NOT NULL, range_id INT REFERENCES ranges(id) ON DELETE CASCADE, client_id INT REFERENCES clients(id) ON DELETE SET NULL);
CREATE TABLE IF NOT EXISTS messages(
 id BIGSERIAL PRIMARY KEY, ts TIMESTAMPTZ NOT NULL DEFAULT now(), direction TEXT NOT NULL, src TEXT, dst TEXT, body TEXT,
 client_id INT REFERENCES clients(id), range_id INT REFERENCES ranges(id), status TEXT NOT NULL,
 charge NUMERIC(10,5) NOT NULL DEFAULT 0, cost NUMERIC(10,5) NOT NULL DEFAULT 0, via TEXT, admin_revenue NUMERIC(10,5) NOT NULL DEFAULT 0, client_payout NUMERIC(10,5) NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS messages_client_id_idx ON messages(client_id, id);
CREATE INDEX IF NOT EXISTS messages_ts_idx ON messages(ts DESC);
CREATE INDEX IF NOT EXISTS numbers_client_idx ON numbers(client_id);

CREATE TABLE IF NOT EXISTS suppliers(
 id SERIAL PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'http', host TEXT, port INT, system_id TEXT, password TEXT, active BOOLEAN NOT NULL DEFAULT true);
ALTER TABLE ranges ADD COLUMN IF NOT EXISTS supplier_id INT REFERENCES suppliers(id) ON DELETE SET NULL;
ALTER TABLE clients ADD COLUMN IF NOT EXISTS can_view_failed BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS source_ip TEXT;

ALTER TABLE ranges ADD COLUMN IF NOT EXISTS max_per_cli_number INT CHECK (max_per_cli_number IS NULL OR max_per_cli_number > 0);
ALTER TABLE ranges ADD COLUMN IF NOT EXISTS max_per_cli_range INT CHECK (max_per_cli_range IS NULL OR max_per_cli_range > 0);

ALTER TABLE messages ADD COLUMN IF NOT EXISTS admin_revenue NUMERIC(10,5);
UPDATE messages SET admin_revenue=charge WHERE admin_revenue IS NULL;
ALTER TABLE messages ALTER COLUMN admin_revenue SET DEFAULT 0;
ALTER TABLE messages ALTER COLUMN admin_revenue SET NOT NULL;

ALTER TABLE clients ADD COLUMN IF NOT EXISTS payout_period TEXT NOT NULL DEFAULT 'weekly';
ALTER TABLE clients ADD COLUMN IF NOT EXISTS payout_rate NUMERIC(10,5) NOT NULL DEFAULT 0;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS client_payout NUMERIC(10,5);
UPDATE messages SET client_payout=CASE WHEN status='DELIVERED_OVER_LIMIT' THEN 0 ELSE charge END WHERE client_payout IS NULL;
ALTER TABLE messages ALTER COLUMN client_payout SET DEFAULT 0;
ALTER TABLE messages ALTER COLUMN client_payout SET NOT NULL;
CREATE TABLE IF NOT EXISTS settlements(
 id BIGSERIAL PRIMARY KEY, client_id INT NOT NULL REFERENCES clients(id), from_date DATE NOT NULL, to_date DATE NOT NULL, amount NUMERIC(14,5) NOT NULL DEFAULT 0, currency TEXT NOT NULL DEFAULT 'USD', admin_id TEXT, status TEXT NOT NULL DEFAULT 'paid', created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS settlements_client_date_idx ON settlements(client_id,to_date DESC);
