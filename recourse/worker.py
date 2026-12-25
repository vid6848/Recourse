"""Do jobs until stopped. Run as many as you like.

Run: uv run python -m recourse.worker
"""
import logging
import os
import time
from dataclasses import astuple

import httpx
import psycopg

from recourse import jobs, keys, log as audit
from recourse.case import APPROVALS_NEEDED, approvals, close_finished
from recourse.fault import parse
from recourse.recall import recall
from recourse.remedy import remedy
from recourse.settings import DATABASE_URL, REMEDY_URL, adapter, secret
from recourse.vault import Vault

log = logging.getLogger(__name__)


def replay(conn, vault: Vault, job: dict):
    fault = parse(conn.execute("SELECT fault FROM recall_case WHERE id = %s", (job["case_id"],)).fetchone()[0])
    results = recall(conn, vault, fault, adapter, case_id=job["case_id"], first=job["first_seq"], last=job["last_seq"])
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
        owed = conn.execute(
            "SELECT seq, action FROM remedy WHERE case_id = %s AND seq BETWEEN %s AND %s ORDER BY seq",
            (job["case_id"], job["first_seq"], job["last_seq"]),
        ).fetchall()
        audit.append_event(
            conn, job["case_id"], "replayed", results=[[r.seq, r.ring] for r in results], owed=[list(each) for each in owed]
        )


def send(conn, business: httpx.Client, job: dict):
    if approvals(conn, job["case_id"]) < APPROVALS_NEEDED:
        log.error("case %s is not approved as it stands, so nothing is sent", job["case_id"])
        return
    unsent = conn.execute(
        "SELECT key, application_id, action, seq FROM remedy"
        " WHERE case_id = %s AND seq BETWEEN %s AND %s AND sent_at IS NULL ORDER BY seq",
        (job["case_id"], job["first_seq"], job["last_seq"]),
    ).fetchall()
    for key, application_id, action, seq in unsent:
        body = {"key": key, "application_id": application_id, "action": action}
        business.post("/remedies", json=body).raise_for_status()
        # A crash here means the remedy is sent again. The business must ignore a key it has seen.
        with conn.transaction():
            sent = conn.execute("UPDATE remedy SET sent_at = now() WHERE key = %s AND sent_at IS NULL", (key,))
            if sent.rowcount == 1:
                audit.append_event(conn, job["case_id"], "sent", seq=seq, action=action)
    jobs.finish(conn, job)


def work(conn, vault: Vault, business: httpx.Client, name: str) -> bool:
    """Do one job. False if there was none."""
    job = jobs.claim(conn, name)
    try:
        if job is None:
            close_finished(conn)
            keys.end_access(conn, vault)
        elif job["kind"] == "replay":
            replay(conn, vault, job)
        else:
            send(conn, business, job)
    except httpx.HTTPError as error:
        log.error("%s will be tried again: %s", f"job {job['id']}" if job else "ending access", error)
    return job is not None


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    name = f"worker-{os.getpid()}"
    vault = Vault(secret("RECOURSE_WORKER_TOKEN"))
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn, httpx.Client(base_url=REMEDY_URL) as business:
        while True:
            if not work(conn, vault, business, name):
                time.sleep(0.2)


if __name__ == "__main__":
    main()
