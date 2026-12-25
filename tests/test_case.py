from datetime import datetime, timedelta, timezone
import random

import pytest

from conftest import OPERATOR, application, request
from recourse.case import Refused, open_case

CUTOFF = "kind: wrong_cutoff\ncorrection: { set_cutoff: 0.3 }\n"


def ended(rest=CUTOFF, start=None, end=None):
    """A fault file whose window has just closed."""
    now = datetime.now(timezone.utc)
    return f"window: {{ from: {(start or now - timedelta(hours=1)).isoformat()}, to: {(end or now).isoformat()} }}\n{rest}"


def decide(client, count, seed=0, supplier="A"):
    rng = random.Random(seed)
    for i in range(count):
        body = request(application(rng), f"{supplier}-{i}", supplier)
        assert client.post("/v1/decisions", json=body).status_code == 201


def test_opening_splits_exposed_decisions_into_jobs(client, conn):
    decide(client, 120)
    open_case(conn, OPERATOR, ended(), " Asha ")
    assert conn.execute("SELECT proposed_by FROM recall_case").fetchone() == ("asha",)
    assert conn.execute("SELECT first_seq, last_seq FROM job ORDER BY id").fetchall() == [(1, 50), (51, 100), (101, 120)]


def test_refused_cases(client, conn):
    decide(client, 1)
    fault = ended()
    with pytest.raises(Refused, match="not ended"):
        open_case(conn, OPERATOR, ended(end=datetime.now(timezone.utc) + timedelta(minutes=1)), "asha")
    with pytest.raises(Refused, match="no recorded decision"):
        open_case(conn, OPERATOR, ended("where: { supplier: Z }\n" + CUTOFF), "asha")
    with pytest.raises(LookupError):
        open_case(conn, OPERATOR, ended(f"kind: wrong_model\ncorrection: {{ use_model: {'a' * 64} }}"), "asha")
    open_case(conn, OPERATOR, fault, "asha")
    with pytest.raises(Refused, match="already open"):
        open_case(conn, OPERATOR, fault, "ravi")
    assert conn.execute("SELECT count(*) FROM recall_case").fetchone() == (1,)
