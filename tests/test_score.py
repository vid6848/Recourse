import random
from dataclasses import replace

from conftest import OPERATOR, application
from faultlab.bank import decide, empty_lab
from faultlab.scenarios import Scenario, Settings
from faultlab.score import run
from recourse import model

SETTINGS = Settings(share=0.5, start=0.2, end=0.8, pay_periods=12, cutoff=0.5, seed=0)


def test_score_is_perfect_for_the_right_fault_and_poor_for_a_wrong_one(model_body):
    rng = random.Random(31)
    requests = [
        {"application_id": str(i), "supplier": rng.choice("AB"), "inputs": application(rng)} for i in range(300)
    ]
    with empty_lab() as conn:
        sha256 = model.save(conn, model_body)
        clean = decide(sha256, 0.5, requests)
        fault = "kind: unit_error\nfield: loan_to_value_ratio\nwhere: { supplier: B }\ncorrection: { multiply_by: 0.5 }\n"
        doubled = Scenario("doubled", fault, sha256, 0.5, "loan_to_value_ratio", by=0.5)
        right = run(conn, OPERATOR, doubled, requests, clean, SETTINGS, sha256)
        wrong = replace(doubled, name="wrong", fault=fault.replace("0.5", "0.95"))
        wrong = run(conn, OPERATOR, wrong, requests, clean, SETTINGS, sha256)
    assert right["Truly harmed"] == wrong["Truly harmed"] > 10
    assert (right["Found"], right["Flagged correctly"]) == ("100.0%", "100.0%")
    assert float(wrong["Found"].rstrip("%")) < 50
