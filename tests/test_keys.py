import json
import random
import threading
import time

import httpx
import psycopg
import pytest

from conftest import OPERATOR, TEST_URL, WORKER, application, request
from recourse import keys
from recourse.case import open_case
from recourse.replay import replay
from recourse.settings import adapter
from recourse.vault import Vault
from recourse.worker import work
from test_case import CUTOFF, decide, ended


def test_nothing_readable_is_stored(client, conn):
    inputs = application(random.Random(1)) | {"income": 123.456, "loan_amount": 654321.5}
    client.post("/v1/decisions", json=request(inputs))
    (stored,) = conn.execute("SELECT capsule::text || (SELECT sealed::text) FROM capsule").fetchone()
    (raw,) = conn.execute("SELECT sealed FROM capsule").fetchone()
    for secret in ("123.456", "654321.5", "income", "loan_amount"):
        assert secret not in stored and secret.encode() not in raw


def test_one_person_has_one_key_and_people_do_not_share(client, conn):
    for person in ("a", "a", "b"):
        client.post("/v1/decisions", json=request(application(random.Random(1)), person))
    assert conn.execute("SELECT application_id FROM person_key ORDER BY 1").fetchall() == [("a",), ("b",)]
    conn.execute("UPDATE capsule SET application_id = 'b' WHERE seq = 1")
    assert replay(conn, OPERATOR, adapter)[1] == [(1, "inputs cannot be unlocked")]


def test_no_decision_when_the_vault_is_down(client, conn):
    vault = client.app.state.vault
    client.app.state.vault = Vault("x", url="http://127.0.0.1:1")
    failed = client.post("/v1/decisions", json=request(application(random.Random(2))))
    client.app.state.vault = vault
    assert failed.status_code == 503 and "vault" in failed.text
    assert "answer" not in failed.text and "score" not in failed.text
    assert conn.execute("SELECT (SELECT count(*) FROM capsule), (SELECT count(*) FROM person_key)").fetchone() == (0, 0)


def test_replay_stops_when_the_vault_is_down(client, conn):
    decide(client, 1)
    with pytest.raises(httpx.HTTPError):
        replay(conn, Vault("x", url="http://127.0.0.1:1"), adapter)


def test_destroying_a_key_makes_only_that_person_unreadable(client, conn):
    decide(client, 3)
    open_case(conn, OPERATOR, ended(CUTOFF), "asha")
    assert keys.destroy(conn, "A-1") and not keys.destroy(conn, "A-1")
    assert replay(conn, OPERATOR, adapter) == (3, [(2, "inputs cannot be unlocked")])
    work(conn, WORKER, None, "w")
    rows = conn.execute("SELECT application_id FROM case_result WHERE reason = 'inputs cannot be unlocked'").fetchall()
    assert rows == [("A-1",)]


def test_a_worker_can_unlock_only_an_open_case(client, conn):
    decide(client, 3)
    conn.execute("UPDATE capsule SET supplier = 'B' WHERE seq = 3")
    with pytest.raises(httpx.HTTPStatusError):
        replay(conn, WORKER, adapter)
    case_id = open_case(conn, OPERATOR, ended("where: { supplier: B }\n" + CUTOFF), "asha")
    assert conn.execute("SELECT application_id FROM case_key").fetchall() == [("A-2",)]
    name, wrapped = conn.execute("SELECT vault_key, wrapped FROM recall_case, case_key").fetchone()
    assert WORKER.unwrap(name, [wrapped]) != [None]
    while work(conn, WORKER, None, "w"):
        pass
    assert conn.execute("SELECT vault_key FROM recall_case WHERE id = %s", (case_id,)).fetchone() == (None,)
    assert conn.execute("SELECT count(*) FROM case_key").fetchone() == (0,)
    with pytest.raises(httpx.HTTPStatusError):
        WORKER.unwrap(name, [wrapped])


def test_a_key_destroyed_while_a_case_opens_leaves_no_copy(client, conn):
    decide(client, 1)
    case_id = open_case(conn, OPERATOR, ended(CUTOFF), "asha")
    conn.execute("DELETE FROM case_key")

    def destroy():
        with psycopg.connect(TEST_URL) as own:
            keys.destroy(own, "A-0")

    thread = threading.Thread(target=destroy)
    with conn.transaction():
        keys.share(conn, OPERATOR, case_id, ["A-0"])
        thread.start()
        time.sleep(0.3)
    thread.join()
    assert conn.execute("SELECT count(*) FROM case_key").fetchone() == (0,)


def test_a_damaged_key_is_not_an_outage(client, conn):
    decide(client, 2)
    conn.execute("UPDATE person_key SET wrapped = 'junk' WHERE application_id = 'A-0'")
    assert replay(conn, OPERATOR, adapter)[1] == [(1, "inputs cannot be unlocked")]


def test_sealed_numbers_come_back_exactly():
    key = b"k" * 32
    value = [{"income": 0.1 + 0.2, "x": None}, [1e-300, 360.0, None]]
    assert json.dumps(keys.unseal(key, keys.seal(key, value))) == json.dumps(value)
    assert keys.seal(key, value) != keys.seal(key, value)


def test_more_people_than_the_vault_takes_at_once(client, conn):
    decide(client, 500)
    assert replay(conn, OPERATOR, adapter) == (500, [])
    open_case(conn, OPERATOR, ended(CUTOFF), "asha")
    assert conn.execute("SELECT count(*) FROM case_key").fetchone() == (500,)
