"""The web endpoints behind the console. The rules live in the modules it calls."""
import json
from collections.abc import Callable
from pathlib import Path

import psycopg
from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from recourse import case, evidence, log
from recourse.clues import notes, read, releases
from recourse.fault import Fault
from recourse.investigator import report
from recourse.monitor import alarms
from recourse.settings import adapter
from recourse.vault import Vault

BUILT = Path(__file__).parent.with_name("console") / "dist"


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")

    by: str = Field(min_length=1, max_length=100, pattern=r"\S")


class NewCase(Body):
    fault: Fault


class Dismissal(Body):
    change: str = Field(min_length=1, max_length=300, pattern=r"\S")
    reason: str = Field(min_length=1, max_length=300, pattern=r"\S")


class Approval(Body):
    list: str


def protect(app: FastAPI):
    """There is no login yet, so answer this computer only, and never on behalf of another website."""
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def same_site(request: Request, call_next):
        # Browsers send this header and a page cannot change it. Other programs do not send it.
        if request.method not in ("GET", "HEAD") and request.headers.get("sec-fetch-site", "none") not in ("same-origin", "none"):
            return JSONResponse({"detail": "requests from other websites are refused"}, 403)
        return await call_next(request)

    @app.exception_handler(case.Refused)
    def refused(request, reason):
        return JSONResponse({"detail": str(reason)}, 409)


def routes(database_url: str, vault: Callable[[], Vault], ask=None) -> APIRouter:
    """`ask` sends a conversation to the AI. Leave it out and only the rules are used."""
    router = APIRouter(prefix="/v1")

    def connect():
        # Not the pool: opening a case must commit in steps, or it would block every decision while it calls the vault.
        return psycopg.connect(database_url, autocommit=True, connect_timeout=3)

    @router.get("/overview")
    def overview():
        with connect() as conn:
            answers = conn.execute("SELECT supplier, answer, count(*) FROM capsule GROUP BY 1, 2 ORDER BY 1, 2").fetchall()
            cases = conn.execute(
                "SELECT id, proposed_by, opened_at, closed_at, fault::json ->> 'kind' FROM recall_case ORDER BY id DESC"
            ).fetchall()
            # shortcut: this scans the log, fine to about a million entries. Give dismissals their own table after that.
            dismissed = conn.execute(
                "SELECT entry FROM log WHERE case_id IS NULL AND entry LIKE %s ORDER BY position DESC",
                ('{"kind": "dismissed"%',),
            ).fetchall()
        return {
            "dismissed": [json.loads(entry) for (entry,) in dismissed],
            "answers": [{"supplier": supplier, "answer": answer, "count": count} for supplier, answer, count in answers],
            "cases": [
                dict(zip(("id", "proposed_by", "opened_at", "closed_at", "kind"), row, strict=True)) for row in cases
            ],
        }

    @router.post("/investigations")
    def investigate():
        # shortcut: reads every decision, so it takes seconds for thousands. Limit it to recent ones after that.
        with connect() as conn:
            rows = read(conn, vault())
            return report(rows, releases(conn, rows, adapter), alarms(conn, rows, adapter), notes(conn), ask)

    @router.post("/cases", status_code=201)
    def open_case(new: NewCase):
        with connect() as conn:
            try:
                return {"id": case.open_case(conn, vault(), new.fault.model_dump_json(by_alias=True), new.by)}
            except LookupError as error:
                raise HTTPException(409, str(error)) from None

    @router.post("/dismissals", status_code=201)
    def dismiss(what: Dismissal):
        """Someone decided that a change the rules call a fault was intended. The signed log keeps who, and why."""
        with connect() as conn:
            log.append(conn, json.dumps({"kind": "dismissed", **what.model_dump()}))

    @router.get("/cases/{case_id}")
    def read_case(case_id: int):
        with connect() as conn:
            try:
                return case.status(conn, case_id)
            except LookupError as error:
                raise HTTPException(404, str(error)) from None

    @router.post("/cases/{case_id}/approvals", status_code=201)
    def approve(case_id: int, approval: Approval):
        with connect() as conn:
            return {"approvals": case.approve(conn, case_id, approval.by, approval.list)}

    @router.get("/cases/{case_id}/evidence")
    def read_evidence(case_id: int, since: int | None = Query(None, ge=0, description="size of an earlier checkpoint")):
        with connect() as conn:
            try:
                return evidence.export(conn, vault(), case_id, None if since is None else {"size": since})
            except LookupError as error:
                raise HTTPException(409, str(error)) from None

    @router.get("/log/checkpoint")
    def read_checkpoint():
        with connect() as conn:
            log_id, entries = log.read(conn)
        return log.checkpoint(vault(), log_id, log.Tree([entry.encode() for entry in entries]))

    @router.get("/log/key", response_class=PlainTextResponse)
    def read_key():
        return vault().log_public_key()

    return router


def serve_pages(app: FastAPI):
    """Call last: it answers every address that nothing else has."""
    if BUILT.is_dir():
        app.mount("/", StaticFiles(directory=BUILT, html=True))
