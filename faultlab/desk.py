"""The simulated bank's remedy desk, a separate service with its own database.

It ignores a key it has already seen. DESK_IGNORES_REPEATS=no turns that off, to show what would happen.
"""
import os
import time

import psycopg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from recourse.settings import DATABASE_URL

DESK_URL = os.environ.get("DESK_DATABASE_URL", DATABASE_URL.rsplit("/", 1)[0] + "/recourse_desk")
IGNORES_REPEATS = os.environ.get("DESK_IGNORES_REPEATS", "yes") != "no"
DELAY = float(os.environ.get("DESK_DELAY_SECONDS", "0"))  # between acting and replying

SCHEMA = """
CREATE TABLE seen (key text PRIMARY KEY, application_id text, action text NOT NULL);
CREATE TABLE request (key text NOT NULL);
CREATE TABLE effect (key text NOT NULL, application_id text, action text NOT NULL);
"""


class Remedy(BaseModel):
    key: str
    application_id: str | None
    action: str


app = FastAPI()


@app.post("/remedies")
def receive(remedy: Remedy):
    values = (remedy.key, remedy.application_id, remedy.action)
    with psycopg.connect(DESK_URL) as conn:
        conn.execute("INSERT INTO request VALUES (%s)", (remedy.key,))
        new = conn.execute("INSERT INTO seen VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", values).rowcount == 1
        if not new:
            before = conn.execute("SELECT * FROM seen WHERE key = %s", (remedy.key,)).fetchone()
            if before != values:
                raise HTTPException(409, "this key was used for a different remedy")
        if new or not IGNORES_REPEATS:
            conn.execute("INSERT INTO effect VALUES (%s, %s, %s)", values)
    time.sleep(DELAY)
    return {"repeat": not new}
