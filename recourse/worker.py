"""Do jobs until stopped. Run as many as you like.

Run: uv run python -m recourse.worker
"""
import logging
import os
import time
from dataclasses import astuple

import psycopg

from recourse import jobs
from recourse.fault import parse
from recourse.recall import recall
from recourse.remedy import remedy
from recourse.settings import DATABASE_URL, adapter

log = logging.getLogger(__name__)


def replay(conn, job: dict):
    fault = parse(conn.execute("SELECT fault FROM recall_case WHERE id = %s", (job["case_id"],)).fetchone()[0])
    results = recall(conn, fault, adapter, first=job["first_seq"], last=job["last_seq"])
    remedies = [r for r in (remedy(job["case_id"], result) for result in results) if r]
    with conn.transaction():
        if not jobs.finish(conn, job):
            log.warning("job %s was taken over, so its results are dropped", job["id"])
            return
        cursor = conn.cursor()
        cursor.executemany(
            "INSERT INTO case_result VALUES (%s, %s, %s, %s, %s, %s, %s)",
            [(job["case_id"], *astuple(result)) for result in results],
        )
        # One person may have several decisions in a case, but gets each remedy once.
        cursor.executemany(
            "INSERT INTO remedy (key, case_id, seq, application_id, action) VALUES (%s, %s, %s, %s, %s)"
            " ON CONFLICT (key) DO NOTHING",
            remedies,
        )


def work(conn, name: str) -> bool:
    """Do one job. False if there was none."""
    job = jobs.claim(conn, name)
    if job is None:
        return False
    replay(conn, job)
    return True


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    name = f"worker-{os.getpid()}"
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        while True:
            if not work(conn, name):
                time.sleep(0.2)


if __name__ == "__main__":
    main()
