"""Hide thousands of random faults, and count only whether Recourse notices and what it blames.

Run: uv run python -m faultlab.many data/vermont.csv docs/many-results-5.json data/blind-SC.csv [more states]

The faults, the alarms and the rules are those of the blind test. The database, the vault and the repairs are left out, which
makes a run about 50 times faster, so that rare mistakes can be counted.
"""
import json
import random
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path

import xgboost as xgb

from faultlab import blind
from recourse.monitor import alarms
from recourse.settings import adapter
from recourse.theory import confirmed_by_rule
from recourse.train_mortgage import matrix, split, train

RUNS = {"unknown": 100, "real change": 200, "nothing wrong": 50}  # in each state
START = datetime(2026, 3, 1, tzinfo=timezone.utc)
MODELS = {"current": "a" * 64, "older": ["b" * 64], "resaved": "a" * 64}  # a re-release that changes nothing is left out


def run(state: str, group: str, number: int, pool: list[dict], booster) -> dict:
    rng = random.Random(f"many/{state}/{group}/{number}")
    applications = rng.sample(pool, blind.APPLICATIONS)
    suppliers = list("ABCD"[: rng.randint(2, 4)])
    weights = [rng.uniform(0.5, 1.5) for _ in suppliers]
    changes = blind.draw(group, rng, suppliers, applications, MODELS)
    requests = [{"supplier": rng.choices(suppliers, weights)[0], "inputs": inputs} for inputs in applications]
    should, did = zip(*(blind.arrives(changes, i, request) for i, request in enumerate(requests)))
    rows = [
        {**request, "seq": i + 1, "decided_at": START + timedelta(seconds=i), "model_sha256": MODELS["current"], "cutoff": blind.CUTOFF}
        for i, request in enumerate(did)
    ]
    raised = alarms(None, rows, adapter)
    causes = confirmed_by_rule(rows, [], raised)
    clean, live = (booster.predict(matrix([(r["inputs"], False) for r in some])) for some in (should, did))
    harmed = sum(adapter.harmed(adapter.answer(a, blind.CUTOFF), adapter.answer(b, blind.CUTOFF)) for a, b in zip(live, clean))
    return {
        "state": state, "run": number, "group": group, "what": [change.what for change in changes], "harmed": harmed,
        "noticed": bool(raised), "cause": blind.right_causes(causes, changes), "named": len(causes),
    }


def one_state(training_path: str, path: str) -> list[dict]:
    pool = [inputs for inputs, _ in sum(split(path), [])]
    booster = xgb.Booster({"nthread": 1})
    booster.load_model(bytearray(train(split(training_path)[0])))
    state = Path(path).stem.removeprefix("blind-")
    return [run(state, group, number, pool, booster) for group, count in RUNS.items() for number in range(count)]


def report(rows: list[dict]):
    def show(name, some, key):
        by_state = Counter(row["state"] for row in some if key(row))
        print(f"{name}: {blind.wilson(sum(by_state.values()), len(some))}, by state {dict(sorted(by_state.items()))}")

    lost = [row for row in rows if row["group"] == "unknown" and row["harmed"]]
    show("Lost values that harmed someone, no alarm", lost, lambda row: not row["noticed"])
    show("Lost values that harmed someone, right cause", lost, lambda row: row["cause"])
    real = [row for row in rows if row["group"] == "real change"]
    show("Real changes, blamed on a fault", real, lambda row: row["named"])
    show("Real changes, alarm", real, lambda row: row["noticed"])
    show("Nothing wrong, alarm", [row for row in rows if row["group"] == "nothing wrong"], lambda row: row["noticed"])


def main():
    training, results, *states = sys.argv[1:]
    if Path(results).exists():
        raise SystemExit(f"{results} exists already. A blind test runs once.")
    with ProcessPoolExecutor(blind.AT_ONCE) as pool:
        rows = sum(pool.map(partial(one_state, training), states), [])
    Path(results).write_text("[\n" + ",\n".join(map(json.dumps, rows)) + "\n]\n")
    report(rows)


if __name__ == "__main__":
    main()
