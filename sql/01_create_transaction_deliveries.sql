CREATE TABLE IF NOT EXISTS public.transaction_deliveries (
    delivery_id       TEXT PRIMARY KEY,
    event_id          TEXT NOT NULL,
    account_id        TEXT NOT NULL,
    event_type        TEXT NOT NULL,
    amount_cents      BIGINT NOT NULL,
    original_event_id TEXT,
    event_at          TIMESTAMPTZ NOT NULL,
    received_at       TIMESTAMPTZ NOT NULL
);
