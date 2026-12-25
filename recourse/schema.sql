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

CREATE TABLE IF NOT EXISTS recall_case (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fault       text NOT NULL UNIQUE,  -- so the same recall cannot be opened, and repaired, twice
    proposed_by text NOT NULL CHECK (proposed_by = lower(btrim(proposed_by)) AND proposed_by <> ''),
    opened_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, proposed_by)
);

-- A batch of decisions to replay, or of remedies to send.
CREATE TABLE IF NOT EXISTS job (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    case_id     bigint NOT NULL REFERENCES recall_case,
    kind        text NOT NULL CHECK (kind IN ('replay', 'send')),
    first_seq   bigint NOT NULL,
    last_seq    bigint NOT NULL,
    claim       uuid,         -- new for each claim, so an old worker can be told apart
    claimed_by  text,
    claim_until timestamptz,
    done_at     timestamptz,
    UNIQUE (case_id, kind, first_seq)
);

CREATE TABLE IF NOT EXISTS case_result (
    case_id        bigint NOT NULL REFERENCES recall_case,
    seq            bigint NOT NULL REFERENCES capsule (seq),
    application_id text,
    ring           text NOT NULL,
    original       text NOT NULL,
    corrected      text,
    reason         text,
    PRIMARY KEY (case_id, seq)
);

CREATE TABLE IF NOT EXISTS remedy (
    key            text PRIMARY KEY,
    case_id        bigint NOT NULL REFERENCES recall_case,
    seq            bigint NOT NULL REFERENCES capsule (seq),
    application_id text,
    action         text NOT NULL CHECK (action IN ('reconsider', 'specialist')),
    sent_at        timestamptz
);
CREATE INDEX IF NOT EXISTS remedy_by_case ON remedy (case_id, seq);

-- The database itself refuses the proposer, an unknown case and a second vote from one person.
CREATE TABLE IF NOT EXISTS approval (
    case_id     bigint NOT NULL,
    proposed_by text NOT NULL,
    person      text NOT NULL CHECK (person = lower(btrim(person)) AND person <> ''),
    list_sha256 text NOT NULL,  -- the exact remedies this person saw
    approved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (case_id, person),
    FOREIGN KEY (case_id, proposed_by) REFERENCES recall_case (id, proposed_by),
    CHECK (person <> proposed_by)
);
