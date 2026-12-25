import random

import pytest

from conftest import application
from recourse import model
from recourse.mortgage import debt_ratio, features, harmed
from recourse.train_mortgage import train


def test_same_seed_gives_the_same_model(model_body):
    rng = random.Random(2)
    rows = [(application(rng), rng.random() < 0.7) for _ in range(300)]
    assert train(rows, seed=5, rounds=10) == train(rows, seed=5, rounds=10)


def test_changed_model_is_refused(conn, model_body):
    sha256 = model.save(conn, model_body)
    model.load(conn, sha256)
    conn.execute("UPDATE model SET body = body || '\\x00'")
    with pytest.raises(ValueError, match="does not match its fingerprint"):
        model.load(conn, sha256)


@pytest.mark.parametrize(
    "text, number",
    [(None, None), ("<20%", 15), (">60%", 65), ("30%-<36%", 33), ("50%-60%", 55), ("41", 41)],
)
def test_debt_ratio_bands(text, number):
    assert debt_ratio(text) == number


def test_loan_to_income_needs_both_values():
    base = application(random.Random(3)) | {"loan_amount": 200_000.0}
    assert features(base | {"income": 100.0})[-1] == 2
    assert features(base | {"income": None})[-1] is None
    assert features(base | {"income": 0.0})[-1] is None


def test_only_a_wrong_denial_is_harm():
    assert harmed("denied", "approved")
    assert not harmed("approved", "denied")
    assert not harmed("denied", "denied")
