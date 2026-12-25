"""Corrupt the training labels, then see how fairly five clean models assign the blame.

Run: uv run python -m faultlab.retrain data/vermont.csv

The control runs the same recall on a model with nothing wrong, so everyone it blames is blamed wrongly.
"""
import random
import sys
import time

from faultlab.bank import decide, empty_lab, now
from recourse import model
from recourse.fault import parse
from recourse.recall import recall
from recourse.settings import adapter, secret
from recourse.train_mortgage import clean_models, resampled, split, train
from recourse.vault import Vault

BLAMED = ("changed", "harmed")


def corrupted(rows: list, seed: int = 3) -> list:
    """45% of approved home purchases are recorded as denied, as in experiments/feasibility.py."""
    rng = random.Random(seed)
    return [(a, approved and not (a["loan_purpose"] == 1 and rng.random() < 0.45)) for a, approved in rows]


def trial(conn, vault, live: str, clean: list[str], twin: dict, requests: list) -> dict:
    start = now(conn)
    answers = decide(live, 0.5, requests)
    window = f"window: {{ from: {start.isoformat()}, to: {now(conn).isoformat()} }}\n"

    def search(correction):
        return recall(conn, vault, parse(window + correction), adapter)

    five = search(f"kind: bad_training\ncorrection: {{ use_models: {clean} }}")
    one = search(f"kind: wrong_model\ncorrection: {{ use_model: {clean[0]} }}")
    truth = {i for i, answer in answers.items() if answer != twin[i]}
    blamed = {r.application_id for r in five if r.ring in BLAMED}
    split_votes = {r.application_id for r in five if r.ring == "cannot tell"}
    return {
        "Really changed": len(truth),
        "Blamed by one model": sum(r.ring in BLAMED for r in one),
        "Blamed by all five": len(blamed),
        "Blamed wrongly by all five": len(blamed - truth),
        "Split, sent to a person": len(split_votes),
        "Really changed, but not blamed or split": len(truth - blamed - split_votes),
    }


def main():
    started = time.perf_counter()
    vault = Vault(secret("RECOURSE_OPERATOR_TOKEN"))
    training, held_out = split(sys.argv[1])
    requests = [{"application_id": str(i), "supplier": "A", "inputs": a} for i, (a, _) in enumerate(held_out)]
    with empty_lab() as conn:
        clean = [model.save(conn, body) for body in clean_models(training)]
        twin = decide(model.save(conn, train(training)), 0.5, requests)
        bad = model.save(conn, train(corrupted(training)))
        ordinary = model.save(conn, train(resampled(training, 100)))
        rows = {
            "Labels corrupted": trial(conn, vault, bad, clean, twin, requests),
            # Nothing is wrong with this model, so nobody was really changed by a fault.
            "Nothing wrong (control)": trial(conn, vault, ordinary, clean, decide(ordinary, 0.5, requests), requests),
        }
    print("| |", " | ".join(rows), "|")
    print("|" + "---|" * (len(rows) + 1))
    for name in next(iter(rows.values())):
        print("|", name, "|", " | ".join(str(row[name]) for row in rows.values()), "|")
    print(f"{len(requests)} applications, {time.perf_counter() - started:.0f} s", file=sys.stderr)


if __name__ == "__main__":
    main()
