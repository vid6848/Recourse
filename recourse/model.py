"""Store, load and run models by fingerprint. The API and replay share this code."""
import hashlib

from recourse.settings import adapter

if hasattr(adapter, "open_model"):
    runner = adapter
else:  # imported only when needed, because XGBoost and PyTorch can crash each other on a Mac
    from recourse import boosted as runner


def save(conn, body: bytes) -> str:
    sha256 = hashlib.sha256(body).hexdigest()
    conn.execute(
        "INSERT INTO model (sha256, body) VALUES (%s, %s) ON CONFLICT DO NOTHING", (sha256, body)
    )
    return sha256


opened = {}  # the last few models, because a worker needs the same ones for each batch and a large one takes seconds
KEPT = 6


def load(conn, sha256: str):
    # The database works out the fingerprint each time, so a change is noticed without sending a large model again.
    row = conn.execute("SELECT encode(sha256(body), 'hex') FROM model WHERE sha256 = %s", (sha256,)).fetchone()
    if row is None:
        raise LookupError(f"no model {sha256}")
    if row[0] != sha256:
        raise ValueError(f"stored model does not match its fingerprint {sha256}")
    if sha256 not in opened:
        (body,) = conn.execute("SELECT body FROM model WHERE sha256 = %s", (sha256,)).fetchone()
        if hashlib.sha256(body).hexdigest() != sha256:
            raise ValueError(f"stored model does not match its fingerprint {sha256}")
        while len(opened) >= KEPT:
            del opened[next(iter(opened))]
        opened[sha256] = runner.open_model(body)
    return opened[sha256]


def score(ready, features: list) -> float:
    return runner.score(ready, features)
