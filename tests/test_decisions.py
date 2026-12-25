import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from conftest import OPERATOR, TEST_URL, application, request, reseal
from recourse.replay import replay
from recourse.settings import adapter


def send(client, count, seed=0):
    rng = random.Random(seed)
    responses = [client.post("/v1/decisions", json=request(application(rng))) for _ in range(count)]
    assert {r.status_code for r in responses} == {201}
    return [r.json() for r in responses]


def test_replay_is_exact_in_another_process(client):
    assert {d["answer"] for d in send(client, 100)} == {"approved", "denied"}
    result = subprocess.run(
        [sys.executable, "-m", "recourse.replay"],
        env={"RECOURSE_DATABASE_URL": TEST_URL},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "100 replayed, 100 exact" in result.stdout


def test_decision_can_be_read_back_without_inputs(client):
    made = send(client, 1)[0]
    read = client.get(f"/v1/decisions/{made['id']}")
    assert read.status_code == 200
    assert read.json() == made
    assert "inputs" not in made
    assert client.get("/v1/decisions/00000000-0000-0000-0000-000000000000").status_code == 404


def test_numbers_stay_in_order_under_concurrent_requests(client, conn):
    rng = random.Random(4)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda a: client.post("/v1/decisions", json=request(a)), [application(rng) for _ in range(80)]))
    rows = conn.execute("SELECT seq, decided_at FROM capsule ORDER BY seq").fetchall()
    assert [seq for seq, _ in rows] == list(range(1, 81))
    assert [at for _, at in rows] == sorted(at for _, at in rows)


def test_no_decision_when_it_cannot_be_saved_and_no_gap_after(client, conn):
    send(client, 2)
    conn.execute("ALTER TABLE capsule ADD CONSTRAINT broken CHECK (false) NOT VALID")
    failed = client.post("/v1/decisions", json=request(application(random.Random(5))))
    assert failed.status_code == 503
    assert "answer" not in failed.text and "score" not in failed.text
    conn.execute("ALTER TABLE capsule DROP CONSTRAINT broken")
    assert send(client, 1)[0]["seq"] == 3


@pytest.mark.parametrize(
    "change",
    [
        {"income": "80"},
        {"income": 1e300},
        {"debt_to_income_ratio": "high"},
        {"debt_to_income_ratio": "nan"},
        {"interest_rate": 5.0},
    ],
)
def test_bad_input_is_rejected(client, conn, change):
    body = application(random.Random(6)) | change
    assert client.post("/v1/decisions", json=request(body)).status_code == 422
    assert conn.execute("SELECT count(*) FROM capsule").fetchone() == (0,)


def test_application_and_supplier_are_recorded(client, conn):
    body = request(application(random.Random(8)), "loan-7", "B")
    assert client.post("/v1/decisions", json=body).json()["application_id"] == "loan-7"
    assert conn.execute("SELECT application_id, supplier FROM capsule").fetchone() == ("loan-7", "B")
    del body["supplier"]
    assert client.post("/v1/decisions", json=body).status_code == 422


def test_missing_field_is_rejected(client):
    body = application(random.Random(7))
    del body["income"]
    assert client.post("/v1/decisions", json=request(body)).status_code == 422


@pytest.mark.parametrize(
    "sql, reason",
    [
        ("UPDATE capsule SET score = score + 1e-9 WHERE seq = 2", "score differs"),
        ("UPDATE capsule SET answer = 'other' WHERE seq = 2", "answer differs"),
        ("UPDATE capsule SET code_sha256 = 'old' WHERE seq = 2", "feature code changed"),
        ("DELETE FROM capsule WHERE seq = 2", "record missing"),
        ("DELETE FROM capsule WHERE seq = 3", "record missing"),
    ],
)
def test_replay_reports_what_does_not_match(client, conn, sql, reason):
    send(client, 3)
    conn.execute(sql)
    count, problems = replay(conn, OPERATOR, adapter)
    assert [why for _, why in problems] == [reason]


def test_replay_reports_unreadable_inputs(client, conn):
    send(client, 2)
    reseal(conn, 1, lambda inputs, features: ({}, features))
    assert replay(conn, OPERATOR, adapter)[1] == [(1, "inputs cannot be read")]


def test_replay_reports_changed_model_inputs(client, conn):
    send(client, 2)
    reseal(conn, 2, lambda inputs, features: (inputs, [1]))
    assert replay(conn, OPERATOR, adapter)[1] == [(2, "model inputs differ")]
