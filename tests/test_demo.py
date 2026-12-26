import socket
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn

from faultlab import demo

DATA = Path(__file__).parent.with_name("data") / "vermont.csv"


def test_a_saved_reply_is_only_used_for_the_alarms_it_was_given():
    asked = demo.SAVED["asked"]
    assert demo.saved_reply([{}, {"content": asked.replace("became 8.8", "became 8.9")}]) == demo.SAVED["reply"]
    for other in (asked.replace("income:", "loan_amount:"), "Alarms:\n\nNotes"):
        with pytest.raises(ConnectionError):
            demo.saved_reply([{}, {"content": other}])


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setattr(demo, "A_SECOND", 10_000)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    with demo.ready(str(DATA), port, desk_delay=0.01, name="recourse_demo_test") as (app, _):
        server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
        thread = threading.Thread(target=server.run)
        thread.start()
        while not server.started:
            time.sleep(0.05)
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=60) as client:
            yield client
        server.should_exit = True
        thread.join()


def until(check, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := check():
            return value
        time.sleep(0.1)
    raise TimeoutError


@pytest.mark.skipif(not DATA.exists(), reason="needs data/vermont.csv, see README")
def test_the_whole_demo_from_healthy_decisions_to_a_failed_check(web):
    def post(path, **body):
        reply = web.post(path, json=body or None)
        assert reply.is_success, reply.text
        return reply.json()

    assert web.post("/demo/send/broken").status_code == 409
    for name in ("healthy", "broken"):
        post(f"/demo/send/{name}")
        until(lambda: not web.get("/demo/state").json()["sending"])
        assert web.get("/demo/state").json()["problem"] is None
        found = post("/v1/investigations")
        assert len(found["alarms"]) == (name == "broken")

    (alarm,) = found["alarms"]
    (fault,), (by_rule,) = alarm["ai_faults"], alarm["rule_faults"]
    assert found["ai_problem"] is None and fault["correction"] == by_rule["correction"] == {"multiply_by": 12}

    path = f"/v1/cases/{post('/v1/cases', fault=fault, by='asha')['id']}"
    done = until(lambda: (now := web.get(path).json())["replayed"] == now["exposed"] and now)
    # The last healthy incomes from supplier B are 0 and 79, as low as the faulty ones. Applications arrive eight at a
    # time, so either can join the window. Multiplying the 0 changes nothing, so only the 79 also counts as touched.
    rings = done["rings"]
    assert (rings.pop("exposed") - 1053, rings.pop("touched") - 1005) in {(0, 0), (1, 0), (1, 1), (2, 1)}
    assert rings == {"changed": 410, "harmed": 409, "cannot tell": 0}
    for name in ("ravi", "meera"):
        post(f"{path}/approvals", by=name, list=done["list"])
    assert post("/demo/workers/kill")["killed"] not in web.get("/demo/state").json()["workers"]
    until(lambda: web.get(path).json()["closed_at"])

    check, edit = (path.replace("/v1", "/demo") + end for end in ("/verify", "/edit"))
    assert post(check)["accepted"]
    post(edit)
    rejected = post(check)
    assert not rejected["accepted"] and "REJECTED" in rejected["said"]
    post(edit)
    assert post(check)["accepted"]
