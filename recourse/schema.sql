CREATE TABLE IF NOT EXISTS model (
    sha256     text PRIMARY KEY,
    body       bytea NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- One row per decision. The decision and its capsule are the same row, so neither can exist alone.
CREATE TABLE IF NOT EXISTS capsule (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    seq          bigint NOT NULL UNIQUE,
    decided_at   timestamptz NOT NULL,
    sealed       bytea NOT NULL,  -- inputs and model inputs, encrypted with the person's key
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

-- Each key is locked by the vault. Deleting a row makes that person's records unreadable.
CREATE TABLE IF NOT EXISTS person_key (
    application_id text PRIMARY KEY,
    wrapped        text NOT NULL
);

CREATE TABLE IF NOT EXISTS recall_case (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fault       text NOT NULL UNIQUE,  -- so the same recall cannot be opened, and repaired, twice
    proposed_by text NOT NULL CHECK (proposed_by = lower(btrim(proposed_by)) AND proposed_by <> ''),
    opened_at   timestamptz NOT NULL DEFAULT now(),
    closed_at   timestamptz,
    vault_key   text,  -- unlocks this case's copies in case_key; null once replay has finished
    UNIQUE (id, proposed_by)
);

CREATE TABLE IF NOT EXISTS case_key (
    case_id        bigint NOT NULL REFERENCES recall_case,
    application_id text NOT NULL,
    wrapped        text NOT NULL,
    PRIMARY KEY (case_id, application_id)
);
CREATE INDEX IF NOT EXISTS case_key_by_person ON case_key (application_id);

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

-- Which approved case repairs each decision. The key stops two cases from repairing the same one.
CREATE TABLE IF NOT EXISTS repair (
    seq     bigint NOT NULL REFERENCES capsule (seq),
    action  text NOT NULL,
    case_id bigint NOT NULL REFERENCES recall_case,
    PRIMARY KEY (seq, action)
);
-- Cases approved before this table existed. The rings and actions are those in recourse/remedy.py.
INSERT INTO repair (seq, action, case_id)
SELECT seq, CASE ring WHEN 'harmed' THEN 'reconsider' ELSE 'specialist' END, min(case_id)
FROM case_result
WHERE ring IN ('harmed', 'cannot tell') AND case_id IN (SELECT case_id FROM job WHERE kind = 'send')
GROUP BY seq, ring
ON CONFLICT DO NOTHING;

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

-- Decisions and case events, in the order they were committed.
CREATE TABLE IF NOT EXISTS log (
    position bigint PRIMARY KEY,
    case_id  bigint,  -- null for a decision
    entry    text NOT NULL
);
CREATE INDEX IF NOT EXISTS log_by_case ON log (case_id) WHERE case_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS log_head (
    only_row boolean PRIMARY KEY DEFAULT true CHECK (only_row),
    id       uuid NOT NULL DEFAULT gen_random_uuid(),  -- so a checkpoint of one log cannot pass for another's
    last     bigint NOT NULL
);
INSERT INTO log_head (last) VALUES (0) ON CONFLICT DO NOTHING;

-- What the business says it changed, in its own words. Untrusted text: it may be vague, wrong or hostile.
CREATE TABLE IF NOT EXISTS change_note (
    id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    noted_at timestamptz NOT NULL,
    note     text NOT NULL CHECK (length(note) BETWEEN 1 AND 300)
);
