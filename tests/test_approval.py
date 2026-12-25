import psycopg
import pytest

from conftest import OPERATOR, WORKER
from recourse.case import Refused, approvals, approve, list_sha256, open_case, show
from recourse.worker import work
from test_case import decide, ended
from test_worker import LOOSER, STRICTER


@pytest.fixture
def case_id(client, conn):
    decide(client, 100)
    return open_case(conn, OPERATOR, ended(LOOSER), "asha")


def replayed(conn, case_id):
    while work(conn, WORKER, None, "w"):
        pass
    return list_sha256(conn, case_id)


def send_jobs(conn):
    return conn.execute("SELECT count(*) FROM job WHERE kind = 'send'").fetchone()[0]


def test_two_different_people_must_approve(conn, case_id):
    shown = replayed(conn, case_id)
    for name in ("asha", " Asha "):
        with pytest.raises(Refused, match="proposed"):
            approve(conn, case_id, name, shown)
    assert approve(conn, case_id, "ravi", shown) == 1
    with pytest.raises(Refused, match="already"):
        approve(conn, case_id, "Ravi", shown)
    assert send_jobs(conn) == 0
    assert approve(conn, case_id, "meera", shown) == 2
    jobs = send_jobs(conn)
    assert jobs > 0
    approve(conn, case_id, "john", shown)
    assert send_jobs(conn) == jobs


def test_no_approval_before_replay_ends_or_for_another_list(conn, case_id):
    with pytest.raises(Refused, match="not finished"):
        approve(conn, case_id, "ravi", list_sha256(conn, case_id))
    replayed(conn, case_id)
    with pytest.raises(Refused, match="not the one"):
        approve(conn, case_id, "ravi", "0" * 64)


def test_changing_the_list_cancels_approvals(conn, case_id):
    shown = replayed(conn, case_id)
    approve(conn, case_id, "ravi", shown)
    conn.execute("UPDATE remedy SET action = 'specialist' WHERE key = (SELECT min(key) FROM remedy)")
    assert approvals(conn, case_id) == 0
    assert approve(conn, case_id, "meera", list_sha256(conn, case_id)) == 1
    assert send_jobs(conn) == 0
    assert approve(conn, case_id, "ravi", list_sha256(conn, case_id)) == 2
    assert send_jobs(conn) > 0


def test_the_database_refuses_the_proposer_too(conn, case_id):
    insert = "INSERT INTO approval (case_id, proposed_by, person, list_sha256) VALUES (%s, %s, %s, 'x')"
    for proposer, name in (("asha", "asha"), ("someone else", "asha"), ("asha", "Asha")):
        with pytest.raises(psycopg.errors.IntegrityError):
            conn.execute(insert, (case_id, proposer, name))


def test_nothing_to_approve(client, conn):
    decide(client, 20)
    case_id = open_case(conn, OPERATOR, ended(STRICTER), "asha")
    with pytest.raises(Refused, match="nothing"):
        approve(conn, case_id, "ravi", replayed(conn, case_id))


def test_show(conn, case_id):
    shown = replayed(conn, case_id)
    text = show(conn, case_id)
    assert shown in text and "approvals: 0 of 2" in text and "harmed: denied -> approved" in text
