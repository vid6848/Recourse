CREATE TABLE IF NOT EXISTS model (
    sha256     text PRIMARY KEY,
    body       bytea NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- One row per decision. The decision and its capsule are the same row, so neither can exist alone.
-- json, unlike jsonb, keeps numbers exactly as written.
CREATE TABLE IF NOT EXISTS capsule (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    seq          bigint NOT NULL UNIQUE,
    decided_at   timestamptz NOT NULL,
    inputs       json NOT NULL,
    features     json NOT NULL,
    model_sha256 text NOT NULL REFERENCES model,
    code_sha256  text NOT NULL,
    cutoff       double precision NOT NULL,
    score        double precision NOT NULL,
    answer       text NOT NULL
);

-- Null only for decisions recorded before these columns existed.
ALTER TABLE capsule ADD COLUMN IF NOT EXISTS application_id text;
ALTER TABLE capsule ADD COLUMN IF NOT EXISTS supplier text;

-- A PostgreSQL sequence skips numbers after a rollback. This row does not, so a gap means a lost record.
CREATE TABLE IF NOT EXISTS capsule_counter (
    only_row boolean PRIMARY KEY DEFAULT true CHECK (only_row),
    last     bigint NOT NULL
);
INSERT INTO capsule_counter (last) VALUES (0) ON CONFLICT DO NOTHING;
