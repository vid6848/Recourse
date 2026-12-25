"""Hide each fault in a simulated bank, recall it, and score the result against a clean twin.

Run: uv run python -m faultlab.score data/vermont.csv [data/another-state.csv]

The model is always trained on the first file. The second file brings applications from somewhere
else, and uses fault sizes, dates and a supplier share that were fixed before its first run.
"""
import random
import sys
import time

import xgboost as xgb

from faultlab.bank import decide, empty_lab, now
from faultlab.scenarios import Scenario, Settings, scenarios
from recourse import model
from recourse.fault import parse
from recourse.recall import recall, rings
from recourse.settings import adapter, secret
from recourse.train_mortgage import split, train
from recourse.vault import Vault

CUTOFF = 0.5
USUAL = Settings(share=0.30, start=0.25, end=0.75, pay_periods=12, cutoff=0.65, seed=1)
UNSEEN = Settings(share=0.15, start=0.10, end=0.50, pay_periods=52, cutoff=0.60, seed=2)
SAMPLE = 7_000  # applications taken from the second file


def share(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "none"


def run(conn, vault, scenario: Scenario, requests: list, clean: dict, settings: Settings, current: str) -> dict:
    """Healthy, then faulty, then healthy again. Recourse sees only the records and the fault file."""
    first, last = (int(len(requests) * edge) for edge in (settings.start, settings.end))
    requests = [r | {"application_id": f"{scenario.name}/{r['application_id']}"} for r in requests]
    decide(current, CUTOFF, requests[: first // 2])
    too_early = now(conn)
    decide(current, CUTOFF, requests[first // 2 : first])
    start = now(conn)
    live = decide(scenario.model, scenario.cutoff, [scenario.broken(r) for r in requests[first:last]])
    end = now(conn)
    decide(current, CUTOFF, requests[last:])

    truth = {i for i, answer in live.items() if adapter.harmed(answer, clean[i.split("/")[1]])}

    def search(start, skip=True):
        window = f"window: {{ from: {start.isoformat()}, to: {end.isoformat()} }}\n"
        return recall(conn, vault, parse(scenario.fault + window), adapter, skip)

    def flagged(results):
        return {r.application_id for r in results if r.ring == "harmed"}

    results = search(start)
    found, count = flagged(results), rings(results)
    in_window = last - first
    rerun = sum(r.ring != "untouched" for r in results)
    return {
        "Fault": scenario.name,
        "Exposed": count["exposed"],
        "Touched": count["touched"],
        "Changed": count["changed"],
        "Harmed": count["harmed"],
        "Cannot tell": count["cannot tell"],
        "Truly harmed": len(truth),
        "Found": share(len(truth & found), len(truth)),
        "Flagged correctly": share(len(truth & found), len(found)),
        "If everyone were contacted": share(len(truth), in_window),
        "Reruns avoided": share(in_window - rerun, in_window),
        "Changed by skipping": sum(
            a.ring != b.ring for a, b in zip(results, search(start, skip=False), strict=True)
        ),
        "Wrongly flagged if the start date is too early": len(flagged(search(too_early)) - truth),
    }


def main():
    started = time.perf_counter()
    vault = Vault(secret("RECOURSE_OPERATOR_TOKEN"))
    training, held_out = split(sys.argv[1])
    settings = USUAL
    if len(sys.argv) > 2:
        settings = UNSEEN
        held_out = random.Random(settings.seed).sample(sum(split(sys.argv[2]), []), SAMPLE)

    body = train(training)
    booster = xgb.Booster()
    booster.load_model(bytearray(body))
    rng = random.Random(settings.seed)
    requests = [
        {"application_id": str(i), "supplier": "B" if rng.random() < settings.share else "A", "inputs": inputs}
        for i, (inputs, _) in enumerate(held_out)
    ]
    with empty_lab() as conn:
        current = model.save(conn, body)
        older = model.save(conn, train(training[:1500], rounds=20))
        resaved = model.save(conn, bytes(booster.save_raw("json")))  # same trees, different file
        clean = decide(current, CUTOFF, requests)
        rows = [
            run(conn, vault, scenario, requests, clean, settings, current)
            for scenario in scenarios(settings, CUTOFF, current, older, resaved)
        ]
    print("|", " | ".join(rows[0]), "|")
    print("|" + "---|" * len(rows[0]))
    for row in rows:
        print("|", " | ".join(str(value) for value in row.values()), "|")
    print(f"{len(requests)} applications, {time.perf_counter() - started:.0f} s", file=sys.stderr)


if __name__ == "__main__":
    main()
