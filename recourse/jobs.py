"""A job queue in PostgreSQL. A claim runs out if its worker dies, and another worker takes over."""
import os

from psycopg.rows import dict_row

BATCH = 50
# shortcut: claims are not renewed, so one batch must finish within this time. Renew them if batches grow.
CLAIM_SECONDS = float(os.environ.get("RECOURSE_CLAIM_SECONDS", "10"))


def add(conn, case_id: int, kind: str, seqs: list[int]):
    """Split sorted sequence numbers into jobs."""
    batches = [seqs[i : i + BATCH] for i in range(0, len(seqs), BATCH)]
    conn.cursor().executemany(
        "INSERT INTO job (case_id, kind, first_seq, last_seq) VALUES (%s, %s, %s, %s)"
        " ON CONFLICT DO NOTHING",
        [(case_id, kind, batch[0], batch[-1]) for batch in batches],
    )


def claim(conn, worker: str) -> dict | None:
    """Take the oldest job that is free. Two workers never get the same one."""
    return conn.cursor(row_factory=dict_row).execute(
        """
        UPDATE job
        SET claim = gen_random_uuid(), claimed_by = %s, claim_until = now() + make_interval(secs => %s)
        WHERE id = (
            SELECT id FROM job
            WHERE done_at IS NULL AND (claim_until IS NULL OR claim_until < now())
            ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED
        )
        RETURNING *
        """,
        (worker, CLAIM_SECONDS),
    ).fetchone()


def finish(conn, job: dict) -> bool:
    """Mark a job done, unless another worker has claimed it since. Call inside a transaction."""
    done = conn.execute(
        "UPDATE job SET done_at = now() WHERE id = %s AND claim = %s AND done_at IS NULL",
        (job["id"], job["claim"]),
    )
    return done.rowcount == 1
