"""A simulated bank that sends applications to the real API, in its own database."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime

import psycopg
from fastapi.testclient import TestClient

from recourse import schema
from recourse.api import create_app
from recourse.settings import DATABASE_URL

LAB_URL = DATABASE_URL.rsplit("/", 1)[0] + "/recourse_lab"


@contextmanager
def empty_lab():
    """A connection to a new, empty lab database. Any earlier lab database is dropped."""
    with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
        admin.execute("DROP DATABASE IF EXISTS recourse_lab WITH (FORCE)")
        admin.execute("CREATE DATABASE recourse_lab")
    with psycopg.connect(LAB_URL, autocommit=True) as conn:
        schema.create(conn)
        yield conn


def now(conn) -> datetime:
    return conn.execute("SELECT clock_timestamp()").fetchone()[0]


def decide(model_sha256: str, cutoff: float, requests: list[dict]) -> dict[str, str]:
    """Send every request and return the answer for each application."""
    with TestClient(create_app(LAB_URL, model_sha256, cutoff)) as api, ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda body: api.post("/v1/decisions", json=body), requests))
    for reply in replies:
        reply.raise_for_status()
    return {r["application_id"]: r["answer"] for r in (reply.json() for reply in replies)}
