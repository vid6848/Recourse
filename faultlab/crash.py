"""Kill workers at random during a recall, many times, and count lost and doubled remedies.

Run: uv run python -m faultlab.crash data/vermont.csv
"""
import os
import random
import statistics
import subprocess
import sys
import time
from collections import Counter

from faultlab import desk
from faultlab.bank import LAB_URL, decide, empty_database, empty_lab, now, serving
from recourse import model
from recourse.case import approve, list_sha256, open_case
from recourse.fault import parse
from recourse.recall import recall
from recourse.remedy import remedy
from recourse.settings import adapter, secret
from recourse.train_mortgage import split, train
from recourse.vault import Vault

ROUNDS = 8
CLAIM_SECONDS = 1.0
KILLS = {"replay": 2, "send": 4}  # at most this many in each round
LONGEST_WAIT = {"replay": 0.01, "send": 0.2}  # from seeing a claim to killing its worker


def start_worker(remedy_url: str) -> subprocess.Popen:
    env = {
        "RECOURSE_DATABASE_URL": LAB_URL,
        "RECOURSE_REMEDY_URL": remedy_url,
        "RECOURSE_CLAIM_SECONDS": str(CLAIM_SECONDS),
    }
    return subprocess.Popen(
        [sys.executable, "-m", "recourse.worker"], env=os.environ | env, stderr=subprocess.DEVNULL
    )


def round_of_kills(conn, vault, remedy_url: str, fault: str, rng: random.Random) -> tuple[Counter, list[float]]:
    """Run one whole case with two workers. Returns kills that interrupted a job, and recovery times."""
    conn.execute("TRUNCATE recall_case, log RESTART IDENTITY CASCADE")  # case numbers start again, so the log must too
    conn.execute("UPDATE log_head SET last = 0")
    case_id = open_case(conn, vault, fault, "asha")
    workers = [start_worker(remedy_url) for _ in range(2)]
    tried, interrupted, waiting, recovery = Counter(), Counter(), {}, []
    next_kill, approved, deadline = 0.0, False, time.monotonic() + 120
    try:
        while time.monotonic() < deadline:
            jobs = conn.execute("SELECT id, kind, claim, claimed_by, done_at IS NULL FROM job ORDER BY id").fetchall()
            for job_id, _, claim, _, _ in jobs:
                if job_id in waiting and claim != waiting[job_id][0]:
                    recovery.append(time.monotonic() - waiting.pop(job_id)[1])
            unfinished = [job for job in jobs if job[4]]
            if not unfinished:
                if approved:
                    return interrupted, recovery
                for name in ("ravi", "meera"):
                    approve(conn, case_id, name, list_sha256(conn, case_id))
                approved = True
                continue
            alive = {f"worker-{worker.pid}": worker for worker in workers}
            targets = [job for job in unfinished if job[3] in alive and tried[job[1]] < KILLS[job[1]]]
            if targets and time.monotonic() >= next_kill:
                _, kind, _, name, _ = rng.choice(targets)
                time.sleep(rng.uniform(0, LONGEST_WAIT[kind]))
                alive[name].kill()
                alive[name].wait()
                tried[kind] += 1
                for job_id, claim in conn.execute(
                    "SELECT id, claim FROM job WHERE claimed_by = %s AND done_at IS NULL", (name,)
                ):
                    interrupted[kind] += 1
                    waiting[job_id] = (claim, time.monotonic())
                workers[workers.index(alive[name])] = start_worker(remedy_url)
                next_kill = time.monotonic() + rng.uniform(0, 0.5)
            time.sleep(0.002)
        raise TimeoutError("the case did not finish")
    finally:
        for worker in workers:
            worker.kill()
            worker.wait()


def trial(conn, vault, desk_conn, fault: str, rounds: int, ignores_repeats: bool, seed: int) -> dict:
    expected = {
        (owed[0], owed[4]) for owed in (remedy(1, r) for r in recall(conn, vault, parse(fault), adapter)) if owed
    }
    rng, kills, recovery, count = random.Random(seed), Counter(), [], Counter()
    env = {"DESK_DELAY_SECONDS": "0.005", "DESK_IGNORES_REPEATS": "yes" if ignores_repeats else "no"}
    with serving("faultlab.desk:app", **env) as client:
        for _ in range(rounds):
            desk_conn.execute("TRUNCATE seen, request, effect")
            more_kills, more_recovery = round_of_kills(conn, vault, str(client.base_url), fault, rng)
            kills += more_kills
            recovery += more_recovery
            effects = Counter(desk_conn.execute("SELECT key, action FROM effect").fetchall())
            count["lost"] += len(expected - set(effects))
            count["unexpected"] += len(set(effects) - expected)
            count["doubled"] += sum(times - 1 for times in effects.values())
            count["requests"] += desk_conn.execute("SELECT count(*) FROM request").fetchone()[0]
    return {
        "Rounds": rounds,
        "Killed during replay": kills["replay"],
        "Killed during sending": kills["send"],
        "Remedies owed": rounds * len(expected),
        "Lost": count["lost"],
        "Unexpected": count["unexpected"],
        "Doubled": count["doubled"],
        "Sent again after a crash": count["requests"] - rounds * len(expected),
        "Recovery, median and longest": f"{statistics.median(recovery):.1f} s, {max(recovery):.1f} s",
    }


def main():
    started = time.perf_counter()
    vault = Vault(secret("RECOURSE_OPERATOR_TOKEN"))
    training, held_out = split(sys.argv[1])
    requests = [
        {"application_id": str(i), "supplier": "B", "inputs": inputs | {"income": inputs["income"] / 12}}
        for i, (inputs, _) in enumerate(held_out)
        if inputs["income"]
    ][:1500]
    with empty_lab() as conn, empty_database("recourse_desk") as desk_conn:
        desk_conn.execute(desk.SCHEMA)
        sha256 = model.save(conn, train(training))
        start = now(conn)
        decide(sha256, 0.5, requests)
        fault = (
            "kind: unit_error\nfield: income\nwhere: { supplier: B }\ncorrection: { multiply_by: 12 }\n"
            f"window: {{ from: {start.isoformat()}, to: {now(conn).isoformat()} }}\n"
        )
        trials = {
            "Bank ignores repeats": trial(conn, vault, desk_conn, fault, ROUNDS, True, seed=1),
            "Bank does not (control)": trial(conn, vault, desk_conn, fault, 2, False, seed=2),
        }
    print("| |", " | ".join(trials), "|")
    print("|" + "---|" * (len(trials) + 1))
    for name in next(iter(trials.values())):
        print("|", name, "|", " | ".join(str(result[name]) for result in trials.values()), "|")
    print(f"{time.perf_counter() - started:.0f} s, claims last {CLAIM_SECONDS} s", file=sys.stderr)


if __name__ == "__main__":
    main()
