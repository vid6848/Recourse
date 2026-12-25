"""Do jobs until stopped. Run as many as you like.

Run: uv run python -m recourse.worker
"""
import logging
import os
import time
from dataclasses import astuple

import httpx
import psycopg

from recourse import jobs
from recourse.case import APPROVALS_NEEDED, approvals
from recourse.fault import parse
from recourse.recall import recall
from recourse.remedy import remedy
from recourse.settings import DATABASE_URL, REMEDY_URL, adapter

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


def send(conn, business: httpx.Client, job: dict):
    if approvals(conn, job["case_id"]) < APPROVALS_NEEDED:
        log.error("case %s is not approved as it stands, so nothing is sent", job["case_id"])
        return
    unsent = conn.execute(
        "SELECT key, application_id, action FROM remedy"
        " WHERE case_id = %s AND seq BETWEEN %s AND %s AND sent_at IS NULL ORDER BY seq",
        (job["case_id"], job["first_seq"], job["last_seq"]),
    ).fetchall()
    for key, application_id, action in unsent:
        body = {"key": key, "application_id": application_id, "action": action}
        business.post("/remedies", json=body).raise_for_status()
        # A crash here means the remedy is sent again. The business must ignore a key it has seen.
        conn.execute("UPDATE remedy SET sent_at = now() WHERE key = %s", (key,))
    jobs.finish(conn, job)


def work(conn, business: httpx.Client, name: str) -> bool:
    """Do one job. False if there was none."""
    job = jobs.claim(conn, name)
    if job is None:
        return False
    if job["kind"] == "replay":
        replay(conn, job)
    else:
        try:
            send(conn, business, job)
        except httpx.HTTPError as error:
            log.error("job %s will be tried again: %s", job["id"], error)
    return True


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    name = f"worker-{os.getpid()}"
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn, httpx.Client(base_url=REMEDY_URL) as business:
        while True:
            if not work(conn, business, name):
                time.sleep(0.2)


if __name__ == "__main__":
    main()
