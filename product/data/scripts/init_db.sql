-- StreamMind Ultra – PostgreSQL init script
-- Runs once when the Postgres container is first created.

CREATE TABLE IF NOT EXISTS events (
    id          BIGSERIAL PRIMARY KEY,
    user_id     VARCHAR(64)  NOT NULL,
    item_id     INTEGER      NOT NULL,
    event_type  VARCHAR(32)  NOT NULL,
    rating      FLOAT,
    metadata    JSONB,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_events_user_id  ON events (user_id);
CREATE INDEX IF NOT EXISTS idx_events_item_id  ON events (item_id);
CREATE INDEX IF NOT EXISTS idx_events_created  ON events (created_at DESC);

CREATE TABLE IF NOT EXISTS ab_experiment_results (
    id              BIGSERIAL PRIMARY KEY,
    experiment_name VARCHAR(128) NOT NULL,
    variant         VARCHAR(64)  NOT NULL,
    user_id         VARCHAR(64)  NOT NULL,
    event_type      VARCHAR(32)  NOT NULL,
    item_id         INTEGER,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ab_experiment ON ab_experiment_results (experiment_name, variant);
