"""Hide faults in comment moderation, repair them, and score the repairs against a clean copy.

Run: RECOURSE_DECISIONS=comments uv run --group comments python -m faultlab.moderate [--final] [--clean]

The comments are real and public (Civil Comments, CC0). The first half of its test split is for building, and --final uses
the second half. That file does not say which comment each one answers, so the quoted comment is another one, picked at random.
--clean hides nothing and counts false alarms.
"""
import hashlib
import json
import random
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path

import httpx
import pyarrow.parquet as parquet
from safetensors.torch import load, save

from faultlab.bank import decide, empty_database, now
from recourse import case, comments, evidence, model, schema
from recourse.clues import read
from recourse.monitor import alarms
from recourse.replay import replay
from recourse.settings import DATABASE_URL, secret
from recourse.vault import Vault
from recourse.worker import work

SOURCES = {
    "data/civil-comments-test.parquet": (
        "https://huggingface.co/datasets/google/civil_comments/resolve/f2970eb3a55777454c94069077cc8d9b5866312d/data/test-00000-of-00001.parquet",
        "410f803ff161e7c4ba005db7de5b444cac413f4861bf056b0fd69d670d75aa08",
    )
} | {
    f"data/comments-model/{name}": (
        f"https://huggingface.co/minuva/MiniLMv2-toxic-jigsaw/resolve/00eacca7ba7c09b1e82db508b03a901bf9cc89eb/{name}", sha256
    )
    for name, sha256 in (
        ("config.json", "c0f1a7a1c95adcc54a58be865ec78b03ef892c3aaf8f997e0454195adc908299"),
        ("model.safetensors", "fc06adcf78c0a07772197feb59d827e7285b2d8b4daafc3dbbef4e10c69cbac3"),
        ("tokenizer.json", "91f1def9b9391fdabe028cd3f3fcc4efd34e5d1f08c3bf2de513ebb5911a1854"),
    )
}
CUTOFF = 0.5
WRONG_CUTOFF = 0.2
BITS = 5  # each weight of the badly compressed model
SHORT = 40  # letters
COMMENTS = 3_000  # in each run
START, END = 1_000, 2_500  # the fault
SHUFFLES = 50
AT_ONCE = 5


def fetch():
    """Download what is missing. A file that is not the expected one is refused."""
    for path, (url, sha256) in SOURCES.items():
        file = Path(path)
        if not file.exists():
            file.parent.mkdir(parents=True, exist_ok=True)
            with httpx.stream("GET", url, follow_redirects=True, timeout=60) as reply:
                reply.raise_for_status()
                part = file.with_suffix(".part")
                with part.open("wb") as out:
                    out.writelines(reply.iter_bytes())
            part.rename(file)
        if hashlib.sha256(file.read_bytes()).hexdigest() != sha256:
            raise ValueError(f"{path} is not the expected file")


def right_model() -> bytes:
    return comments.pack({name: Path("data/comments-model", name).read_bytes() for name in comments.FILES})


def compressed_model() -> bytes:
    """A release that was made smaller too roughly: every weight is rounded to a few levels."""
    files = {name: Path("data/comments-model", name).read_bytes() for name in comments.FILES}
    weights = load(files["model.safetensors"])
    for name, each in weights.items():
        if each.is_floating_point() and each.dim() == 2:
            step = each.abs().max() / (2 ** (BITS - 1) - 1)
            weights[name] = (each / step).round() * step
    return comments.pack(files | {"model.safetensors": save(weights)})


def sample(final: bool, seed: str, size: int) -> list[dict]:
    """Requests with a source and, for half of them, a quoted comment."""
    texts = parquet.read_table("data/civil-comments-test.parquet", columns=["text"])["text"].to_pylist()
    half = len(texts) // 2
    rng = random.Random(seed)
    texts = rng.sample(texts[half:] if final else texts[:half], 2 * size)
    return [
        {
            "application_id": f"post-{number}",
            "supplier": rng.choice(["website", "app", "partner"]),
            "inputs": {"reply": reply, "quote": quote if rng.random() < 0.5 else None},
        }
        for number, (reply, quote) in enumerate(zip(texts[:size], texts[size:]))
    ]


@dataclass(frozen=True)
class Scenario:
    name: str
    fault: str  # the fault file, without its window
    cutoff: float = CUTOFF
    compressed: bool = False

    def broken(self, request: dict) -> dict:
        inputs = request["inputs"]
        if request["supplier"] != "app":
            return request
        if self.name == "Quoted comment joined to the reply" and inputs["quote"] is not None:
            return request | {"inputs": inputs | {"reply": inputs["quote"] + "\n" + inputs["reply"]}}
        if self.name == "Replies cut short":
            return request | {"inputs": inputs | {"reply": inputs["reply"][:SHORT]}}
        return request


SCENARIOS = [
    Scenario("Quoted comment joined to the reply", 'kind: joined_fields\nfield: reply\nfront: quote\nseparator: "\\n"\nwhere: { supplier: app }\n'),
    Scenario("Wrong cutoff", f"kind: wrong_cutoff\ncorrection: {{ set_cutoff: {CUTOFF} }}\n", cutoff=WRONG_CUTOFF),
    Scenario("Badly compressed model", "kind: wrong_model\ncorrection: { use_model: RIGHT }\n", compressed=True),
    Scenario("Replies cut short", f"kind: cut_short\nfield: reply\nlength: {SHORT}\nwhere: {{ supplier: app }}\n"),
]


def run(final: bool, number: int) -> dict:
    """One fault, from the first decision to the outside check. The platform puts a comment back when told to reconsider it."""
    scenario = SCENARIOS[number]
    vaults = Vault(secret("RECOURSE_OPERATOR_TOKEN")), Vault(secret("RECOURSE_WORKER_TOKEN"))
    name = f"recourse_comments_{number}"
    url = DATABASE_URL.rsplit("/", 1)[0] + f"/{name}"
    requests = sample(final, f"faults/{number}", COMMENTS)
    received = [scenario.broken(r) if START <= i < END else r for i, r in enumerate(requests)]
    with empty_database(name) as conn:
        schema.create(conn)
        body = right_model()
        right = model.save(conn, body)
        used = model.save(conn, compressed_model()) if scenario.compressed else right
        live = decide(right, CUTOFF, received[:START], url)
        start = now(conn)
        live |= decide(used, scenario.cutoff, received[START:END], url)
        end = now(conn)
        live |= decide(right, CUTOFF, received[END:], url)

        opened = comments.open_model(body)
        clean = {
            r["application_id"]: comments.answer(comments.score(opened, comments.features(r["inputs"])), CUTOFF)
            for r in requests[START:END]
        }
        harmed = {i for i in clean if comments.harmed(live[i], clean[i])}
        rows = read(conn, vaults[0])
        raised = alarms(conn, rows, comments)
        count, problems = replay(conn, vaults[0], comments)

        window = f"window: {{ from: {start.isoformat()}, to: {end.isoformat()} }}\n"
        text = scenario.fault.replace("RIGHT", right) + window
        case_id = case.open_case(conn, vaults[0], text, "asha")
        restored, specialist = set(), set()

        def platform(request):
            told = json.loads(request.content)
            group = {"reconsider": restored, "specialist": specialist}[told["action"]]
            assert told["application_id"] not in group, "one comment got the same remedy twice"
            group.add(told["application_id"])
            return httpx.Response(200)

        with httpx.Client(transport=httpx.MockTransport(platform), base_url="http://platform") as client:
            while work(conn, vaults[1], client, "moderate"):
                pass
            if case.status(conn, case_id)["remedies"]:
                for person in ("ravi", "meera"):
                    case.approve(conn, case_id, person, case.list_sha256(conn, case_id))
                while work(conn, vaults[1], client, "moderate"):
                    pass
        with tempfile.TemporaryDirectory() as folder:
            key, file = Path(folder, "log.pub"), Path(folder, "evidence.json")
            key.write_text(vaults[0].log_public_key())
            file.write_text(json.dumps(evidence.export(conn, vaults[0], case_id)))
            checked = subprocess.run(["go", "run", "-C", "verifier", ".", "-key", key, file], capture_output=True, text=True)
        return {
            "name": scenario.name, "harmed": len(harmed), "restored": len(restored & harmed), "wrong": len(restored - harmed),
            "specialist": len(specialist), "sent": len(specialist & harmed),
            "kept": sum(live[i] == "kept" for i in specialist),
            "alarms": sorted({getattr(a, "field", None) or a.kind for a in raised}),
            "replayed": f"{count - len(problems)} of {count}", "verified": checked.stdout.startswith("VERIFIED"),
        }


def score_all(texts: list[str]) -> list[float]:
    opened = comments.open_model(right_model())
    return [comments.score(opened, [text]) for text in texts]


def false_alarms(final: bool) -> int:
    """Shuffle comments that nothing happened to, so that any alarm is chance."""
    requests = sample(final, "clean", 9_000)
    texts = [r["inputs"]["reply"] for r in requests]
    with ProcessPoolExecutor(AT_ONCE) as pool:
        scores = sum(pool.map(score_all, [texts[i : i + 1_800] for i in range(0, len(texts), 1_800)]), [])
    rows = [r | {"answer": comments.answer(s, CUTOFF)} for r, s in zip(requests, scores, strict=True)]
    first, rng, fired = datetime(2026, 1, 1, tzinfo=timezone.utc), random.Random(0), 0
    for _ in range(SHUFFLES):
        drawn = [
            row | {"seq": i, "decided_at": first + timedelta(seconds=i), "model_sha256": "same", "cutoff": CUTOFF}
            for i, row in enumerate(rng.sample(rows, COMMENTS), 1)
        ]
        fired += bool(alarms(None, drawn, comments))
    return fired


def main():
    started = time.perf_counter()
    fetch()
    final = "--final" in sys.argv
    if "--clean" in sys.argv:
        print(f"Nothing wrong: an alarm in {false_alarms(final)} of {SHUFFLES} runs")
    else:
        with ProcessPoolExecutor(AT_ONCE) as pool:
            rows = list(pool.map(partial(run, final), range(len(SCENARIOS))))
        print("| Fault | Alarms | Wrongly removed | Put back | Put back wrongly | Sent to a specialist | Replayed exactly | Verifier |")
        print("|---|---|---|---|---|---|---|---|")
        for r in rows:
            sent = f"{r['specialist']}: {r['sent']} wrongly removed, {r['kept']} never removed" if r["specialist"] else "0"
            cells = [r["name"], ", ".join(r["alarms"]) or "none", r["harmed"], f"{r['restored']} of {r['harmed']}", r["wrong"], sent,
                     r["replayed"], "accepted" if r["verified"] else "REJECTED"]
            print("|", " | ".join(map(str, cells)), "|")
    print(f"{time.perf_counter() - started:.0f} s", file=sys.stderr)


if __name__ == "__main__":
    main()
