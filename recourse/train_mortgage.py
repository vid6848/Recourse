"""Train the loan model and store it. Prints the fingerprint the API needs.

Run: uv run python -m recourse.train_mortgage data/vermont.csv
     uv run python -m recourse.train_mortgage data/vermont.csv --clean  (five models for a bad_training fault)
"""
import csv
import random
import sys

import numpy as np
import psycopg
import xgboost as xgb

from recourse import model, schema
from recourse.mortgage import Input, features
from recourse.settings import DATABASE_URL

PARAMS = {
    "objective": "binary:logistic",
    "tree_method": "hist",
    "max_depth": 4,
    "eta": 0.1,
    "nthread": 1,
}


def to_input(row: dict) -> dict:
    """One line of the public file as an application. Rate and denial reason are never read."""
    values = {name: None if row[name] in ("", "NA", "Exempt") else row[name] for name in Input.model_fields}
    for name, value in values.items():
        if value is not None and name != "debt_to_income_ratio":
            values[name] = float(value)
    return Input(**values).model_dump()


def split(path: str) -> tuple[list, list]:
    """Fixed halves for training and testing, the same ones as experiments/feasibility.py."""
    with open(path) as file:
        rows = [(to_input(row), row["action_taken"] == "1") for row in csv.DictReader(file)]
    order = list(range(len(rows)))
    random.Random(0).shuffle(order)
    half = len(order) // 2
    return [rows[i] for i in order[:half]], [rows[i] for i in order[half:]]


def matrix(rows: list) -> xgb.DMatrix:
    x = np.array([features(inputs) for inputs, _ in rows], dtype=np.float32)
    return xgb.DMatrix(x, label=[approved for _, approved in rows], nthread=1)


def train(rows: list, seed: int = 0, rounds: int = 200) -> bytes:
    booster = xgb.train({**PARAMS, "seed": seed}, matrix(rows), num_boost_round=rounds)
    return bytes(booster.save_raw("ubj"))


def resampled(rows: list, seed: int) -> list:
    """As many rows, drawn at random with repeats. The training itself has no randomness, so a seed alone changes nothing."""
    return random.Random(seed).choices(rows, k=len(rows))


def clean_models(rows: list, count: int = 5) -> list[bytes]:
    return [train(resampled(rows, seed)) for seed in range(1, count + 1)]


def main():
    training, held_out = split(sys.argv[1])
    if "--clean" in sys.argv[2:]:
        with psycopg.connect(DATABASE_URL) as conn:
            schema.create(conn)
            for body in clean_models(training):
                print(model.save(conn, body))
        return
    body = train(training)
    booster = xgb.Booster({"nthread": 1, "eval_metric": "auc"})
    booster.load_model(bytearray(body))
    print(booster.eval(matrix(held_out), "held-out"), file=sys.stderr)
    with psycopg.connect(DATABASE_URL) as conn:
        schema.create(conn)
        print(model.save(conn, body))


if __name__ == "__main__":
    main()
