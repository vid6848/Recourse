import json

import pytest

from conftest import WORKER
from recourse.case import show
from recourse.fault import parse
from recourse.worker import work
from test_case import decide, ended
from test_send import Business
from test_worker import LOOSER


def open_case(client, by="asha", rest=LOOSER):
    fault = parse(ended(rest)).model_dump(mode="json", by_alias=True)
    return client.post("/v1/cases", json={"fault": fault, "by": by})


def replay(conn):
    while work(conn, WORKER, None, "w"):
        pass


@pytest.fixture
def case_id(client, conn):
    decide(client, 100)
    return open_case(client).json()["id"]


def test_a_case_runs_from_opening_to_closing(client, conn, case_id):
    path = f"/v1/cases/{case_id}"
    before = client.get(path).json()
    assert (before["exposed"], before["replayed"], before["closed_at"]) == (100, 0, None)
    replay(conn)
    after = client.get(path).json()
    assert after["replayed"] == after["rings"]["exposed"] == 100
    assert after["rings"]["harmed"] == after["remedies"][0]["owed"] > 0
    assert f"reconsider: 0 of {after['rings']['harmed']} sent" in show(conn, case_id)
    for count, name in enumerate(("ravi", "meera"), 1):
        reply = client.post(f"{path}/approvals", json={"by": name, "list": after["list"]})
        assert (reply.status_code, reply.json()) == (201, {"approvals": count})
    while work(conn, WORKER, Business().client(), "w"):
        pass
    end = client.get(path).json()
    assert end["approved_by"] == ["ravi", "meera"] and end["closed_at"]
    assert end["remedies"][0]["sent"] == end["remedies"][0]["owed"]
    assert client.get("/v1/overview").json()["cases"][0]["closed_at"] == end["closed_at"]


def test_evidence_is_only_for_closed_cases(client, conn, case_id):
    assert client.get(f"/v1/cases/{case_id}/evidence").status_code == 409
    size = client.get("/v1/log/checkpoint").json()["size"]
    replay(conn)
    shown = client.get(f"/v1/cases/{case_id}").json()["list"]
    for name in ("ravi", "meera"):
        client.post(f"/v1/cases/{case_id}/approvals", json={"by": name, "list": shown})
    while work(conn, WORKER, Business().client(), "w"):
        pass
    evidence = client.get(f"/v1/cases/{case_id}/evidence", params={"since": size}).json()
    assert evidence["case"] == case_id and evidence["since"]["size"] == size
    assert client.get("/v1/log/key").text


def test_the_rules_hold_over_the_web(client, conn, case_id):
    path = f"/v1/cases/{case_id}"

    def refusal(by, shown):
        reply = client.post(f"{path}/approvals", json={"by": by, "list": shown})
        return reply.status_code, reply.json()["detail"]

    assert refusal("ravi", client.get(path).json()["list"]) == (409, "replay has not finished")
    replay(conn)
    shown = client.get(path).json()["list"]
    assert refusal(" Asha ", shown) == (409, "the person who proposed a case cannot approve it")
    assert refusal("ravi", "0" * 64) == (409, "the list is not the one you were shown")
    client.post(f"{path}/approvals", json={"by": "ravi", "list": shown})
    assert refusal("Ravi", shown) == (409, "this person has already approved")
    assert client.post("/v1/cases", json={"by": " ", "fault": {}}).status_code == 422
    assert client.get("/v1/cases/99").status_code == 404


def test_replies_hold_no_application_ids(client, conn, case_id):
    replay(conn)
    decide(client, 700, supplier="B")  # enough for the monitor
    people = [row[0] for row in conn.execute("SELECT DISTINCT application_id FROM capsule")]
    replies = [client.get("/v1/overview"), client.get(f"/v1/cases/{case_id}"), client.post("/v1/investigations")]
    assert [reply.status_code for reply in replies] == [200, 200, 200]
    text = json.dumps([reply.json() for reply in replies])
    assert not [person for person in people if f'"{person}"' in text]


def test_opening_a_case_does_not_hold_up_decisions(client, conn, monkeypatch):
    from recourse import keys

    decide(client, 5)
    share = keys.share

    def slow_share(*args):
        conn.execute("SELECT 1 FROM capsule_counter FOR UPDATE NOWAIT")  # what every decision has to lock
        share(*args)

    monkeypatch.setattr(keys, "share", slow_share)
    assert open_case(client).status_code == 201


def test_leaving_a_change_alone_needs_a_reason_and_is_logged(client, conn, case_id):
    said = {"by": "asha", "change": "The cutoff changed from 0.5 to 0.65", "reason": "The committee approved it"}
    assert client.post("/v1/dismissals", json=said | {"reason": " "}).status_code == 422
    before = client.get("/v1/log/checkpoint").json()["size"]
    assert client.post("/v1/dismissals", json=said).status_code == 201
    assert client.get("/v1/log/checkpoint").json()["size"] == before + 1
    assert client.get("/v1/overview").json()["dismissed"] == [{"kind": "dismissed"} | said]
    replay(conn)
    shown = client.get(f"/v1/cases/{case_id}").json()["list"]
    for name in ("ravi", "meera"):
        client.post(f"/v1/cases/{case_id}/approvals", json={"by": name, "list": shown})
    while work(conn, WORKER, Business().client(), "w"):
        pass
    assert client.get(f"/v1/cases/{case_id}/evidence").status_code == 200  # the extra entry does not upset the proof


def test_other_websites_are_refused(client):
    body = {"by": "asha", "fault": {}}
    assert client.post("/v1/cases", json=body, headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert client.get("/v1/overview", headers={"host": "evil.example"}).status_code == 400
    assert client.get("/v1/overview", headers={"sec-fetch-site": "cross-site"}).status_code == 200
