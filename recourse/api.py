"""Make decisions and record them.

Run: RECOURSE_MODEL=<fingerprint> uv run uvicorn --factory recourse.api:from_env
"""
import logging
import os
from contextlib import asynccontextmanager
from uuid import UUID

import httpx
import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, ConfigDict, Field

from recourse import console, keys, log as audit, model, schema
from recourse.settings import DATABASE_URL, adapter, secret
from recourse.vault import Vault

log = logging.getLogger(__name__)

SHOWN = "id, seq, application_id, supplier, decided_at, model_sha256, code_sha256, cutoff, score, answer"

# The counter row stays locked until commit, so numbers and times are in the same order.
RECORD = f"""
WITH next AS (UPDATE capsule_counter SET last = last + 1 RETURNING last)
INSERT INTO capsule
    (seq, decided_at, application_id, supplier, sealed, model_sha256, code_sha256, cutoff, score, answer)
SELECT last, clock_timestamp(), %s, %s, %s, %s, %s, %s, %s, %s FROM next
RETURNING {SHOWN}
"""


class Application(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_id: str = Field(min_length=1, max_length=100)
    supplier: str = Field(min_length=1, max_length=100)  # who sent the data
    inputs: adapter.Input


def create_app(database_url: str, model_sha256: str, cutoff: float, ask=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        with ConnectionPool(
            database_url,
            min_size=1,
            max_size=8,
            timeout=3,
            reconnect_timeout=5,  # the default backs off for minutes after a long outage
            check=ConnectionPool.check_connection,
            kwargs={"row_factory": dict_row},
        ) as pool:
            with psycopg.connect(database_url) as conn:
                schema.create(conn)
                app.state.booster = model.load(conn, model_sha256)
            app.state.pool = pool
            app.state.vault = Vault(secret("RECOURSE_OPERATOR_TOKEN"))
            yield

    app = FastAPI(title="Recourse", lifespan=lifespan)
    console.protect(app)
    app.include_router(console.routes(database_url, lambda: app.state.vault, ask))

    @app.exception_handler(psycopg.Error)
    def database_failed(request, error):
        log.error("database error", exc_info=error)
        # A decision that was not recorded could never be recalled, so none is returned.
        return JSONResponse({"detail": "database unavailable, no decision returned"}, 503)

    @app.exception_handler(httpx.HTTPError)
    def vault_failed(request, error):
        log.error("vault error", exc_info=error)
        return JSONResponse({"detail": "vault unavailable, no decision returned"}, 503)

    @app.post("/v1/decisions", status_code=201)
    def decide(application: Application):
        inputs = application.inputs.model_dump()
        features = adapter.features(inputs)
        score = model.score(app.state.booster, features)
        with app.state.pool.connection() as conn:
            # Before RECORD, whose lock would otherwise make every decision wait for the vault.
            key = keys.person_key(conn, app.state.vault, application.application_id)
            sealed = keys.seal(key, [inputs, features])
            row = conn.execute(
                RECORD,
                (
                    application.application_id,
                    application.supplier,
                    sealed,
                    model_sha256,
                    adapter.CODE_SHA256,
                    cutoff,
                    score,
                    adapter.answer(score, cutoff),
                ),
            ).fetchone()
            audit.append(conn, audit.decision_entry(row | {"sealed": sealed}))
        return row

    @app.get("/v1/decisions/{decision_id}")
    def read(decision_id: UUID):
        with app.state.pool.connection() as conn:
            row = conn.execute(f"SELECT {SHOWN} FROM capsule WHERE id = %s", (decision_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "no such decision")
        return row

    return app


def from_env() -> FastAPI:
    app = create_app(
        DATABASE_URL, os.environ["RECOURSE_MODEL"], float(os.environ.get("RECOURSE_CUTOFF", "0.5"))
    )
    console.serve_pages(app)
    return app
