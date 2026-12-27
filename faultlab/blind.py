"""Hide random faults, tell Recourse nothing, and count what it repairs. The rules are in docs/blind-test-5.md.

Run: uv run python -m faultlab.blind [--rehearse] data/vermont.csv data/blind-KS.csv [more states]
     uv run python -m faultlab.blind --report docs/blind-results-5.json

The model learns from the first file. Each other file is one state, with 25 runs. --rehearse does 7 and saves nothing.
The earlier blind tests used this file as it was at commits 592f28c, 00e1b40, 09bb88c and 9e215d7.
"""
import json
import math
import random
import statistics
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import httpx
import xgboost as xgb

from faultlab.bank import decide, empty_database
from faultlab.diagnose import same
from faultlab.score import CUTOFF
from recourse import case, model, schema
from recourse.clues import read, releases
from recourse.fault import build, parts
from recourse.monitor import alarms
from recourse.recall import recall
from recourse.settings import DATABASE_URL, adapter, secret
from recourse.theory import confirmed_by_rule
from recourse.train_mortgage import split, train
from recourse.vault import Vault
from recourse.worker import work

APPLICATIONS = 4_000  # in each run
GROUPS = ["one known"] * 4 + ["two known"] * 2 + ["unknown"] * 9 + ["real change"] * 8 + ["nothing wrong"] * 2
AT_ONCE = 6  # states
RESULTS = Path("docs/blind-results-5.json")
FIELDS = ["income", "loan_amount", "property_value", "loan_to_value_ratio", "loan_term"]
UNITS = [1000, 100, 52, 26, 24, 12, 4]
WINDOW = {"from": "2026-01-01T00:00:00Z", "to": "2026-01-02T00:00:00Z"}  # only so that a fault file is complete


@dataclass
class Change:
    """One thing that happens to the bank between two applications, counted from 0."""

    what: str
    start: int
    end: int
    supplier: str | None = None
    alter: Callable[[dict, float], dict] | None = None  # (inputs, how far through the change), for one supplier
    setting: dict | None = None  # a new model or cutoff
    truth: dict | None = None  # the right fault file, if Recourse has one
    real: bool = False  # the applicants are different people, so what the bank received is right


def scaled(field: str, by: float) -> Callable:
    return lambda inputs, _: inputs | {field: inputs[field] and inputs[field] * by}


def period(rng: random.Random) -> tuple[int, int]:
    """After the 600 healthy decisions that the monitor needs. Half the changes are still there at the end."""
    start = rng.randint(600, 2400)
    return start, APPLICATIONS if rng.random() < 0.5 else start + rng.randint(400, 1600)


def known(kind: str, rng: random.Random, suppliers: list[str], models: dict) -> Change:
    start, end = period(rng)
    supplier = rng.choice(suppliers)
    where = {"where": {"supplier": supplier}, "window": WINDOW}
    if kind == "unit error":
        field = rng.choice(FIELDS)
        by = rng.choice(UNITS) if rng.random() < 0.5 else math.exp(rng.uniform(math.log(1.3), math.log(100)))
        by = by if rng.random() < 0.5 else 1 / by
        truth = {"kind": "unit_error", "field": field, "correction": {"multiply_by": 1 / by}, **where}
        return Change(f"{field} times {by:.3g}", start, end, supplier, scaled(field, by), truth=truth)
    if kind == "swapped inputs":
        a, b = rng.sample(FIELDS, 2)
        truth = {"kind": "swapped_fields", "fields": [a, b], **where}
        return Change(f"{a} and {b} swapped", start, end, supplier, lambda i, _: i | {a: i[b], b: i[a]}, truth=truth)
    if kind == "wrong cutoff":
        cutoff = round(rng.choice([rng.uniform(0.30, 0.47), rng.uniform(0.53, 0.70)]), 3)
        truth = {"kind": "wrong_cutoff", "window": WINDOW, "correction": {"set_cutoff": CUTOFF}}
        return Change(f"cutoff {cutoff}", start, end, setting={"cutoff": cutoff}, truth=truth)
    truth = {"kind": "wrong_model", "window": WINDOW, "correction": {"use_model": models["current"]}}
    return Change("older model", start, end, setting={"model": rng.choice(models["older"])}, truth=truth)


KNOWN = ["unit error", "swapped inputs", "wrong cutoff", "wrong model"]


def unknown(rng: random.Random, suppliers: list[str], applications: list[dict]) -> Change:
    """Faults whose right values are lost. The best Recourse can do is send the people they may have harmed to a specialist."""
    start, end = period(rng)
    supplier, field = rng.choice(suppliers), rng.choice(FIELDS)
    values = sorted(a[field] for a in applications if a[field] is not None)
    typical = statistics.median(values)
    lost = {"kind": "lost_values", "field": field, "where": {"supplier": supplier}, "window": WINDOW}
    kind = rng.choice(["stuck", "missing", "added", "capped", "some records", "drift"])
    if kind == "stuck":
        return Change(f"{field} stuck at {typical:g}", start, end, supplier, truth=lost, alter=lambda i, _: i | {field: typical})
    if kind == "missing":
        field = rng.choice([*FIELDS, "debt_to_income_ratio"])
        lost |= {"field": field}
        return Change(f"{field} missing", start, end, supplier, truth=lost, alter=lambda i, _: i | {field: None})
    if kind == "added":
        extra = typical * rng.uniform(0.5, 2) * rng.choice([1, -1])
        return Change(f"{field} plus {extra:.3g}", start, end, supplier, truth=lost, alter=lambda i, _: i | {field: i[field] and i[field] + extra})
    if kind == "capped":
        most = values[int(len(values) * rng.uniform(0.1, 0.5))]
        return Change(f"{field} capped at {most:g}", start, end, supplier, truth=lost, alter=lambda i, _: i | {field: i[field] and min(i[field], most)})
    by = rng.choice(UNITS)
    if kind == "some records":
        share = rng.uniform(0.2, 0.8)
        hit = lambda i: random.Random(f"{share}{i}").random() < share  # noqa: E731
        return Change(f"{field} over {by} in {share:.0%} of records", start, end, supplier, truth=lost, alter=lambda i, _: scaled(field, 1 / by)(i, _) if hit(i) else i)
    return Change(f"{field} drifting to {field} over {by}", start, end, supplier, truth=lost, alter=lambda i, through: scaled(field, by**-through)(i, through))


def nothing(rng: random.Random, models: dict) -> Change:
    start, end = period(rng)
    if rng.random() < 0.5:
        return Change("nothing", start, end)
    return Change("harmless re-release", start, end, setting={"model": models["resaved"]})


def real_change(rng: random.Random, suppliers: list[str], applications: list[dict]) -> Change:
    """One supplier starts to bring other people: the higher or lower half of one input, or one loan purpose."""
    start, end = period(rng)
    field = rng.choice([*FIELDS, "loan_purpose"])
    known = sorted((a for a in applications if a[field]), key=lambda a: a[field])
    if field == "loan_purpose":
        purpose = rng.choice(sorted({a[field] for a in known}))
        group, what = [a for a in known if a[field] == purpose], f"purpose {purpose:g}"
    elif rng.random() < 0.5:
        group, what = known[: len(known) // 2], f"lower {field}"
    else:
        group, what = known[len(known) // 2 :], f"higher {field}"
    share = rng.choice([0.5, 1.0])

    def alter(inputs, _):
        own = random.Random(repr(inputs))
        return own.choice(group) if own.random() < share else inputs

    return Change(f"{share:.0%} of applicants now {what}", start, end, rng.choice(suppliers), alter, real=True)


def draw(group: str, rng: random.Random, suppliers: list[str], applications: list[dict], models: dict) -> list[Change]:
    match group:
        case "one known":
            return [known(rng.choice(KNOWN), rng, suppliers, models)]
        case "two known":
            return [known(kind, rng, suppliers, models) for kind in rng.sample(KNOWN, 2)]
        case "unknown":
            return [unknown(rng, suppliers, applications)]
        case "real change":
            return [real_change(rng, suppliers, applications)]
    return [nothing(rng, models)]


def arrives(changes: list[Change], number: int, request: dict) -> tuple[dict, dict]:
    """(what the bank should have received, what it did receive). People who really changed should have been like that."""
    right = got = request["inputs"]
    for change in changes:
        if change.alter and change.supplier == request["supplier"] and change.start <= number < change.end:
            got = change.alter(got, (number - change.start) / (change.end - change.start))
            if change.real:
                right = got
    return request | {"inputs": right}, request | {"inputs": got}


def repair(conn, vaults: tuple[Vault, Vault], first: int) -> dict:
    """Everything Recourse does, given only the records. People are assumed to accept each cause that passed its test."""
    rows = read(conn, vaults[0], first)
    found = releases(conn, rows, adapter)
    raised = alarms(conn, rows, adapter)
    causes = confirmed_by_rule(rows, found, raised)
    result = {"alarms": len(raised), "causes": causes, "reconsider": set(), "specialist": set(), "all_refused": set()}
    if not causes:
        return result

    def business(request):
        body = json.loads(request.content)
        assert body["application_id"] not in result[body["action"]], "one person was sent the same remedy twice"
        result[body["action"]].add(body["application_id"])
        return httpx.Response(200)

    whole = causes[0] if len(causes) == 1 else build({"kind": "combined", "faults": [c.model_dump(by_alias=True) for c in causes]})
    if any(cause.kind == "lost_values" for cause in causes):  # as in the third blind test, without the usual values
        plain = whole.model_copy(deep=True)
        for part in parts(plain):
            if part.kind == "lost_values":
                part.usual = []
        result["all_refused"] = {r.application_id for r in recall(conn, vaults[0], plain, adapter) if r.ring == "cannot tell"}
    case_id = case.open_case(conn, vaults[0], whole.model_dump_json(by_alias=True), "asha")
    with httpx.Client(transport=httpx.MockTransport(business), base_url="http://bank") as client:
        while work(conn, vaults[1], client, "blind"):
            pass
        if case.status(conn, case_id)["remedies"]:
            for name in ("ravi", "meera"):
                case.approve(conn, case_id, name, case.list_sha256(conn, case_id))
            while work(conn, vaults[1], client, "blind"):
                pass
    assert case.status(conn, case_id)["closed_at"], "the case did not close"
    return result


def right_causes(causes: list, changes: list[Change]) -> bool:
    left = [build(change.truth) for change in changes if change.truth]
    if not left:  # no fault file is right, so naming nothing earns no credit either
        return False
    for cause in causes:
        match = next((each for each in left if same(cause, each)), None)
        if match is None:
            return False
        left.remove(match)
    return not left


def run(conn, database_url: str, vaults, state: str, number: int, pool: list[dict], models: dict, booster) -> dict:
    rng = random.Random(f"{state}/{number}")
    group = GROUPS[number]
    applications = rng.sample(pool, APPLICATIONS)
    suppliers = list("ABCD"[: rng.randint(2, 4)])
    weights = [rng.uniform(0.5, 1.5) for _ in suppliers]
    changes = draw(group, rng, suppliers, applications, models)
    requests = [
        {"application_id": f"{state}-{number}-{i}", "supplier": rng.choices(suppliers, weights)[0], "inputs": inputs}
        for i, inputs in enumerate(applications)
    ]
    should, did = zip(*(arrives(changes, i, request) for i, request in enumerate(requests)))
    first = conn.execute("SELECT last + 1 FROM capsule_counter").fetchone()[0]
    live = {}
    edges = sorted({0, APPLICATIONS} | {edge for change in changes for edge in (change.start, change.end)})
    for start, end in zip(edges, edges[1:]):
        setting = {"model": models["current"], "cutoff": CUTOFF}
        for change in changes:
            if change.setting and change.start <= start < change.end:
                setting |= change.setting
        live |= decide(setting["model"], setting["cutoff"], list(did[start:end]), database_url)
    clean = {r["application_id"]: adapter.answer(model.score(booster, adapter.features(r["inputs"])), CUTOFF) for r in should}
    calm = [i for i in range(APPLICATIONS) if not any(change.start <= i < change.end for change in changes)]
    ids = [r["application_id"] for r in requests]
    assert all(live[ids[i]] == clean[ids[i]] for i in calm), "the clean twin disagrees where nothing happened"
    harmed = {i for i in live if adapter.harmed(live[i], clean[i])}

    row = {"state": state, "run": number, "group": group, "what": [change.what for change in changes], "harmed": len(harmed)}
    try:
        result = repair(conn, vaults, first)
    except Exception as error:  # Recourse broke, which counts as repairing nobody
        return row | {"noticed": False, "cause": False, "named": 0, "found": 0, "referred": 0, "wrong": 0, "old_specialist": 0, "old_referred": 0, "specialist": 0, "error": repr(error)[:300]}
    return row | {
        "noticed": result["alarms"] > 0,
        "cause": right_causes(result["causes"], changes),
        "named": len(result["causes"]),
        "found": len(harmed & result["reconsider"]),
        "referred": len(harmed & result["specialist"] - result["reconsider"]),
        "wrong": len(result["reconsider"] - harmed),
        "old_specialist": len(result["all_refused"]),
        "old_referred": len(harmed & result["all_refused"] - result["reconsider"]),
        "specialist": len(result["specialist"]),
        "error": None,
    }


def one_state(training_path: str, rehearse: bool, path: str) -> list[dict]:
    state = Path(path).stem.removeprefix("blind-")
    training, held_out = split(training_path)
    pool = [inputs for inputs, _ in (held_out if path == training_path else sum(split(path), []))]
    body = train(training)
    booster = xgb.Booster({"nthread": 1})
    booster.load_model(bytearray(body))
    vaults = Vault(secret("RECOURSE_OPERATOR_TOKEN")), Vault(secret("RECOURSE_WORKER_TOKEN"))
    name = f"recourse_blind_{state.lower()}"
    rows = []
    with empty_database(name) as conn:
        schema.create(conn)
        rng = random.Random(state)
        older = [train(rng.sample(training, size), rounds=rounds) for size, rounds in ((500, 10), (1000, 20), (2000, 50))]
        models = {
            "current": model.save(conn, body),
            "older": [model.save(conn, each) for each in older],
            "resaved": model.save(conn, bytes(booster.save_raw("json"))),
        }
        for number in range(0, len(GROUPS), 4 if rehearse else 1):
            started = time.perf_counter()
            rows.append(run(conn, DATABASE_URL.rsplit("/", 1)[0] + f"/{name}", vaults, state, number, pool, models, booster))
            print(f"{state} run {number} finished in {time.perf_counter() - started:.0f} s", file=sys.stderr, flush=True)
    return rows


def wilson(right: int, of: int) -> str:
    """A share of runs, with its 95% interval."""
    z, share = 1.96, right / of
    middle, half = share + z * z / (2 * of), z * math.sqrt(share * (1 - share) / of + z * z / (4 * of * of))
    low, high = ((middle - half) / (1 + z * z / of), (middle + half) / (1 + z * z / of))
    return f"{right} of {of} ({share:.0%}, {low:.0%} to {high:.0%})"


def average(rows: list[dict], value: Callable[[dict], float]) -> str:
    """An average over runs. The 95% interval draws states, and then runs within them, again and again."""
    states = defaultdict(list)
    for row in rows:
        states[row["state"]].append(value(row))
    rng, again = random.Random(0), []
    for _ in range(4000):
        drawn = [rng.choices(states[s], k=len(states[s])) for s in rng.choices(list(states), k=len(states))]
        again.append(statistics.fmean(sum(drawn, [])))
    cuts = statistics.quantiles(again, n=40)
    return f"{statistics.fmean(sum(states.values(), [])):.1%} ({cuts[0]:.1%} to {cuts[-1]:.1%})"


def perfect(row: dict) -> bool:
    return row["error"] is None and row["found"] == row["harmed"] and row["wrong"] == 0


def report(rows: list[dict]):
    hurt = [row for row in rows if row["harmed"]]
    print("| Runs | Noticed | Right cause, nothing else | Harmed people repaired, average run | Everyone repaired, nobody wrongly |\n|---|---|---|---|---|")
    groups = [("**All runs that harmed someone**", hurt)]
    groups += [(name, [row for row in hurt if row["group"] == name]) for name in ("one known", "two known", "unknown")]
    for name, some in groups:
        if some:
            cells = [wilson(sum(map(key, some)), len(some)) for key in (lambda r: r["noticed"], lambda r: r["cause"], perfect)]
            print("|", " | ".join([name, *cells[:2], average(some, lambda r: r["found"] / r["harmed"]), cells[2]]), "|")
    quiet = [row for row in rows if not row["harmed"]]
    print("\nRuns that harmed nobody, and repaired nobody:", wilson(sum(map(perfect, quiet)), len(quiet)) if quiet else "none")
    fine = [row for row in rows if row["group"] == "nothing wrong"]
    print("Nothing was wrong, but an alarm was raised:", wilson(sum(row["noticed"] for row in fine), len(fine)))
    real = [row for row in rows if row["group"] == "real change"]
    if real:
        print("Blamed a fault when applicants really changed:", wilson(sum(row["named"] > 0 for row in real), len(real)))
        print("Real changes: people sent to a specialist for nothing:", sum(row["specialist"] for row in real))
        print("Real changes: people offered a repair without being harmed:", sum(row["wrong"] for row in real))
    if all("referred" in row for row in hurt):
        print("\n| Runs that harmed someone | Repaired or sent to a specialist, average run | Sent to a specialist, and how many of them were harmed |\n|---|---|---|")
        for name, some in ((name, some) for name, some in groups if some):
            sent, right = (sum(row[key] for row in some) for key in ("specialist", "referred"))
            if all("old_referred" in row for row in some):
                old = [sum(row[key] for row in some) for key in ("old_specialist", "old_referred")]
                print("| Without the usual values:", name, "|", average(some, lambda r: (r["found"] + r["old_referred"]) / r["harmed"]), "|", f"{old[0]}, {old[1]} harmed |")
            print("|", name, "|", average(some, lambda r: (r["found"] + r["referred"]) / r["harmed"]), "|", f"{sent}, {right} harmed |")
    print("People harmed:", sum(row["harmed"] for row in rows), "found:", sum(row["found"] for row in rows))
    wrong = [row for row in rows if row["wrong"]]
    print("Offered a repair without being harmed:", sum(row["wrong"] for row in wrong), "people, in", len(wrong), "runs")
    print("Recourse broke in", sum(row["error"] is not None for row in rows), "runs")
    states = defaultdict(list)
    for row in hurt:
        states[row["state"]].append(row["found"] / row["harmed"])
    print("Average by state:", ", ".join(f"{state} {statistics.fmean(shares):.0%}" for state, shares in sorted(states.items())))


def main():
    rehearse = "--rehearse" in sys.argv
    paths = [arg for arg in sys.argv[1:] if not arg.startswith("--")]
    if "--report" in sys.argv:
        return report(json.loads(Path(paths[0]).read_text()))
    training, *states = paths
    if not rehearse and RESULTS.exists():
        raise SystemExit(f"{RESULTS} exists already. A blind test runs once.")
    started = time.perf_counter()
    with ProcessPoolExecutor(AT_ONCE) as pool:
        rows = sum(pool.map(partial(one_state, training, rehearse), states), [])
    if rehearse:
        print(json.dumps(rows, indent=1))
    else:
        RESULTS.write_text("[\n" + ",\n".join(map(json.dumps, rows)) + "\n]\n")
    report(rows)
    print(f"{len(rows)} runs, {time.perf_counter() - started:.0f} s", file=sys.stderr)


if __name__ == "__main__":
    main()
