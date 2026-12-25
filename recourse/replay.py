"""Rerun every recorded decision unchanged and list any that does not come out exactly the same.

Run: uv run python -m recourse.replay
"""
import sys

import psycopg
from psycopg.rows import dict_row

from recourse import keys, model
from recourse.settings import DATABASE_URL, adapter, secret
from recourse.vault import Vault


def check(capsule: dict, booster, adapter) -> str | None:
    """Why this decision cannot be reproduced, or None if it can."""
    if capsule["code_sha256"] != adapter.CODE_SHA256:
        return "feature code changed"
    if capsule["inputs"] is None:
        return "inputs cannot be unlocked"
    try:
        features = adapter.features(capsule["inputs"])
    except (KeyError, TypeError, ValueError):
        return "inputs cannot be read"
    if features != capsule["features"]:
        return "model inputs differ"
    score = model.score(booster, features)
    if score != capsule["score"]:
        return "score differs"
    if adapter.answer(score, capsule["cutoff"]) != capsule["answer"]:
        return "answer differs"
    return None


def replay(conn, vault, adapter) -> tuple[int, list[tuple[int, str]]]:
    """Number of decisions replayed, and (sequence number, reason) for each problem."""
    problems, boosters, count, expected = [], {}, 0, 1
    # Read the counter first: every number up to it is already committed.
    last = conn.execute("SELECT last FROM capsule_counter").fetchone()[0]
    with conn.transaction(), conn.cursor(name="replay", row_factory=dict_row) as capsules:
        capsules.execute("SELECT * FROM capsule WHERE seq <= %s ORDER BY seq", (last,))
        for capsule in keys.unlock(conn, vault, capsules):
            problems += [(seq, "record missing") for seq in range(expected, capsule["seq"])]
            expected = capsule["seq"] + 1
            count += 1
            sha256 = capsule["model_sha256"]
            if sha256 not in boosters:
                boosters[sha256] = model.load(conn, sha256)
            reason = check(capsule, boosters[sha256], adapter)
            if reason:
                problems.append((capsule["seq"], reason))
    problems += [(seq, "record missing") for seq in range(expected, last + 1)]
    return count, problems


def main():
    with psycopg.connect(DATABASE_URL) as conn:
        count, problems = replay(conn, Vault(secret("RECOURSE_OPERATOR_TOKEN")), adapter)
    missing = sum(reason == "record missing" for _, reason in problems)
    print(f"{count} replayed, {count - len(problems) + missing} exact, {missing} missing")
    for seq, reason in problems:
        print(f"decision {seq}: {reason}")
    sys.exit(bool(problems) or count == 0)


if __name__ == "__main__":
    main()
