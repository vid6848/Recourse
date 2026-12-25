from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from conftest import TEST_URL
from recourse import jobs


@pytest.fixture
def case_id(conn):
    return conn.execute("INSERT INTO recall_case (fault, proposed_by) VALUES ('f', 'asha') RETURNING id").fetchone()[0]


def expire(conn):
    conn.execute("UPDATE job SET claim_until = now() - interval '1 second'")


def test_jobs_cover_every_number_once(conn, case_id):
    seqs = list(range(3, 300, 2))
    jobs.add(conn, case_id, "replay", seqs)
    ranges = conn.execute("SELECT first_seq, last_seq FROM job ORDER BY id").fetchall()
    assert [s for first, last in ranges for s in seqs if first <= s <= last] == seqs


def test_two_workers_never_share_a_job(conn, case_id):
    jobs.add(conn, case_id, "replay", list(range(1, 2001)))

    def take_all(name):
        with psycopg.connect(TEST_URL, autocommit=True) as own:
            return [job["id"] for job in iter(lambda: jobs.claim(own, name), None)]

    with ThreadPoolExecutor(4) as pool:
        taken = sum(pool.map(take_all, "abcd"), [])
    assert len(taken) == len(set(taken)) == 40


def test_expired_claim_moves_on_and_the_old_worker_cannot_finish(conn, case_id):
    jobs.add(conn, case_id, "replay", [1])
    old = jobs.claim(conn, "old")
    assert jobs.claim(conn, "new") is None
    expire(conn)
    new = jobs.claim(conn, "new")
    assert new["id"] == old["id"]
    assert not jobs.finish(conn, old)
    assert jobs.finish(conn, new)
    assert not jobs.finish(conn, new)
    expire(conn)
    assert jobs.claim(conn, "third") is None
