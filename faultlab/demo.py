"""The whole recall in the browser, with a simulated bank and buttons that break things.

Run: uv run python -m faultlab.demo data/vermont.csv

It uses two databases of its own and starts them empty each time. Your real records are never touched.
"""
import json
import os
import random
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import httpx
import psycopg
import uvicorn
from fastapi import APIRouter, HTTPException

from faultlab import desk
from faultlab.bank import empty_database, serving
from faultlab.diagnose import NOTES
from faultlab.scenarios import scenarios
from faultlab.score import CUTOFF, USUAL
from recourse import console, evidence, model, schema
from recourse.api import create_app
from recourse.settings import DATABASE_URL, secret
from recourse.train_mortgage import split, train
from recourse.vault import Vault

SERVER = DATABASE_URL.rsplit("/", 1)[0]
PORT = 8000
A_SECOND = 400  # applications, so that people can watch them arrive
WORKERS = 2
SAVED = json.loads(Path(__file__).with_name("saved_reply.json").read_text())


def alarms_in(question: str) -> list[str]:
    """What each alarm is about, such as "A1. supplier B, income"."""
    return re.findall(r"^A\d+\. [^:]+", question, re.MULTILINE)


def saved_reply(messages: list[dict]) -> str:
    """A real reply the AI gave about these same applications. No model runs during the demo.

    Applications arrive in a slightly different order each time, so the rounded figures it quotes can differ a little.
    """
    if alarms_in(messages[1]["content"]) != alarms_in(SAVED["asked"]):
        raise ConnectionError("there is no saved reply for these alarms")
    return SAVED["reply"]


class Lab:
    """The bank's side of the demo: its applications, the workers and one tampered record."""

    def __init__(self, database_url: str, api_url: str, desk_url: str, verifier: Path, requests: list[dict]):
        self.database_url, self.api_url, self.desk_url, self.verifier = database_url, api_url, desk_url, verifier
        first, last = (int(len(requests) * edge) for edge in (USUAL.start, USUAL.end))
        (income, *_) = scenarios(USUAL, CUTOFF, "", "", "")
        self.batches = {"healthy": requests[:first], "broken": [income.broken(r) for r in requests[first:last]]}
        self.sent = dict.fromkeys(self.batches, 0)
        self.sending = threading.Lock()
        self.problem = None
        self.workers: list[subprocess.Popen] = []
        self.checkpoint = None  # what an auditor would have saved before the case opened
        self.edited = None  # (decision number, its true answer)

    def send(self, name: str):
        """Holds `sending` from the click until the last reply."""
        try:
            batch = self.batches[name]
            if name == "broken":
                self.write_notes()
            with httpx.Client(base_url=self.api_url, timeout=30) as api, ThreadPoolExecutor(8) as pool:
                started = time.monotonic()

                def one(numbered):
                    number, body = numbered
                    time.sleep(max(0, started + number / A_SECOND - time.monotonic()))
                    api.post("/v1/decisions", json=body).raise_for_status()
                    return 1

                for done in pool.map(one, enumerate(batch)):
                    self.sent[name] += done
                self.checkpoint = api.get("/v1/log/checkpoint").raise_for_status().json()
        except httpx.HTTPError as error:
            self.problem = f"The bank stopped sending: {error}"
        finally:
            self.sending.release()

    def write_notes(self):
        """The same notes, in the same order, as when the saved reply was given."""
        said = [json.loads(line.split(" ", 2)[2]) for line in SAVED["asked"].splitlines() if re.match(r"\d+\. ", line)]
        assert NOTES["Income in the wrong unit"][0] in said
        with psycopg.connect(self.database_url) as conn:
            conn.cursor().executemany(
                "INSERT INTO change_note (noted_at, note) VALUES (clock_timestamp(), %s)", [(note,) for note in said]
            )

    def alive(self) -> list[str]:
        return [f"worker-{worker.pid}" for worker in self.workers if worker.poll() is None]

    def start_workers(self):
        env = {
            "RECOURSE_DATABASE_URL": self.database_url,
            "RECOURSE_REMEDY_URL": self.desk_url,
            "RECOURSE_CLAIM_SECONDS": "6",
        }
        self.workers = [worker for worker in self.workers if worker.poll() is None]
        while len(self.workers) < WORKERS:
            self.workers.append(subprocess.Popen([sys.executable, "-m", "recourse.worker"], env=os.environ | env))

    def stop_workers(self):
        for worker in self.workers:
            worker.kill()
            worker.wait()


def controls(lab: Lab) -> APIRouter:
    router = APIRouter(prefix="/demo")

    @router.get("/state")
    def state():
        return {
            "sending": lab.sending.locked(),
            "sent": lab.sent,
            "of": {name: len(batch) for name, batch in lab.batches.items()},
            "problem": lab.problem,
            "workers": lab.alive(),
            "edited": lab.edited and lab.edited[0],
        }

    @router.post("/send/{name}", status_code=202)
    def send(name: str):
        if name not in lab.batches:
            raise HTTPException(404, "no such batch")
        if not lab.sending.acquire(blocking=False):
            raise HTTPException(409, "the bank is already sending applications")
        if lab.sent[name] or (name == "broken" and not lab.sent["healthy"]):
            lab.sending.release()
            raise HTTPException(409, "send the healthy applications first, and each batch once")
        threading.Thread(target=lab.send, args=(name,), daemon=True).start()

    @router.post("/workers/kill")
    def kill():
        """Kill a worker in the middle of a job if there is one."""
        alive = {f"worker-{worker.pid}": worker for worker in lab.workers if worker.poll() is None}
        if not alive:
            raise HTTPException(409, "no worker is running")
        with psycopg.connect(lab.database_url) as conn:
            busy = conn.execute(
                "SELECT claimed_by FROM job WHERE done_at IS NULL AND claimed_by = ANY(%s) ORDER BY claim_until DESC",
                (list(alive),),
            ).fetchall()
        name = busy[0][0] if busy else next(iter(alive))
        alive[name].kill()
        alive[name].wait()
        return {"killed": name, "in_the_middle_of_a_job": bool(busy)}

    @router.post("/workers/start")
    def start():
        lab.start_workers()

    @router.post("/cases/{case_id}/edit")
    def edit(case_id: int):
        """Quietly change one harmed person's record, or put it back."""
        with psycopg.connect(lab.database_url) as conn:
            if lab.edited:
                conn.execute("UPDATE capsule SET answer = %s WHERE seq = %s", lab.edited[::-1])
                lab.edited = None
                return
            row = conn.execute(
                "SELECT seq, original FROM case_result WHERE case_id = %s AND ring = 'harmed' ORDER BY seq LIMIT 1", (case_id,)
            ).fetchone()
            if row is None:
                raise HTTPException(409, "this case has no harmed person yet")
            conn.execute("UPDATE capsule SET answer = 'approved' WHERE seq = %s", (row[0],))
            lab.edited = row

    @router.post("/cases/{case_id}/verify")
    def verify(case_id: int):
        """Run the Go verifier, as an auditor would, with the checkpoint saved before the case opened."""
        vault = Vault(secret("RECOURSE_OPERATOR_TOKEN"))
        with psycopg.connect(lab.database_url) as conn, tempfile.TemporaryDirectory() as folder:
            try:
                files = {
                    "log.pub": vault.log_public_key(),
                    "earlier.json": json.dumps(lab.checkpoint),
                    "evidence.json": json.dumps(evidence.export(conn, vault, case_id, lab.checkpoint)),
                }
            except LookupError as error:
                raise HTTPException(409, str(error)) from None
            for name, text in files.items():
                Path(folder, name).write_text(text)
            done = subprocess.run(
                [lab.verifier, "-key", "log.pub", "-since", "earlier.json", "evidence.json"],
                cwd=folder, capture_output=True, text=True, timeout=60,
            )
        if done.returncode not in (0, 1):
            raise HTTPException(500, done.stderr)
        return {"accepted": done.returncode == 0, "said": done.stdout}

    return router


@contextmanager
def ready(path: str, port: int = PORT, desk_delay: float = 0.05, name: str = "recourse_demo"):
    """The app and its lab, with everything started except the web server."""
    training, held_out = split(path)
    rng = random.Random(USUAL.seed)  # the same applications as in the scored runs
    requests = [
        {"application_id": f"demo-{i}", "supplier": "B" if rng.random() < USUAL.share else "A", "inputs": inputs}
        for i, (inputs, _) in enumerate(held_out)
    ]
    with (
        tempfile.TemporaryDirectory() as folder,
        empty_database(name) as conn,
        empty_database(f"{name}_desk") as desk_conn,
    ):
        verifier = Path(folder, "verifier")
        subprocess.run(["go", "build", "-C", Path(__file__).parent.with_name("verifier"), "-o", verifier, "."], check=True)
        schema.create(conn)
        desk_conn.execute(desk.SCHEMA)
        app = create_app(f"{SERVER}/{name}", model.save(conn, train(training)), CUTOFF, saved_reply)
        env = {"DESK_DATABASE_URL": f"{SERVER}/{name}_desk", "DESK_DELAY_SECONDS": str(desk_delay)}
        with serving("faultlab.desk:app", **env) as client:
            lab = Lab(f"{SERVER}/{name}", f"http://127.0.0.1:{port}", str(client.base_url), verifier, requests)
            app.include_router(controls(lab))
            console.serve_pages(app)
            lab.start_workers()
            try:
                yield app, lab
            finally:
                lab.stop_workers()


def main():
    for ending in (signal.SIGTERM, signal.SIGHUP):  # also when the terminal is closed, stop the workers
        signal.signal(ending, lambda *_: sys.exit())
    with ready(sys.argv[1]) as (app, _):
        print(f"Open http://127.0.0.1:{PORT}")
        uvicorn.run(app, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
