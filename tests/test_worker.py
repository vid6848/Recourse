import random

import pytest

from conftest import OPERATOR, WORKER, application, request
from recourse import jobs
from recourse.case import open_case
from recourse.fault import parse
from recourse.recall import recall
from recourse.settings import adapter
from recourse.worker import replay, work
from test_case import decide, ended

LOOSER = "kind: wrong_cutoff\ncorrection: { set_cutoff: 0.3 }\n"
STRICTER = "kind: wrong_cutoff\ncorrection: { set_cutoff: 0.7 }\n"


def results(conn):
    return conn.execute("SELECT seq, ring FROM case_result ORDER BY seq").fetchall()


def test_batches_give_the_same_rings_as_one_recall(client, conn):
    decide(client, 180)
    fault = ended(LOOSER)
    open_case(conn, OPERATOR, fault, "asha")
    while work(conn, WORKER, None, "w"):
        pass
    whole = recall(conn, OPERATOR, parse(fault), adapter)
    assert results(conn) == [(r.seq, r.ring) for r in whole]
    remedies = conn.execute("SELECT seq, action FROM remedy ORDER BY seq").fetchall()
    assert remedies == [(r.seq, "reconsider") for r in whole if r.ring == "harmed"] != []


def test_a_worker_that_lost_its_claim_saves_nothing(client, conn):
    decide(client, 10)
    open_case(conn, OPERATOR, ended(LOOSER), "asha")
    old = jobs.claim(conn, "old")
    conn.execute("UPDATE job SET claim_until = now() - interval '1 second'")
    new = jobs.claim(conn, "new")
    replay(conn, WORKER, old)
    assert results(conn) == []
    replay(conn, WORKER, new)
    assert len(results(conn)) == 10


def test_wrongly_approved_people_are_listed_and_left_alone(client, conn):
    decide(client, 100)
    open_case(conn, OPERATOR, ended(STRICTER), "asha")
    while work(conn, WORKER, None, "w"):
        pass
    assert conn.execute("SELECT count(*) > 0 FROM case_result WHERE ring = 'changed'").fetchone() == (True,)
    assert conn.execute("SELECT count(*) FROM remedy").fetchone() == (0,)


@pytest.mark.parametrize("known, count", [(True, 1), (False, 3)])
def test_one_person_gets_a_remedy_once(client, conn, known, count):
    body = request(application(random.Random(1)), "same")
    for _ in range(3):
        client.post("/v1/decisions", json=body)
    conn.execute("UPDATE capsule SET code_sha256 = 'old'")  # cannot tell, so a specialist looks
    if not known:
        conn.execute("UPDATE capsule SET application_id = NULL")
    open_case(conn, OPERATOR, ended(LOOSER), "asha")
    work(conn, WORKER, None, "w")
    assert conn.execute("SELECT count(*), min(action) FROM remedy").fetchone() == (count, "specialist")
