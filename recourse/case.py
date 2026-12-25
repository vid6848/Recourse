"""Open a recall case."""
from datetime import datetime, timezone

from psycopg.errors import UniqueViolation

from recourse import jobs, model
from recourse.fault import WrongModel, parse
from recourse.recall import EXPOSED, scope


class Refused(Exception):
    """A rule does not allow this step."""


def person(name: str) -> str:
    return name.strip().lower()


def open_case(conn, fault_text: str, proposed_by: str) -> int:
    fault = parse(fault_text)
    if fault.window.end > datetime.now(timezone.utc):
        raise Refused("the fault window has not ended yet, so more decisions could join it")
    if isinstance(fault, WrongModel):
        model.load(conn, fault.correction.use_model)
    try:
        with conn.transaction():
            # Wait for any decision that is being recorded right now.
            conn.execute("SELECT 1 FROM capsule_counter FOR UPDATE")
            seqs = [row[0] for row in conn.execute(f"SELECT seq FROM ({EXPOSED}) AS e ORDER BY seq", scope(fault))]
            if not seqs:
                raise Refused("no recorded decision was exposed to this fault")
            case_id = conn.execute(
                "INSERT INTO recall_case (fault, proposed_by) VALUES (%s, %s) RETURNING id",
                (fault.model_dump_json(by_alias=True), person(proposed_by)),
            ).fetchone()[0]
            jobs.add(conn, case_id, "replay", seqs)
    except UniqueViolation:
        raise Refused("a case is already open for this exact fault") from None
    return case_id
