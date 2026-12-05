CREATE TABLE IF NOT EXISTS analytics.analytics_events
(
    event_id String,
    project_id UInt64,
    occurred_at DateTime64(3, 'UTC'),
    event_type LowCardinality(String),
    status LowCardinality(String),
    model LowCardinality(String) DEFAULT '',
    duration_ms UInt64 DEFAULT 0,
    attempts UInt32 DEFAULT 0,
    findings UInt32 DEFAULT 0,
    conflicts UInt32 DEFAULT 0
)
ENGINE = ReplacingMergeTree
PARTITION BY toYYYYMM(occurred_at)
ORDER BY (project_id, occurred_at, event_id);
