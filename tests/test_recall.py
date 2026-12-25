import random
from datetime import datetime, timedelta, timezone

import pytest

from conftest import application, request
from recourse import model
from recourse.fault import parse
from recourse.recall import recall, rings
from recourse.settings import adapter
from recourse.train_mortgage import train


def fault(rest, start=None, end=None):
    now = datetime.now(timezone.utc)
    start, end = start or now - timedelta(hours=1), end or now + timedelta(hours=1)
    return parse(f"window: {{ from: {start.isoformat()}, to: {end.isoformat()} }}\n{rest}")


FRACTION = "kind: unit_error\nfield: loan_to_value_ratio\nwhere: { supplier: B }\ncorrection: { multiply_by: 100 }"


@pytest.fixture
def decisions(client):
    """200 decisions. Supplier B sends loan-to-value as a fraction, or not at all."""
    rng = random.Random(11)
    truth = {}
    for i in range(200):
        inputs, supplier = application(rng), "B" if i % 3 == 0 else "A"
        if i % 30 == 0:
            inputs["loan_to_value_ratio"] = None
        clean = client.post("/v1/decisions", json=request(inputs, f"clean-{i}")).json()["answer"]
        if supplier == "B" and inputs["loan_to_value_ratio"]:
            inputs["loan_to_value_ratio"] /= 100
        sent = client.post("/v1/decisions", json=request(inputs, f"live-{i}", supplier)).json()
        truth[f"live-{i}"] = (sent["answer"], clean)
    return truth


def test_rings_match_a_clean_run(decisions, conn):
    results = recall(conn, fault(FRACTION), adapter)
    changed = {r.application_id for r in results if r.ring in ("changed", "harmed")}
    assert changed == {i for i, (live, clean) in decisions.items() if live != clean} != set()
    count = rings(results)
    assert (count["exposed"], count["touched"], count["cannot tell"]) == (67, 60, 0)


def test_only_wrong_denials_are_harmed(client, conn):
    rng = random.Random(12)
    for i in range(100):
        client.post("/v1/decisions", json=request(application(rng), f"a-{i}"))
    stricter = recall(conn, fault("kind: wrong_cutoff\ncorrection: { set_cutoff: 0.7 }"), adapter)
    looser = recall(conn, fault("kind: wrong_cutoff\ncorrection: { set_cutoff: 0.3 }"), adapter)
    assert rings(stricter)["changed"] > 0 and rings(stricter)["harmed"] == 0
    assert rings(looser)["changed"] == rings(looser)["harmed"] > 0


def test_window_includes_its_start_and_excludes_its_end(client, conn):
    for i in range(3):
        client.post("/v1/decisions", json=request(application(random.Random(i)), f"a-{i}"))
    times = [at for (at,) in conn.execute("SELECT decided_at FROM capsule ORDER BY seq")]
    found = recall(conn, fault("kind: wrong_cutoff\ncorrection: { set_cutoff: 0.5 }", times[0], times[2]), adapter)
    assert [r.application_id for r in found] == ["a-0", "a-1"]


@pytest.mark.parametrize(
    "sql, reason",
    [
        ("UPDATE capsule SET score = score / 2 WHERE seq = 1", "score differs"),
        ("UPDATE capsule SET code_sha256 = 'old' WHERE seq = 1", "feature code changed"),
        ("UPDATE capsule SET supplier = NULL WHERE seq = 1", "supplier not recorded"),
        ("UPDATE capsule SET inputs = '{}' WHERE seq = 1", "inputs cannot be corrected"),
    ],
)
def test_cannot_tell(client, conn, sql, reason):
    inputs = application(random.Random(1)) | {"loan_to_value_ratio": 0.8}
    client.post("/v1/decisions", json=request(inputs, supplier="B"))
    conn.execute(sql)
    (result,) = recall(conn, fault(FRACTION), adapter)
    assert (result.ring, result.reason) == ("cannot tell", reason)
