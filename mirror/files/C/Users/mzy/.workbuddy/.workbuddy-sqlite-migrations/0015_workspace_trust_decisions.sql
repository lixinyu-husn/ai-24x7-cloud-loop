CREATE TABLE IF NOT EXISTS workspace_trust_decisions (
    workspace_key TEXT PRIMARY KEY,
    decision TEXT NOT NULL CHECK (decision IN ('trusted', 'rejected')),
    revision INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);