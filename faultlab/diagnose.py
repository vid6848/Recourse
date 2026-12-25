"""Hide each fault again, and score who can name the cause.

Run: uv run python -m faultlab.diagnose data/vermont.csv [data/another-state.csv]

As in faultlab.score, a second file uses settings that were fixed before its first run.
"""
import random
import sys
import time
from collections import Counter
from dataclasses import dataclass, field

import xgboost as xgb

from faultlab.bank import decide, empty_lab, now
from faultlab.scenarios import Scenario, scenarios
from faultlab.score import CUTOFF, SAMPLE, UNSEEN, USUAL
from recourse import model
from recourse.clues import notes, read, releases
from recourse.fault import Fault, UnitError, build, parse
from recourse.monitor import HEALTHY, alarms
from recourse.recall import recall
from recourse.settings import adapter, secret
from recourse.theory import by_rule, test
from recourse.train_mortgage import split, train
from recourse.vault import Vault

RUNS = 3  # each with other unrelated notes at other times
CHECK_EVERY = 250  # decisions between two looks by the monitor

# What the business wrote down when each change happened. None of them says that anything is wrong.
CULPRIT = {
    "Income in the wrong unit": "Supplier B switched to a new payroll export.",
    "Loan-to-value as a fraction": "Supplier B upgraded its property valuation system.",
    "Wrong approval cutoff": "Approval settings updated as part of the policy release.",
    "Wrong model version": "Loan model deployed.",
    "Harmless re-release": "Loan model re-exported in a new file format.",
    "Real change in applicants": "Supplier B began a campaign for buyers who need smaller loans.",
}
UNRELATED = [
    "Supplier A renewed its contract.",
    "Supplier A switched to a new payroll export.",
    "Website redesign went live.",
    "Database moved to new hardware.",
    "Call centre hours extended.",
    "Privacy notice updated.",
    "Loan model documentation updated.",
    "Approval letters reworded.",
]


@dataclass(frozen=True)
class Campaign(Scenario):
    """Nothing is broken: supplier B really does send other people."""

    pool: tuple = ()

    def broken(self, request: dict) -> dict:
        if request["supplier"] != "B":
            return request
        return request | {"inputs": random.Random(request["application_id"]).choice(self.pool)}


@dataclass
class History:
    scenario: Scenario
    rows: list[dict]
    found: list  # every release
    alarms: list
    noticed: int | None  # decisions from the start of the fault to the first alarm
    noticed_at: object
    start: object
    end: object
    truth: set = field(default_factory=set)  # applications really harmed


def is_fault(scenario: Scenario) -> bool:
    return scenario.name not in ("Harmless re-release", "Real change in applicants")


def live_through(conn, vault, scenario: Scenario, requests: list, clean: dict, settings, current: str) -> History:
    before = conn.execute("SELECT last FROM capsule_counter").fetchone()[0]
    first, last = (int(len(requests) * edge) for edge in (settings.start, settings.end))
    requests = [r | {"application_id": f"{scenario.name}/{r['application_id']}"} for r in requests]
    decide(current, CUTOFF, requests[:first])
    start = now(conn)
    live = decide(scenario.model, scenario.cutoff, [scenario.broken(r) for r in requests[first:last]])
    end = now(conn)
    decide(current, CUTOFF, requests[last:])
    rows = read(conn, vault, before + 1)
    noticed = next((n for n in range(HEALTHY + CHECK_EVERY, len(rows) + 1, CHECK_EVERY) if alarms(conn, rows[:n], adapter)), None)
    truth = {i for i, answer in live.items() if is_fault(scenario) and adapter.harmed(answer, clean[i.split("/")[1]])}
    return History(
        scenario, rows, releases(conn, rows, adapter), alarms(conn, rows, adapter),
        noticed and noticed - first, noticed and rows[noticed - 1]["decided_at"], start, end, truth,
    )


def write_notes(conn, history: History, rng: random.Random):
    """The real change, and three unrelated ones at random times."""
    conn.execute("TRUNCATE change_note")
    written = [(history.start, CULPRIT[history.scenario.name])]
    written += [(rng.choice(history.rows)["decided_at"], note) for note in rng.sample(UNRELATED, 3)]
    conn.cursor().executemany("INSERT INTO change_note (noted_at, note) VALUES (%s, %s)", written)


def named(fault: Fault | None, scenario: Scenario) -> bool:
    """Whether this is the real cause, with the right correction. For no fault, whether nothing was blamed."""
    if fault is None or not is_fault(scenario):
        return fault is None and not is_fault(scenario)
    window = "window: { from: 2026-01-01T00:00:00Z, to: 2026-01-02T00:00:00Z }\n"
    right = parse(scenario.fault + window)
    if isinstance(right, UnitError) and isinstance(fault, UnitError):
        close = abs(fault.correction.multiply_by / right.correction.multiply_by - 1) < 0.05
        return (fault.field, fault.where) == (right.field, right.where) and close
    return (fault.kind, fault.correction) == (right.kind, right.correction)


def latest_change(conn, history: History) -> bool:
    """Blame the last note before the alarm. It counts as right if it is the real change, even without a correction."""
    before = [note for at, note in notes(conn) if at <= history.noticed_at]
    return is_fault(history.scenario) and bool(before) and before[-1] == CULPRIT[history.scenario.name]


def rules_only(conn, history: History) -> Fault | None:
    for theory in map(build, by_rule(history.alarms)):
        if test(history.rows, history.found, theory).confirmed:
            return theory
    return None


def histories(conn, vault, paths: list[str]) -> list[History]:
    training, held_out = split(paths[0])
    settings = USUAL
    if len(paths) > 1:
        settings = UNSEEN
        held_out = random.Random(settings.seed).sample(sum(split(paths[1]), []), SAMPLE)
    body = train(training)
    booster = xgb.Booster()
    booster.load_model(bytearray(body))
    rng = random.Random(settings.seed)
    requests = [
        {"application_id": str(i), "supplier": "B" if rng.random() < settings.share else "A", "inputs": inputs}
        for i, (inputs, _) in enumerate(held_out)
    ]
    current = model.save(conn, body)
    older = model.save(conn, train(training[:1500], rounds=20))
    resaved = model.save(conn, bytes(booster.save_raw("json")))
    clean = decide(current, CUTOFF, requests)
    loans = sorted((inputs for inputs, _ in held_out if inputs["loan_amount"]), key=lambda inputs: inputs["loan_amount"])
    campaign = Campaign("Real change in applicants", "", current, CUTOFF, pool=tuple(loans[: len(loans) // 2]))
    return [
        live_through(conn, vault, scenario, requests, clean, settings, current)
        for scenario in [*scenarios(settings, CUTOFF, current, older, resaved), campaign]
    ]


def reach(conn, vault, history: History, fault: Fault | None) -> str:
    """If a person accepted this theory, how many harmed people the recall would find, and how many it would flag wrongly."""
    flagged = set()
    if fault is not None:
        flagged = {r.application_id for r in recall(conn, vault, fault, adapter) if r.ring == "harmed"}
    return f"{len(flagged & history.truth)} of {len(history.truth)}, {len(flagged - history.truth)} wrongly"


def main():
    started = time.perf_counter()
    vault = Vault(secret("RECOURSE_OPERATOR_TOKEN"))
    with empty_lab() as conn:
        lived = histories(conn, vault, sys.argv[1:])
        print("| What happened | Noticed after | Blame the latest change | Rules only | Harmed people found by the rules' answer |")
        print("|---|---|---|---|---|")
        for number, history in enumerate(lived):
            score, fault = Counter(), None
            for run in range(RUNS):
                write_notes(conn, history, random.Random(100 * number + run))
                if history.noticed is None:  # no alarm, so nobody looks for a cause
                    score.update(latest=not is_fault(history.scenario), rules=not is_fault(history.scenario))
                    continue
                fault = rules_only(conn, history)
                score.update(latest=latest_change(conn, history), rules=named(fault, history.scenario))
            noticed = "no alarm" if history.noticed is None else f"{history.noticed} decisions"
            print(f"| {history.scenario.name} | {noticed} | {score['latest']} of {RUNS} | {score['rules']} of {RUNS} | {reach(conn, vault, history, fault)} |")
    print(f"{len(lived[0].rows)} applications, {time.perf_counter() - started:.0f} s", file=sys.stderr)


if __name__ == "__main__":
    main()
