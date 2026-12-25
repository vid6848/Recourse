"""Store, load and run models by fingerprint. The API and replay share this code."""
import hashlib

import numpy as np
import xgboost as xgb


def save(conn, body: bytes) -> str:
    sha256 = hashlib.sha256(body).hexdigest()
    conn.execute(
        "INSERT INTO model (sha256, body) VALUES (%s, %s) ON CONFLICT DO NOTHING", (sha256, body)
    )
    return sha256


def load(conn, sha256: str) -> xgb.Booster:
    row = conn.execute("SELECT body FROM model WHERE sha256 = %s", (sha256,)).fetchone()
    if row is None:
        raise LookupError(f"no model {sha256}")
    if hashlib.sha256(row[0]).hexdigest() != sha256:
        raise ValueError(f"stored model does not match its fingerprint {sha256}")
    booster = xgb.Booster({"nthread": 1})
    booster.load_model(bytearray(row[0]))
    return booster


def score(booster: xgb.Booster, features: list[float | None]) -> float:
    row = np.array([features], dtype=np.float32)  # None becomes NaN, which means missing
    return float(booster.inplace_predict(row)[0])
