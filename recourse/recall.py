"""Find who a fault affected.

Run: uv run python -m recourse.recall fault.yaml [results.csv]
"""
import csv
import sys
from collections import Counter
from dataclasses import astuple, dataclass, fields
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from recourse import keys, model
from recourse.correct import Lost, correct
from recourse.fault import Fault, LostValues, parse, parts
from recourse.replay import check
from recourse.settings import DATABASE_URL, adapter, secret
from recourse.vault import Vault


@dataclass
class Result:
    """The furthest ring one exposed decision reached."""

    seq: int
    application_id: str | None
    ring: str  # untouched, touched, changed, harmed, not harmed or cannot tell
    original: str
    corrected: str | None = None
    reason: str | None = None


EXPOSED = """
SELECT * FROM capsule
WHERE EXISTS (
    SELECT 1 FROM unnest(%(starts)s::timestamptz[], %(ends)s::timestamptz[], %(suppliers)s::text[]) AS fault (starts, ends, wanted)
    WHERE decided_at >= starts AND decided_at < ends AND (wanted IS NULL OR supplier = wanted OR supplier IS NULL)
  )
  AND seq BETWEEN %(first)s AND %(last)s
ORDER BY seq
"""


def scope(fault: Fault, first: int = 0, last: int = 2**62) -> dict:
    """Parameters for EXPOSED, limited to sequence numbers from first to last."""
    return {
        "starts": [part.window.start for part in parts(fault)],
        "ends": [part.window.end for part in parts(fault)],
        "suppliers": [part.where and part.where.supplier for part in parts(fault)],
        "first": first,
        "last": last,
    }


def recall(conn, vault, fault: Fault, adapter, skip: bool = True, case_id=None, **limits) -> list[Result]:
    """Place each exposed decision in a ring. skip=False reruns untouched decisions too.

    With a case, the vault needs access to that case only.
    """
    where = scope(fault, **limits)
    boosters = {}

    def booster(sha256):
        if sha256 not in boosters:
            boosters[sha256] = model.load(conn, sha256)
        return boosters[sha256]

    def possible(applies, capsule):
        """The answers this person could have got, trying each usual value of the one input that is lost."""
        lost = [part for part in applies if isinstance(part, LostValues) and part.usual]
        rest = [part for part in applies if part not in lost]
        if len(lost) == 1 and not check(capsule, booster(capsule["model_sha256"]), adapter):
            try:
                inputs, models, cutoff = correct(rest, capsule, adapter)
                for value in [inputs[lost[0].field], *lost[0].usual]:  # what arrived may be right for this person
                    features = adapter.features(adapter.Input(**inputs | {lost[0].field: value}).model_dump())
                    yield from (adapter.answer(model.score(booster(sha256), features), cutoff) for sha256 in models)
                return
            except (KeyError, TypeError, ValueError):
                pass
        yield from (adapter.answer(score, 0.5) for score in (0.0, 1.0))  # nothing can be ruled out

    def place(capsule) -> Result:
        def result(ring, **more):
            return Result(capsule["seq"], capsule["application_id"], ring, capsule["answer"], **more)

        live = [part for part in parts(fault) if part.window.start <= capsule["decided_at"] < part.window.end]
        applies = [part for part in live if not part.where or part.where.supplier == capsule["supplier"]]
        if capsule["supplier"] is None and any(part.where for part in live):
            return result("cannot tell", reason="supplier not recorded")
        if capsule["code_sha256"] != adapter.CODE_SHA256:
            return result("cannot tell", reason="feature code changed")
        if capsule["inputs"] is None:
            return result("cannot tell", reason="inputs cannot be unlocked")
        try:
            inputs, models, cutoff = correct(applies, capsule, adapter)
            features = adapter.features(inputs)
        except Lost:
            # Not harmed: whoever got the better answer, or would be refused with every usual value.
            if any(adapter.harmed(capsule["answer"], adapter.answer(score, 0.5)) for score in (0.0, 1.0)):
                if any(adapter.harmed(capsule["answer"], each) for each in possible(applies, capsule)):
                    return result("cannot tell", reason="the right value is lost")
            return result("not harmed")
        except (KeyError, TypeError, ValueError):
            return result("cannot tell", reason="inputs cannot be corrected")
        touched = (features, models, cutoff) != (
            capsule["features"],
            [capsule["model_sha256"]],
            capsule["cutoff"],
        )
        # Same model inputs, model and cutoff must give the same answer, so there is no need to rerun.
        if not touched and skip:
            return result("untouched")
        reason = check(capsule, booster(capsule["model_sha256"]), adapter)
        if reason:
            return result("cannot tell", reason=reason)
        answers = {adapter.answer(model.score(booster(sha256), features), cutoff) for sha256 in models}
        if len(answers) > 1:
            return result("cannot tell", reason="clean models disagree")
        (corrected,) = answers
        if corrected == capsule["answer"]:
            return result("touched" if touched else "untouched", corrected=corrected)
        ring = "harmed" if adapter.harmed(capsule["answer"], corrected) else "changed"
        return result(ring, corrected=corrected)

    with conn.transaction(), conn.cursor(name="recall", row_factory=dict_row) as capsules:
        return [place(c) for c in keys.unlock(conn, vault, capsules.execute(EXPOSED, where), case_id)]


def rings(results: list[Result]) -> dict[str, int]:
    return nested(Counter(result.ring for result in results))


def nested(count: Counter) -> dict[str, int]:
    """Each ring includes the ones inside it. The last two are counted separately."""
    harmed = count["harmed"]
    changed = harmed + count["changed"]
    return {
        "exposed": count.total(),
        "touched": changed + count["touched"],
        "changed": changed,
        "harmed": harmed,
        "cannot tell": count["cannot tell"],
    } | ({"not harmed": count["not harmed"]} if count["not harmed"] else {})


def main():
    fault = parse(Path(sys.argv[1]).read_text())
    with psycopg.connect(DATABASE_URL) as conn:
        results = recall(conn, Vault(secret("RECOURSE_OPERATOR_TOKEN")), fault, adapter)
    for ring, count in rings(results).items():
        print(f"{ring:12} {count:>7}")
    for reason, count in Counter(r.reason for r in results if r.reason).items():
        print(f"  {reason}: {count}")
    if len(sys.argv) > 2:
        with open(sys.argv[2], "w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(field.name for field in fields(Result))
            writer.writerows(astuple(result) for result in results)


if __name__ == "__main__":
    main()
