"""These need the packages for comments, and their own process, because the kind of decision is chosen at the start:

RECOURSE_DECISIONS=comments uv run --group comments pytest tests/test_comments.py
"""
import json
import random
from datetime import datetime, timedelta, timezone

import pytest

from recourse.settings import DECISIONS

if DECISIONS != "comments":
    pytest.skip("only with RECOURSE_DECISIONS=comments", allow_module_level=True)

import httpx
import torch
import yaml
from fastapi.testclient import TestClient
from pydantic import ValidationError
from safetensors.torch import save
from tokenizers import Tokenizer, models, pre_tokenizers
from transformers import BertConfig, BertForSequenceClassification

from conftest import OPERATOR, TEST_URL, WORKER
from faultlab.moderate import SCENARIOS
from recourse import case, comments, model
from recourse.api import create_app
from recourse.clues import read
from recourse.correct import correct
from recourse.fault import build, parse
from recourse.monitor import alarms
from recourse.recall import recall
from recourse.replay import replay
from recourse.theory import confirmed_by_rule
from recourse.worker import work

WORDS = ["[UNK]", *"abcdefghijklmnopqrstuvwxyz"]
WINDOW = {"from": "2026-01-01T00:00:00Z", "to": "2026-01-02T00:00:00Z"}
JOINED, _, _, SHORT = SCENARIOS


@pytest.fixture(scope="module")
def body():
    """A tiny network with random weights. Each letter is a word."""
    torch.manual_seed(1)
    config = BertConfig(vocab_size=len(WORDS), hidden_size=16, num_hidden_layers=1, num_attention_heads=2, intermediate_size=16, num_labels=6)
    network = BertForSequenceClassification(config)
    with torch.no_grad():
        network.classifier.weight *= 40
    tokenizer = Tokenizer(models.WordLevel({word: i for i, word in enumerate(WORDS)}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    weights = save({name: each.contiguous() for name, each in network.state_dict().items()})
    return comments.pack({"config.json": config.to_json_string().encode(), "model.safetensors": weights, "tokenizer.json": tokenizer.to_str().encode()})


def post(number, rng, change=lambda request: request):
    text = lambda: " ".join(rng.choices(WORDS[1:], k=rng.randint(3, 40)))  # noqa: E731
    inputs = {"reply": text(), "quote": text() if rng.random() < 0.5 else None}
    return change({"application_id": f"p-{number}", "supplier": rng.choice(["website", "app"]), "inputs": inputs})


@pytest.fixture
def client(conn, body):
    opened = comments.open_model(body)
    rng = random.Random(0)
    scores = sorted(comments.score(opened, comments.features(post(i, rng)["inputs"])) for i in range(200))
    with TestClient(create_app(TEST_URL, model.save(conn, body), cutoff=scores[100]), base_url="http://127.0.0.1") as test_client:
        yield test_client


def send(client, requests):
    replies = [client.post("/v1/decisions", json=request) for request in requests]
    assert all(reply.status_code == 201 for reply in replies)
    return {reply.json()["application_id"]: reply.json() for reply in replies}


def test_every_decision_replays_to_exactly_the_same_score(client, conn):
    rng = random.Random(1)
    sent = send(client, [post(i, rng) for i in range(100)])
    assert {each["answer"] for each in sent.values()} == {"kept", "removed"}
    assert replay(conn, OPERATOR, comments) == (100, [])


def test_the_same_parts_give_the_same_fingerprint_and_a_damaged_model_is_refused(conn, body):
    with comments.zipfile.ZipFile(comments.io.BytesIO(body)) as archive:
        files = {name: archive.read(name) for name in comments.FILES}
    assert comments.pack(files) == body
    with pytest.raises(RuntimeError):
        comments.open_model(comments.pack(files | {"model.safetensors": save({})}))


def test_the_model_never_sees_the_quoted_comment():
    assert comments.features({"reply": "a", "quote": "b"}) == ["a"]


def test_only_a_wrongly_removed_comment_is_harmed():
    assert comments.harmed("removed", "kept")
    assert not any(comments.harmed(*pair) for pair in (("kept", "removed"), ("kept", "kept"), ("removed", "removed")))


def test_the_fault_file_takes_the_quoted_comment_out_again():
    rng = random.Random(2)
    fault = build(yaml.safe_load(JOINED.fault) | {"window": WINDOW})
    hit = 0
    for i in range(200):
        right = post(i, rng)
        got = JOINED.broken(right)
        if right["supplier"] != "app":
            assert got == right
            continue
        hit += got != right
        fixed, _, _ = correct([fault], {"inputs": got["inputs"], "model_sha256": "", "cutoff": 0.5}, comments)
        assert fixed == right["inputs"]
    assert hit > 20
    with pytest.raises(ValueError):  # not joined after all, so the fault file is wrong about this one
        correct([fault], {"inputs": {"reply": "a", "quote": "b"}, "model_sha256": "", "cutoff": 0.5}, comments)


def test_faults_about_numbers_or_unknown_texts_are_refused():
    where = {"where": {"supplier": "app"}, "window": WINDOW}
    for wrong in (
        {"kind": "unit_error", "field": "reply", "correction": {"multiply_by": 2}},
        {"kind": "joined_fields", "field": "reply", "front": "reply", "separator": ""},
        {"kind": "joined_fields", "field": "title", "front": "quote", "separator": ""},
        {"kind": "cut_short", "field": "reply", "length": 0},
    ):
        with pytest.raises(ValidationError):
            build(wrong | where)


def repaired(client, conn, scenario):
    """(what the platform was told, live answers, right answers) for a fault that hits decisions 50 to 150."""
    rng = random.Random(3)
    requests = [post(i, rng) for i in range(200)]
    live = send(client, [scenario.broken(r) if 50 <= i < 150 else r for i, r in enumerate(requests)])
    times = [conn.execute("SELECT decided_at FROM capsule WHERE application_id = %s", (f"p-{i}",)).fetchone()[0] for i in (50, 150)]
    opened = comments.open_model(conn.execute("SELECT body FROM model").fetchone()[0])
    cutoff = live["p-0"]["cutoff"]
    clean = {r["application_id"]: comments.answer(comments.score(opened, comments.features(r["inputs"])), cutoff) for r in requests}
    fault = f"{scenario.fault}window: {{ from: {times[0].isoformat()}, to: {times[1].isoformat()} }}\n"
    told = {"reconsider": [], "specialist": []}

    def platform(request):
        body = json.loads(request.content)
        told[body["action"]].append(body["application_id"])
        return httpx.Response(200)

    case_id = case.open_case(conn, OPERATOR, fault, "asha")
    with httpx.Client(transport=httpx.MockTransport(platform), base_url="http://platform") as business:
        while work(conn, WORKER, business, "w"):
            pass
        for name in ("ravi", "meera"):
            case.approve(conn, case_id, name, case.list_sha256(conn, case_id))
        while work(conn, WORKER, business, "w"):
            pass
    return told, {i: each["answer"] for i, each in live.items()}, clean, parse(fault)


def test_exactly_the_wrongly_removed_comments_are_put_back(client, conn):
    told, live, clean, fault = repaired(client, conn, JOINED)
    harmed = sorted(i for i in live if comments.harmed(live[i], clean[i]))
    assert harmed and sorted(told["reconsider"]) == harmed and told["specialist"] == []
    slow, fast = (recall(conn, OPERATOR, fault, comments, skip=skip) for skip in (False, True))
    assert [(r.seq, r.ring) for r in slow] == [(r.seq, r.ring) for r in fast]


def test_a_removed_reply_that_was_cut_short_goes_to_a_specialist(client, conn):
    told, live, *_ = repaired(client, conn, SHORT)
    long = [row["application_id"] for row in read(conn, OPERATOR) if row["supplier"] == "app" and 50 < row["seq"] <= 150 and len(row["inputs"]["reply"]) >= 40]
    removed = [i for i in long if live[i] == "removed"]
    assert 0 < len(removed) < len(long) and sorted(told["specialist"]) == sorted(removed) and told["reconsider"] == []


def history(change=lambda request: request, seed=1):
    rng, rows = random.Random(seed), []
    for i in range(2000):
        request = post(i, rng, change if 800 <= i < 1400 else lambda request: request)
        removed = rng.random() < 0.1
        rows.append(request | {"seq": i + 1, "decided_at": datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=i),
                               "answer": "removed" if removed else "kept", "model_sha256": "a", "cutoff": 0.5})
    return rows


def test_the_monitor_notices_text_that_changed_and_is_quiet_otherwise():
    assert [alarms(None, history(seed=seed), comments) for seed in range(5)] == [[]] * 5
    for scenario in (JOINED, SHORT):
        rows = history(scenario.broken)
        (alarm,) = alarms(None, rows, comments)
        assert (alarm.supplier, alarm.field) == ("app", "reply length")
        assert confirmed_by_rule(rows, [], [alarm]) == []  # the rules only know mistakes about numbers


def test_odd_symbols_and_removals_are_measured():
    seen = comments.measures({"inputs": {"reply": "ab\ufffd\ufffd", "quote": None}, "answer": "removed"})
    assert seen == {"reply length": 4, "share of odd symbols": 0.5, "share removed": 1.0}
