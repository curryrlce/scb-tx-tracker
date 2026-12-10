CREATE TABLE IF NOT EXISTS raw_notifications (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  source VARCHAR(32) NOT NULL DEFAULT 'line_scb_connect',
  raw_message TEXT NOT NULL,
  parse_status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
  error_reason TEXT,
  received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS transactions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  raw_id UUID REFERENCES raw_notifications(id) ON DELETE SET NULL,
  tx_type VARCHAR(10) NOT NULL CHECK (tx_type IN ('INCOME', 'EXPENSE')),
  amount NUMERIC(12, 2) NOT NULL CHECK (amount >= 0),
  account_mask VARCHAR(16) NOT NULL,
  occurred_at TIMESTAMPTZ NOT NULL,
  available_balance NUMERIC(12, 2) NOT NULL,
  category VARCHAR(64) DEFAULT 'Uncategorized',
  note TEXT,
  dedup_hash VARCHAR(64) NOT NULL UNIQUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_transactions_occurred_at ON transactions (occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_transactions_tx_type ON transactions (tx_type);
