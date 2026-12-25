"""A simulated bank that sends applications to the real API, in its own database."""
import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime

import httpx
import psycopg

from recourse import schema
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


@contextmanager
def serving(model_sha256: str, cutoff: float):
    """A client for the real API, running in its own process."""
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = str(free.getsockname()[1])
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "--factory", "recourse.api:from_env"]
        + ["--port", port, "--log-level", "warning"],
        env=os.environ
        | {"RECOURSE_DATABASE_URL": LAB_URL, "RECOURSE_MODEL": model_sha256, "RECOURSE_CUTOFF": str(cutoff)},
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30) as api:
            while True:
                try:
                    api.get("/openapi.json")
                    break
                except httpx.ConnectError:
                    if server.poll() is not None:
                        raise RuntimeError("the API did not start") from None
                    time.sleep(0.02)
            yield api
    finally:
        server.terminate()
        server.wait()


def decide(model_sha256: str, cutoff: float, requests: list[dict]) -> dict[str, str]:
    """Send every request and return the answer for each application."""
    with serving(model_sha256, cutoff) as api, ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda body: api.post("/v1/decisions", json=body), requests))
    for reply in replies:
        reply.raise_for_status()
    return {r["application_id"]: r["answer"] for r in (reply.json() for reply in replies)}
