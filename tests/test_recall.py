import csv
import json
import random
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from conftest import OPERATOR, TEST_URL, application, request, reseal
from recourse import boosted, model
from recourse.api import create_app
from recourse.clues import read
from recourse.fault import build, parse
from recourse.recall import recall, rings
from recourse.remedy import remedy
from recourse.settings import adapter
from recourse.train_mortgage import clean_models, train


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
    results = recall(conn, OPERATOR, fault(FRACTION), adapter)
    changed = {r.application_id for r in results if r.ring in ("changed", "harmed")}
    assert changed == {i for i, (live, clean) in decisions.items() if live != clean} != set()
    count = rings(results)
    assert (count["exposed"], count["touched"], count["cannot tell"]) == (67, 60, 0)


def test_if_the_right_value_is_lost_only_refused_people_need_a_specialist(decisions, conn):
    lost = "kind: lost_values\nfield: debt_to_income_ratio\nwhere: { supplier: B }"
    results = recall(conn, OPERATOR, fault(lost), adapter)
    assert {(r.original, r.ring, remedy(1, r) and remedy(1, r)[-1]) for r in results} == {
        ("denied", "cannot tell", "specialist"), ("approved", "not harmed", None),
    }
    count = rings(results)
    assert count["exposed"] == 67 == count["cannot tell"] + count["not harmed"] and count["touched"] == 0


def test_people_refused_with_every_usual_value_need_no_specialist(decisions, conn, model_body):
    names = ["<20%", "41", ">60%", None]
    lost = "kind: lost_values\nfield: debt_to_income_ratio\nwhere: { supplier: B }"
    before = recall(conn, OPERATOR, fault(lost), adapter)
    after = {r.seq: r for r in recall(conn, OPERATOR, fault(f"{lost}\nusual: {json.dumps(names)}"), adapter)}
    booster = boosted.open_model(model_body)
    people = {row["seq"]: row["inputs"] for row in read(conn, OPERATOR)}
    spared = 0
    for r in before:
        could = any(
            adapter.answer(boosted.score(booster, adapter.features(people[r.seq] | {"debt_to_income_ratio": value})), 0.5) == "approved"
            for value in names
        )
        assert after[r.seq].ring == ("cannot tell" if r.original == "denied" and could else "not harmed")
        spared += r.ring != after[r.seq].ring
    assert spared
    # A second fault is corrected first. If that cannot be done, or a value makes no sense, nobody is ruled out.
    strange = {r.seq: r.ring for r in recall(conn, OPERATOR, fault(f"{lost}\nusual: [often]"), adapter)}
    assert strange == {r.seq: r.ring for r in before}


def test_only_wrong_denials_are_harmed(client, conn):
    rng = random.Random(12)
    for i in range(100):
        client.post("/v1/decisions", json=request(application(rng), f"a-{i}"))
    stricter = recall(conn, OPERATOR, fault("kind: wrong_cutoff\ncorrection: { set_cutoff: 0.7 }"), adapter)
    looser = recall(conn, OPERATOR, fault("kind: wrong_cutoff\ncorrection: { set_cutoff: 0.3 }"), adapter)
    assert rings(stricter)["changed"] > 0 and rings(stricter)["harmed"] == 0
    assert rings(looser)["changed"] == rings(looser)["harmed"] > 0


def test_window_includes_its_start_and_excludes_its_end(client, conn):
    for i in range(3):
        client.post("/v1/decisions", json=request(application(random.Random(i)), f"a-{i}"))
    times = [at for (at,) in conn.execute("SELECT decided_at FROM capsule ORDER BY seq")]
    found = recall(conn, OPERATOR, fault("kind: wrong_cutoff\ncorrection: { set_cutoff: 0.5 }", times[0], times[2]), adapter)
    assert [r.application_id for r in found] == ["a-0", "a-1"]


@pytest.mark.parametrize(
    "change, reason",
    [
        ("UPDATE capsule SET score = score / 2 WHERE seq = 1", "score differs"),
        ("UPDATE capsule SET code_sha256 = 'old' WHERE seq = 1", "feature code changed"),
        ("UPDATE capsule SET supplier = NULL WHERE seq = 1", "supplier not recorded"),
        (lambda conn: reseal(conn, 1, lambda inputs, features: ({}, features)), "inputs cannot be corrected"),
    ],
)
def test_cannot_tell(client, conn, change, reason):
    inputs = application(random.Random(1)) | {"loan_to_value_ratio": 0.8}
    client.post("/v1/decisions", json=request(inputs, supplier="B"))
    change(conn) if callable(change) else conn.execute(change)
    (result,) = recall(conn, OPERATOR, fault(FRACTION), adapter)
    assert (result.ring, result.reason) == ("cannot tell", reason)


def test_skipping_changes_no_result_and_saves_reruns(decisions, conn, model_body, monkeypatch):
    rng = random.Random(13)
    other = train([(application(rng), rng.random() < 0.6) for _ in range(300)], rounds=10)
    current, other = model.save(conn, model_body), model.save(conn, other)
    faults = [f"kind: wrong_cutoff\ncorrection: {{ set_cutoff: {c} }}" for c in (0.5, 0.7)]
    faults += [f"kind: wrong_model\ncorrection: {{ use_model: {m} }}" for m in (current, other)]
    faults += [
        f"kind: unit_error\nfield: {field}\ncorrection: {{ multiply_by: {by} }}"
        for field in ("income", "loan_amount", "loan_to_value_ratio")
        for by in (1, 12, 0.01)
    ]
    for rest in faults:
        skipped, full = (recall(conn, OPERATOR, fault(rest), adapter, skip=skip) for skip in (True, False))
        assert [(r.seq, r.ring) for r in skipped] == [(r.seq, r.ring) for r in full]

    calls, score = [], model.score
    monkeypatch.setattr(model, "score", lambda *a: calls.append(1) or score(*a))
    recall(conn, OPERATOR, fault(FRACTION), adapter)
    assert len(calls) == 2 * 60  # original and corrected, for touched decisions only


def test_a_retrained_model_blames_only_when_all_five_agree(client, conn, model_body):
    rng = random.Random(14)
    for i in range(150):
        client.post("/v1/decisions", json=request(application(rng), f"a-{i}"))
    rows = [(a, a["loan_to_value_ratio"] + rng.gauss(0, 20) < 90) for a in (application(rng) for _ in range(300))]
    shas = [model.save(conn, body) for body in clean_models(rows)]
    assert len(set(shas)) == 5
    votes = [recall(conn, OPERATOR, fault(f"kind: wrong_model\ncorrection: {{ use_model: {sha} }}"), adapter) for sha in shas]
    together = recall(conn, OPERATOR, fault(f"kind: bad_training\ncorrection: {{ use_models: {shas} }}"), adapter)
    for result, *single in zip(together, *votes, strict=True):
        rings_seen = {r.ring for r in single}
        assert result.ring == (rings_seen.pop() if len(rings_seen) == 1 else "cannot tell")
    assert {r.ring for r in together} >= {"touched", "harmed", "cannot tell"}


def test_two_faults_on_one_person_are_repaired_together(client, conn):
    """Supplier B sends monthly income and then the cutoff is wrong too. Each person's true answer is known."""
    rng, truth = random.Random(15), {}
    everyone = [(f"a-{i}", application(rng), rng.choice("AB")) for i in range(300)]
    for person, inputs, supplier in everyone:
        truth[person] = client.post("/v1/decisions", json=request(inputs, person, supplier)).json()["answer"]
    (sha256,) = conn.execute("SELECT DISTINCT model_sha256 FROM capsule").fetchone()
    live, starts = {}, []
    with TestClient(create_app(TEST_URL, sha256, cutoff=0.7), base_url="http://127.0.0.1") as strict:
        for bank, some in ((client, everyone[:100]), (strict, everyone[100:])):
            starts.append(conn.execute("SELECT clock_timestamp()").fetchone()[0])
            for person, inputs, supplier in some:
                if supplier == "B" and inputs["loan_to_value_ratio"]:
                    inputs = inputs | {"loan_to_value_ratio": inputs["loan_to_value_ratio"] * 1.5}
                sent = request(inputs, f"live-{person}", supplier)
                live[person] = bank.post("/v1/decisions", json=sent).json()["answer"]
    unit = fault("kind: unit_error\nfield: loan_to_value_ratio\nwhere: { supplier: B }\ncorrection: { multiply_by: 0.6666666666666666 }", starts[0])
    cutoff = fault("kind: wrong_cutoff\ncorrection: { set_cutoff: 0.5 }", starts[1])
    both = build({"kind": "combined", "faults": [each.model_dump(by_alias=True) for each in (unit, cutoff)]})

    def harmed(each):
        return {r.application_id.removeprefix("live-") for r in recall(conn, OPERATOR, each, adapter) if r.ring == "harmed"}

    really = {person for person in live if (live[person], truth[person]) == ("denied", "approved")}
    assert harmed(both) == really
    assert really - harmed(unit) - harmed(cutoff)  # people that no single repair would find
    exposed = {r.application_id for r in recall(conn, OPERATOR, both, adapter)}
    assert exposed == {f"live-{person}" for person, _, supplier in everyone[:100] if supplier == "B"} | {
        f"live-{person}" for person, *_ in everyone[100:]
    }


def test_command_prints_rings_and_lists_people(decisions, tmp_path):
    now = datetime.now(timezone.utc)
    window = f"window: {{ from: {(now - timedelta(hours=1)).isoformat()}, to: {(now + timedelta(hours=1)).isoformat()} }}\n"
    (tmp_path / "fault.yaml").write_text(window + FRACTION)
    done = subprocess.run(
        [sys.executable, "-m", "recourse.recall", tmp_path / "fault.yaml", tmp_path / "results.csv"],
        env={"RECOURSE_DATABASE_URL": TEST_URL},
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    counts = dict(line.rsplit(maxsplit=1) for line in done.stdout.splitlines())
    rows = list(csv.DictReader(open(tmp_path / "results.csv")))
    assert len(rows) == int(counts["exposed"]) == 67
    assert sum(row["ring"] == "harmed" for row in rows) == int(counts["harmed"])
