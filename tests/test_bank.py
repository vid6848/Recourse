import random

from conftest import application, request
from faultlab.bank import decide, empty_lab, now
from recourse import model


def test_bank_records_what_it_sends(model_body):
    rng = random.Random(21)
    with empty_lab() as conn:
        sha256 = model.save(conn, model_body)
        start = now(conn)
        answers = decide(sha256, 0.5, [request(application(rng), f"a-{i}", "B") for i in range(40)])
        rows = conn.execute(
            "SELECT application_id, answer FROM capsule WHERE decided_at > %s AND decided_at < %s",
            (start, now(conn)),
        ).fetchall()
    assert dict(rows) == answers and len(answers) == 40
