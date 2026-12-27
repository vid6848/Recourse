"""Notice that something changed. It does not say what is to blame.

Run: uv run python -m recourse.monitor [number of healthy decisions at the start]
"""
import sys

import psycopg

from recourse.clues import Release, Shift, read, releases, shifts
from recourse.settings import DATABASE_URL, adapter, secret
from recourse.vault import Vault

HEALTHY = 600  # the first decisions, which everything later is compared with
LIMIT = 3.0  # in 50 shuffles of clean Vermont data, chance alone never went above 2.6
CHANGED = 0.01  # share of answers a new model or cutoff must change


def alarms(conn, rows: list[dict], adapter, healthy: int = HEALTHY) -> list[Shift | Release]:
    """Inputs that moved, then new settings that change answers. Empty if all looks normal.

    A decision type about text gives `measures` of each decision, and those are watched instead.
    """
    if len(rows) <= healthy:
        return []
    watched, fields = rows, set(adapter.Input.model_fields)
    if hasattr(adapter, "measures"):
        watched = [row | {"inputs": adapter.measures(row)} for row in rows]
        fields = set(watched[0]["inputs"])
    moved = shifts(watched, healthy, fields, LIMIT)
    return moved + [release for release in releases(conn, rows, adapter) if release.changed >= CHANGED]


def describe(alarm: Shift | Release) -> str:
    if isinstance(alarm, Shift):
        return (
            f"supplier {alarm.supplier}, {alarm.field}: typical value {alarm.before:g} became {alarm.during:g},"
            f" missing {alarm.missing_before:.0%} became {alarm.missing_during:.0%},"
            f" from {alarm.start.isoformat()} to {alarm.end.isoformat()}"
        )
    return (
        f"{alarm.kind} changed from {alarm.old} to {alarm.new}, which changed {alarm.changed:.1%} of answers,"
        f" from {alarm.start.isoformat()} to {alarm.end.isoformat()}"
    )


def main():
    healthy = int(sys.argv[1]) if len(sys.argv) > 1 else HEALTHY
    with psycopg.connect(DATABASE_URL) as conn:
        found = alarms(conn, read(conn, Vault(secret("RECOURSE_OPERATOR_TOKEN"))), adapter, healthy)
    for alarm in found:
        print(describe(alarm))
    print(f"{len(found)} alarms")


if __name__ == "__main__":
    main()
