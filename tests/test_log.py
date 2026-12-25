import json
import random

import pytest
from psycopg.rows import dict_row

from conftest import OPERATOR, WORKER, application, request
from recourse.case import Refused, approve, list_sha256, open_case
from recourse.log import Tree, checkpoint, decision_entry, read
from recourse.worker import work
from test_case import decide, ended
from test_send import Business
from test_worker import LOOSER, STRICTER

# Published test values from the Certificate Transparency project.
LEAVES = ["", "00", "10", "2021", "3031", "40414243", "5051525354555657", "606162636465666768696a6b6c6d6e6f"]
ROOTS = {
    0: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    1: "6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d",
    2: "fac54203e7cc696cf0dfcb42c92a1d9dbaf70ad9e621f4bd8d98662f00e3c125",
    3: "aeb6bcfe274b70a14fb067a5e5578264db0fa9b51af5e0ba159158f329e06e77",
    8: "5dc9da79a70659a9ad559cb701ded9a2ab9d823aad2f4960cfe370eff4604328",
}


@pytest.mark.parametrize("size", ROOTS)
def test_root_matches_published_values(size):
    assert Tree([bytes.fromhex(leaf) for leaf in LEAVES[:size]]).root().hex() == ROOTS[size]


def kinds(conn):
    return [json.loads(entry)["kind"] for entry in read(conn)[1]]


def test_a_decision_and_its_entry_are_saved_together_or_not_at_all(client, conn):
    decide(client, 2)
    conn.execute("ALTER TABLE log ADD CONSTRAINT broken CHECK (false) NOT VALID")
    failed = client.post("/v1/decisions", json=request(application(random.Random(5))))
    assert failed.status_code == 503 and "score" not in failed.text
    conn.execute("ALTER TABLE log DROP CONSTRAINT broken")
    decide(client, 1)
    capsules = conn.cursor(row_factory=dict_row).execute("SELECT * FROM capsule ORDER BY seq").fetchall()
    assert [c["seq"] for c in capsules] == [1, 2, 3]
    assert read(conn)[1] == [decision_entry(c) for c in capsules]


def test_every_step_of_a_case_is_logged_once(client, conn):
    decide(client, 60)
    case_id = open_case(conn, OPERATOR, ended(LOOSER), "asha")
    while work(conn, WORKER, None, "w"):
        pass
    for name in ("ravi", "meera"):
        approve(conn, case_id, name, list_sha256(conn, case_id))
    business = Business()
    for _ in range(3):
        while work(conn, WORKER, business.client(), "w"):
            pass
    events = [json.loads(entry) for entry in read(conn)[1]][60:]
    owed = conn.execute("SELECT count(*) FROM remedy").fetchone()[0]
    assert [e["kind"] for e in events] == ["opened", "replayed", "replayed", "approved", "approved", *["sent"] * owed, "closed"]
    assert [e["n"] for e in events] == list(range(1, len(events) + 1))
    with pytest.raises(Refused, match="closed"):
        approve(conn, case_id, "john", list_sha256(conn, case_id))


def test_a_case_that_owes_nothing_closes_after_replay(client, conn):
    decide(client, 5)
    open_case(conn, OPERATOR, ended(STRICTER), "asha")
    while work(conn, WORKER, None, "w"):
        pass
    assert kinds(conn)[5:] == ["opened", "replayed", "closed"]


def test_no_personal_data_in_the_log(client, conn):
    decide(client, 20)
    open_case(conn, OPERATOR, ended(LOOSER), "asha")
    while work(conn, WORKER, None, "w"):
        pass
    assert "A-" not in "".join(read(conn)[1])


def test_checkpoint_is_signed_for_this_log(conn):
    log_id, _ = read(conn)
    made = checkpoint(OPERATOR, log_id, Tree([b"a"]))
    assert (made["log"], made["size"]) == (log_id, 1) and len(made["signature"]) == 88
