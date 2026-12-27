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


def load(conn, sha256: str):
    row = conn.execute("SELECT body FROM model WHERE sha256 = %s", (sha256,)).fetchone()
    if row is None:
        raise LookupError(f"no model {sha256}")
    if hashlib.sha256(row[0]).hexdigest() != sha256:
        raise ValueError(f"stored model does not match its fingerprint {sha256}")
    return runner.open_model(row[0])


def score(opened, features: list) -> float:
    return runner.score(opened, features)
