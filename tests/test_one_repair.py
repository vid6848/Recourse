"""Two cases that cover the same people must not repair them twice."""
import threading

import psycopg
import pytest

from conftest import OPERATOR, TEST_URL, WORKER
from recourse import schema
from recourse.case import Refused, approve, list_sha256, open_case, status
from recourse.evidence import export
from recourse.worker import work
from test_case import decide, ended
from test_evidence import verify  # noqa: F401  a fixture
from test_send import Business
from test_worker import LOOSER

B_ONLY = "where: { supplier: B }\n" + LOOSER


def opened(conn, fault=LOOSER, by="asha"):
    case_id = open_case(conn, OPERATOR, ended(fault), by)
    while work(conn, WORKER, None, "w"):
        pass
    return case_id


def approved(conn, case_id):
    for name in ("ravi", "meera"):
        approve(conn, case_id, name, list_sha256(conn, case_id))


def finish(conn, business):
    while work(conn, WORKER, business.client(), "w"):
        pass


def owed(conn, case_id):
    return {i for (i,) in conn.execute("SELECT application_id FROM remedy WHERE case_id = %s", (case_id,))}


def test_a_second_case_repairs_only_the_people_the_first_did_not(client, conn, verify):  # noqa: F811
    decide(client, 60, supplier="A")
    decide(client, 60, seed=1, supplier="B")
    first, second = opened(conn, B_ONLY), opened(conn)
    everyone, some = owed(conn, second), owed(conn, first)
    assert set() < some < everyone
    business = Business()
    approved(conn, first)
    with pytest.raises(Refused, match=f"{len(some)} of these repairs already belong to another case"):
        approve(conn, second, "ravi", list_sha256(conn, second))
    assert owed(conn, second) == everyone - some
    assert status(conn, second)["elsewhere"] == [{"case": first, "count": len(some)}]
    approved(conn, second)
    finish(conn, business)
    assert len(business.requests) == len(everyone)
    accepted, text = verify(export(conn, OPERATOR, second))
    assert accepted, text
    assert f"Left to case {first}, which already repairs them: {len(some)}" in text


def test_a_case_whose_people_are_all_repaired_already_closes(client, conn, verify):  # noqa: F811
    decide(client, 60)
    first, second = opened(conn), opened(conn)
    approved(conn, first)
    with pytest.raises(Refused, match="already belong"):
        approve(conn, second, "ravi", list_sha256(conn, second))
    business = Business()
    finish(conn, business)
    assert len(business.requests) == len(owed(conn, first))
    assert status(conn, second)["closed_at"] and owed(conn, second) == set()
    assert verify(export(conn, OPERATOR, second))[0]


def test_a_case_that_nobody_approved_holds_no_one_back(client, conn):
    decide(client, 60)
    opened(conn)
    second = opened(conn)
    approved(conn, second)
    assert owed(conn, second)


def test_a_vote_given_before_the_list_shrank_does_not_count(client, conn):
    decide(client, 60, supplier="A")
    decide(client, 60, seed=1, supplier="B")
    first, second = opened(conn, B_ONLY), opened(conn)
    approve(conn, second, "ravi", list_sha256(conn, second))
    approved(conn, first)
    with pytest.raises(Refused, match="already belong"):
        approve(conn, second, "meera", list_sha256(conn, second))
    approve(conn, second, "meera", list_sha256(conn, second))
    assert conn.execute("SELECT count(*) FROM job WHERE case_id = %s AND kind = 'send'", (second,)).fetchone() == (0,)


def test_two_last_votes_at_the_same_moment(client, conn):
    decide(client, 60)
    cases = [opened(conn), opened(conn)]
    for case_id in cases:
        approve(conn, case_id, "ravi", list_sha256(conn, case_id))
    start, refused = threading.Barrier(2), []

    def vote(case_id):
        with psycopg.connect(TEST_URL, autocommit=True) as own:
            seen = list_sha256(own, case_id)
            start.wait()
            try:
                approve(own, case_id, "meera", seen)
            except Refused as reason:
                refused.append(str(reason))

    votes = [threading.Thread(target=vote, args=(case_id,)) for case_id in cases]
    for each in votes:
        each.start()
    for each in votes:
        each.join()
    assert len(refused) == 1 and "already belong" in refused[0]
    assert conn.execute("SELECT count(DISTINCT case_id) FROM job WHERE kind = 'send'").fetchone() == (1,)


def test_cases_approved_before_this_rule_existed_count_too(client, conn):
    decide(client, 60)
    first, second = opened(conn), opened(conn)
    approved(conn, first)
    conn.execute("DROP TABLE repair")
    schema.create(conn)
    with pytest.raises(Refused, match="already belong"):
        approve(conn, second, "ravi", list_sha256(conn, second))


def test_a_person_with_another_wrong_decision_is_still_repaired(client, conn):
    decide(client, 60, supplier="A")
    decide(client, 60, seed=1, supplier="B")
    first, second = opened(conn, B_ONLY), opened(conn)
    (seq, person), = conn.execute("SELECT seq, application_id FROM remedy WHERE case_id = %s LIMIT 1", (first,)).fetchall()
    # the same person has a second wrong decision, which only the wider case covers
    conn.execute(
        "UPDATE case_result SET application_id = %s WHERE case_id = %s AND ring = 'harmed' AND application_id = ("
        " SELECT application_id FROM remedy WHERE case_id = %s AND application_id LIKE 'A-%%' LIMIT 1)",
        (person, second, second),
    )
    approved(conn, first)
    with pytest.raises(Refused, match="already belong"):
        approve(conn, second, "ravi", list_sha256(conn, second))
    assert person in owed(conn, second)


def test_records_without_a_person_are_matched_by_number(client, conn):
    decide(client, 60)
    first, second = opened(conn), opened(conn)
    conn.execute("UPDATE case_result SET application_id = NULL")
    conn.execute("UPDATE remedy SET application_id = NULL")
    approved(conn, first)
    with pytest.raises(Refused, match="already belong"):
        approve(conn, second, "ravi", list_sha256(conn, second))
    assert conn.execute("SELECT count(*) FROM remedy WHERE case_id = %s", (second,)).fetchone() == (0,)
