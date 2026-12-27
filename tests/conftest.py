import os
import random

import psycopg
import pytest
from fastapi.testclient import TestClient

from recourse import keys, model, schema
from recourse.settings import DATABASE_URL, secret
from recourse.vault import Vault

TEST_DB = os.environ.get("RECOURSE_TEST_DB", "recourse_test")  # so that groups of tests can run side by side
TEST_URL = DATABASE_URL.rsplit("/", 1)[0] + f"/{TEST_DB}"
OPERATOR = Vault(secret("RECOURSE_OPERATOR_TOKEN"))
WORKER = Vault(secret("RECOURSE_WORKER_TOKEN"))


def application(rng: random.Random) -> dict:
    return {
        "income": rng.choice([None, round(rng.uniform(20, 300), 3)]),
        "loan_amount": rng.uniform(20_000, 900_000),
        "property_value": rng.uniform(50_000, 1_500_000),
        "loan_to_value_ratio": rng.uniform(10, 110),
        "debt_to_income_ratio": rng.choice([None, "<20%", "20%-<30%", "41", "50%-60%", ">60%"]),
        "loan_term": 360.0,
        "loan_purpose": 1.0,
        "loan_type": 1.0,
        "lien_status": 1.0,
        "occupancy_type": 1.0,
    }


def request(inputs: dict, application_id: str = "a-1", supplier: str = "A") -> dict:
    return {"application_id": application_id, "supplier": supplier, "inputs": inputs}


def reseal(conn, seq: int, change):
    """Rewrite one record's inputs and model inputs, as someone holding the keys could."""
    person, sealed = conn.execute("SELECT application_id, sealed FROM capsule WHERE seq = %s", (seq,)).fetchone()
    (wrapped,) = conn.execute("SELECT wrapped FROM person_key WHERE application_id = %s", (person,)).fetchone()
    (key,) = OPERATOR.unwrap("people", [wrapped])
    sealed = keys.seal(key, change(*keys.unseal(key, sealed)))
    conn.execute("UPDATE capsule SET sealed = %s WHERE seq = %s", (sealed, seq))


@pytest.fixture(scope="session")
def model_body():
    from recourse.train_mortgage import train  # here, because the tests about comments must not load XGBoost

    rng = random.Random(1)
    applications = [application(rng) for _ in range(500)]
    rows = [(a, a["loan_to_value_ratio"] + rng.gauss(0, 20) < 75) for a in applications]
    return train(rows, rounds=30)


@pytest.fixture
def conn():
    with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {TEST_DB}")
    with psycopg.connect(TEST_URL, autocommit=True) as connection:
        schema.create(connection)
        yield connection


@pytest.fixture
def client(conn, model_body):
    from recourse.api import create_app

    sha256 = model.save(conn, model_body)
    with TestClient(create_app(TEST_URL, sha256, cutoff=0.5), base_url="http://127.0.0.1") as test_client:
        yield test_client
