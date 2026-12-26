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
def empty_database(name: str):
    """A connection to a new, empty database. Any earlier one with this name is dropped."""
    with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {name}")
    with psycopg.connect(DATABASE_URL.rsplit("/", 1)[0] + f"/{name}", autocommit=True) as conn:
        yield conn


@contextmanager
def empty_lab():
    with empty_database("recourse_lab") as conn:
        schema.create(conn)
        yield conn


def now(conn) -> datetime:
    return conn.execute("SELECT clock_timestamp()").fetchone()[0]


@contextmanager
def serving(*app: str, **env: str):
    """A client for an app, running in its own process. `app` is what uvicorn needs to find it."""
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = str(free.getsockname()[1])
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", *app, "--port", port, "--log-level", "warning"],
        env=os.environ | env,
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30) as client:
            while True:
                try:
                    client.get("/openapi.json")
                    break
                except httpx.ConnectError:
                    if server.poll() is not None:
                        raise RuntimeError(f"{app[-1]} did not start") from None
                    time.sleep(0.02)
            yield client
    finally:
        server.terminate()
        server.wait()


def decide(model_sha256: str, cutoff: float, requests: list[dict], database_url: str = LAB_URL) -> dict[str, str]:
    """Send every request and return the answer for each application."""
    env = {"RECOURSE_DATABASE_URL": database_url, "RECOURSE_MODEL": model_sha256, "RECOURSE_CUTOFF": str(cutoff)}
    with serving("--factory", "recourse.api:from_env", **env) as api, ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda body: api.post("/v1/decisions", json=body), requests))
    for reply in replies:
        reply.raise_for_status()
    return {r["application_id"]: r["answer"] for r in (reply.json() for reply in replies)}
