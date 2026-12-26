"""Record the demo's real replies, for the website that plays them back.

Run: uv run python -m faultlab.record data/vermont.csv

It runs the whole demo twice at the same time, once undisturbed and once with a worker killed while the repairs go out.
Both use databases of their own.
"""
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import httpx
import uvicorn

from faultlab import demo
from recourse.settings import secret

FOLDER = Path(__file__).parent.with_name("console") / "recording"
KILL_AFTER = 100  # repairs sent
EVERY = 0.25  # seconds between two looks at the server


def watch(look, finished) -> list[dict]:
    """What the server said over time, with the milliseconds since the start. Repeats are left out."""
    frames, started = [], time.monotonic()
    while True:
        seen = look()
        if not frames or seen != {name: value for name, value in frames[-1].items() if name != "at"}:
            frames.append({"at": round((time.monotonic() - started) * 1000), **seen})
        if finished(seen):
            return frames
        if time.monotonic() - started > 120:
            raise TimeoutError("the demo stopped moving")
        time.sleep(EVERY)


def play(web: httpx.Client, crash: bool) -> tuple[dict, str, str]:
    """Click through the demo once. Returns the recording, the evidence file and the public key."""

    def get(path):
        return web.get(path).raise_for_status().json()

    def post(path, **body):
        started = time.monotonic()
        reply = web.post(path, json=body or None).raise_for_status().json()
        return reply, round((time.monotonic() - started) * 1000)

    def arriving():
        state = get("/demo/state")
        assert state["problem"] is None, state["problem"]
        return {"sending": state["sending"], "sent": state["sent"], "answers": get("/v1/overview")["answers"]}

    run = {"of": get("/demo/state")["of"], "batches": {}, "found": {}}
    for name in ("healthy", "broken"):
        post(f"/demo/send/{name}")
        run["batches"][name] = watch(arriving, lambda seen: not seen["sending"])
        report, took = post("/v1/investigations")
        run["found"][name] = {"took": took, "report": report}

    (alarm,) = run["found"]["broken"]["report"]["alarms"]
    (fault,) = alarm["ai_faults"]
    path = f"/v1/cases/{post('/v1/cases', fault=fault, by='asha')[0]['id']}"

    def looking():
        # The workers first: one that dies in between then still shows as alive, never the other way round.
        workers = get("/demo/state")["workers"]
        return {"workers": workers, "case": get(path)}

    run["replay"] = watch(looking, lambda seen: seen["case"]["replayed"] == seen["case"]["exposed"])
    for name in ("ravi", "meera"):
        post(f"{path}/approvals", by=name, list=run["replay"][-1]["case"]["list"])

    def repaired(seen):
        return sum(remedy["sent"] for remedy in seen["case"]["remedies"])

    if crash:
        watch(looking, lambda seen: repaired(seen) >= KILL_AFTER)
        killed, _ = post("/demo/workers/kill")
        assert killed["in_the_middle_of_a_job"]
        run["killed"] = killed
    run["repair"] = watch(looking, lambda seen: seen["case"]["closed_at"])
    if crash:
        post("/demo/workers/start")
        (run["started"],) = set(get("/demo/state")["workers"]) - set(run["repair"][-1]["workers"])

    evidence, key = web.get(f"{path}/evidence").raise_for_status().text, web.get("/v1/log/key").raise_for_status().text
    check, edit = (path.replace("/v1", "/demo") + end for end in ("/verify", "/edit"))
    run["accepted"], run["verifying"] = post(check)
    post(edit)
    run["edited"] = get("/demo/state")["edited"]
    run["rejected"], _ = post(check)
    assert run["accepted"]["accepted"] and not run["rejected"]["accepted"]
    return run, evidence, key


def record(path: str, crash: bool):
    port, name = (8002, "recourse_record_crash") if crash else (8001, "recourse_record")
    with demo.ready(path, port, name=name) as (app, lab):
        server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
        thread = threading.Thread(target=server.run)
        thread.start()
        try:
            while not server.started:
                assert thread.is_alive(), "the server did not start"
                time.sleep(0.05)
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=60) as web:
                run, evidence, key = play(web, crash)
            check_file(lab.verifier, evidence, key)
            return run, evidence, key
        finally:
            server.should_exit = True
            thread.join()


def check_file(verifier: Path, evidence: str, key: str):
    """The file that visitors download must pass on their computer too."""
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "evidence.json").write_text(evidence)
        Path(folder, "log.pub").write_text(key)
        subprocess.run([verifier, "-key", "log.pub", "evidence.json"], cwd=folder, check=True)


def private(text: str) -> list[str]:
    """What must never be on a public page: passwords, application IDs and places on this computer."""
    names = ("RECOURSE_UNSEAL_KEY", "RECOURSE_OPERATOR_TOKEN", "RECOURSE_WORKER_TOKEN")
    found = [name for name in names if secret(name) in text]
    return found + re.findall(r"demo-\d+|/Users/\w*|/home/\w*|postgresql://", text)


def joined(usual: dict, crashed: dict) -> dict:
    """The undisturbed run, with the crash from the other one."""
    ends = [run["replay"][-1]["case"] for run in (usual, crashed)]
    if ends[0]["rings"] != ends[1]["rings"] or ends[0]["exposed"] != ends[1]["exposed"]:
        raise SystemExit("The two runs put people in different rings, because two records arrived swapped. Run this again.")
    crash = {"killed": crashed["killed"], "started": crashed["started"], "repair": crashed["repair"]}
    return {"recorded": date.today().isoformat(), **usual, "crash": crash}


def main():
    with ThreadPoolExecutor() as pool:
        (usual, evidence, key), (crashed, _, _) = pool.map(lambda crash: record(sys.argv[1], crash), (False, True))
    files = {"recording.json": json.dumps(joined(usual, crashed), separators=(",", ":")), "evidence-1.json": evidence, "log.pub": key}
    for name, text in files.items():
        if found := private(text):
            raise SystemExit(f"Nothing was saved. {name} holds something private: {sorted(set(found))[:3]}")
    FOLDER.mkdir(exist_ok=True)
    for name, text in files.items():
        (FOLDER / name).write_text(text)
        print(f"{FOLDER / name}: {len(text):,} characters")


if __name__ == "__main__":
    main()
