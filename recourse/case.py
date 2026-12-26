"""Open a recall case, show it and approve its remedies.

Run: uv run python -m recourse.case open fault.yaml --by asha
     uv run python -m recourse.case show 1
     uv run python -m recourse.case approve 1 --by ravi --list <the list fingerprint from show>
"""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg.errors import UniqueViolation

from recourse import jobs, keys, log, model
from recourse.fault import BadTraining, WrongModel, parse, parts
from recourse.recall import EXPOSED, nested, scope
from recourse.remedy import ACTIONS
from recourse.settings import DATABASE_URL, secret
from recourse.vault import Vault

APPROVALS_NEEDED = 2


class Refused(Exception):
    """A rule does not allow this step."""


def person(name: str) -> str:
    return name.strip().lower()


def open_case(conn, vault: Vault, fault_text: str, proposed_by: str) -> int:
    fault = parse(fault_text)
    if any(part.window.end > datetime.now(timezone.utc) for part in parts(fault)):
        raise Refused("the fault window has not ended yet, so more decisions could join it")
    for part in parts(fault):
        if isinstance(part, WrongModel):
            model.load(conn, part.correction.use_model)
        if isinstance(part, BadTraining):
            for sha256 in part.correction.use_models:
                model.load(conn, sha256)
    try:
        with conn.transaction():
            # Wait for any decision that is being recorded right now. The window has ended, so none can join later.
            conn.execute("SELECT 1 FROM capsule_counter FOR UPDATE")
        with conn.transaction():
            exposed = conn.execute(f"SELECT seq, application_id FROM ({EXPOSED}) AS e ORDER BY seq", scope(fault)).fetchall()
            if not exposed:
                raise Refused("no recorded decision was exposed to this fault")
            case_id = conn.execute(
                "INSERT INTO recall_case (fault, proposed_by) VALUES (%s, %s) RETURNING id",
                (fault.model_dump_json(by_alias=True), person(proposed_by)),
            ).fetchone()[0]
            keys.share(conn, vault, case_id, list({person for _, person in exposed}))
            jobs.add(conn, case_id, "replay", [seq for seq, _ in exposed])
            log.append_event(
                conn, case_id, "opened", by=person(proposed_by), fault=fault.model_dump_json(by_alias=True), exposed=len(exposed)
            )
    except UniqueViolation:
        raise Refused("a case is already open for this exact fault") from None
    return case_id


def list_sha256(conn, case_id: int) -> str:
    """Fingerprint of every remedy in a case, so an approval covers exactly what was shown."""
    rows = conn.execute(
        "SELECT key, seq, application_id, action FROM remedy WHERE case_id = %s ORDER BY key COLLATE \"C\"", (case_id,)
    ).fetchall()
    return hashlib.sha256(repr(rows).encode()).hexdigest()


# Every decision this case would repair, and the other approved case that already does.
MINE = """
WITH mine AS (
    SELECT r.seq, r.application_id, a.action, repair.case_id AS other
    FROM case_result AS r
    JOIN unnest(%(rings)s::text[], %(actions)s::text[]) AS a (ring, action) USING (ring)
    LEFT JOIN repair ON repair.seq = r.seq AND repair.action = a.action AND repair.case_id <> %(case)s
    WHERE r.case_id = %(case)s
)
"""


def leave_to_others(conn, case_id: int) -> int:
    """Take people off the list if another approved case already repairs every decision they would be repaired for here."""
    dropped = defaultdict(list)
    for seq, action, other in conn.execute(
        MINE + """
        DELETE FROM remedy USING mine
        WHERE remedy.case_id = %(case)s AND mine.seq = remedy.seq AND mine.action = remedy.action AND mine.other IS NOT NULL
          AND (remedy.application_id IS NULL OR (remedy.application_id, remedy.action) NOT IN (
              SELECT application_id, action FROM mine WHERE other IS NULL AND application_id IS NOT NULL
          ))
        RETURNING remedy.seq, remedy.action, mine.other
        """,
        scope_of(case_id),
    ):
        dropped[other].append((seq, action))
    for other, owed in sorted(dropped.items()):
        log.append_event(conn, case_id, "dropped", other=other, owed=sorted(owed))
    return sum(map(len, dropped.values()))


def scope_of(case_id: int) -> dict:
    return {"case": case_id, "rings": list(ACTIONS), "actions": list(ACTIONS.values())}


def approvals(conn, case_id: int) -> int:
    """How many people approved the list as it is now."""
    return conn.execute(
        "SELECT count(*) FROM approval WHERE case_id = %s AND list_sha256 = %s",
        (case_id, list_sha256(conn, case_id)),
    ).fetchone()[0]


def approve(conn, case_id: int, name: str, seen_sha256: str) -> int:
    """Record one approval and return how many there are. The last one needed starts the sending."""
    name = person(name)
    with conn.transaction():
        conn.execute("LOCK TABLE repair IN SHARE ROW EXCLUSIVE MODE")  # one approval at a time, so two cases cannot both take a person
        row = conn.execute("SELECT proposed_by, closed_at FROM recall_case WHERE id = %s FOR UPDATE", (case_id,)).fetchone()
        if row is None:
            raise Refused("no such case")
        if name == row[0]:
            raise Refused("the person who proposed a case cannot approve it")
        if open_jobs(conn, case_id, "replay"):
            raise Refused("replay has not finished")
        owed = conn.execute("SELECT seq, action FROM remedy WHERE case_id = %s ORDER BY seq", (case_id,)).fetchall()
        if not owed:
            raise Refused("there is nothing to approve")
        if row[1]:
            raise Refused("the case is closed")
        if seen_sha256 != list_sha256(conn, case_id):
            raise Refused("the list is not the one you were shown")
        gone = leave_to_others(conn, case_id)
        if not gone:
            saved = conn.execute(
                """
                INSERT INTO approval (case_id, proposed_by, person, list_sha256) VALUES (%s, %s, %s, %s)
                ON CONFLICT (case_id, person) DO UPDATE
                SET list_sha256 = excluded.list_sha256, approved_at = now()
                WHERE approval.list_sha256 <> excluded.list_sha256
                """,
                (case_id, row[0], name, seen_sha256),
            )
            if saved.rowcount == 0:
                raise Refused("this person has already approved")
            count = approvals(conn, case_id)
            if count == APPROVALS_NEEDED:
                conn.execute(
                    MINE + "INSERT INTO repair (seq, action, case_id) SELECT seq, action, %(case)s FROM mine WHERE other IS NULL",
                    scope_of(case_id),
                )
                jobs.add(conn, case_id, "send", [seq for seq, _ in owed])
            log.append_event(conn, case_id, "approved", by=name, covers=log.covers(owed))
    if gone:  # only now, because the shorter list must be saved
        raise Refused(f"{gone} of these repairs already belong to another case, so they were taken off. Check the shorter list and approve again")
    return count


def close_finished(conn):
    """Close every case that has finished replaying and has sent all it owes."""
    finished = conn.execute(
        "SELECT id FROM recall_case WHERE closed_at IS NULL"
        " AND NOT EXISTS (SELECT 1 FROM job WHERE case_id = recall_case.id AND kind = 'replay' AND done_at IS NULL)"
        " AND NOT EXISTS (SELECT 1 FROM remedy WHERE case_id = recall_case.id AND sent_at IS NULL)"
    ).fetchall()
    for (case_id,) in finished:
        with conn.transaction():
            closed = conn.execute(
                "UPDATE recall_case SET closed_at = now() WHERE id = %s AND closed_at IS NULL", (case_id,)
            )
            if closed.rowcount == 1:  # another worker may have been first
                log.append_event(conn, case_id, "closed")


def open_jobs(conn, case_id: int, kind: str) -> int:
    return conn.execute(
        "SELECT count(*) FROM job WHERE case_id = %s AND kind = %s AND done_at IS NULL", (case_id, kind)
    ).fetchone()[0]


def show(conn, case_id: int) -> str:
    row = conn.execute("SELECT proposed_by, fault FROM recall_case WHERE id = %s", (case_id,)).fetchone()
    if row is None:
        raise Refused("no such case")
    lines = [f"case {case_id}, proposed by {row[0]}", row[1]]
    lines.append(f"batches still to replay: {open_jobs(conn, case_id, 'replay')}")
    lines += [
        f"{count} {ring}: {original} -> {corrected or reason or 'not rerun'}"
        for ring, original, corrected, reason, count in conn.execute(
            "SELECT ring, original, corrected, reason, count(*) FROM case_result WHERE case_id = %s"
            " GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4",
            (case_id,),
        )
    ]
    lines += [
        f"remedy {action}: {sent} of {count} sent"
        for action, count, sent in conn.execute(
            "SELECT action, count(*), count(sent_at) FROM remedy WHERE case_id = %s GROUP BY 1 ORDER BY 1", (case_id,)
        )
    ]
    lines.append(f"approvals: {approvals(conn, case_id)} of {APPROVALS_NEEDED}")
    lines.append(f"list: {list_sha256(conn, case_id)}")
    return "\n".join(lines)


def status(conn, case_id: int) -> dict:
    """Everything the console shows about a case. It holds no application IDs."""
    row = conn.execute("SELECT proposed_by, fault, opened_at, closed_at FROM recall_case WHERE id = %s", (case_id,)).fetchone()
    if row is None:
        raise LookupError("no such case")
    places = conn.execute("SELECT ring, reason, count(*) FROM case_result WHERE case_id = %s GROUP BY 1, 2", (case_id,)).fetchall()
    count = Counter()
    for ring, _, number in places:
        count[ring] += number
    opened = conn.execute("SELECT entry FROM log WHERE case_id = %s ORDER BY position LIMIT 1", (case_id,)).fetchone()[0]
    shown = list_sha256(conn, case_id)
    return {
        "id": case_id,
        "proposed_by": row[0],
        "fault": json.loads(row[1]),
        "opened_at": row[2],
        "closed_at": row[3],
        "exposed": json.loads(opened)["exposed"],
        "replayed": count.total(),
        "rings": nested(count),
        "reasons": {reason: number for ring, reason, number in places if reason},
        "remedies": [
            {"action": action, "owed": owed, "sent": sent}
            for action, owed, sent in conn.execute(
                "SELECT action, count(*), count(sent_at) FROM remedy WHERE case_id = %s GROUP BY 1 ORDER BY 1", (case_id,)
            )
        ],
        "elsewhere": [
            {"case": event["other"], "count": len(event["owed"])}
            for event in (
                json.loads(entry)
                for (entry,) in conn.execute(
                    "SELECT entry FROM log WHERE case_id = %s AND entry LIKE %s ORDER BY position", (case_id, '{"kind": "dropped"%')
                )
            )
        ],
        "approved_by": [
            name
            for (name,) in conn.execute(
                "SELECT person FROM approval WHERE case_id = %s AND list_sha256 = %s ORDER BY approved_at", (case_id, shown)
            )
        ],
        "approvals_needed": APPROVALS_NEEDED,
        "list": shown,
        "jobs": [
            {"kind": kind, "first": first, "last": last, "worker": worker, "claim_ended": ended, "done": done}
            for kind, first, last, worker, ended, done in conn.execute(
                "SELECT kind, first_seq, last_seq, claimed_by, claim_until < now(), done_at IS NOT NULL"
                " FROM job WHERE case_id = %s ORDER BY id",
                (case_id,),
            )
        ],
    }


def main():
    parser = argparse.ArgumentParser(prog="recourse.case")
    commands = parser.add_subparsers(dest="command", required=True)
    opening = commands.add_parser("open")
    opening.add_argument("fault", type=Path)
    opening.add_argument("--by", required=True)
    commands.add_parser("show").add_argument("case", type=int)
    approving = commands.add_parser("approve")
    approving.add_argument("case", type=int)
    approving.add_argument("--by", required=True)
    approving.add_argument("--list", required=True)
    args = parser.parse_args()
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        try:
            if args.command == "open":
                print(open_case(conn, Vault(secret("RECOURSE_OPERATOR_TOKEN")), args.fault.read_text(), args.by))
            elif args.command == "show":
                print(show(conn, args.case))
            else:
                print(f"{approve(conn, args.case, args.by, args.list)} of {APPROVALS_NEEDED} approvals")
        except Refused as reason:
            raise SystemExit(f"refused: {reason}") from None


if __name__ == "__main__":
    main()
