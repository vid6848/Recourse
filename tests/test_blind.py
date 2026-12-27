import random

from faultlab import blind
from recourse.fault import build

APPLICATIONS = [
    {"income": 50.0 + i, "loan_amount": 1000.0 * i, "property_value": 2000.0 * i, "loan_to_value_ratio": 60.0, "loan_term": 360.0,
     "debt_to_income_ratio": "41", "loan_purpose": 1.0 + i % 2}
    for i in range(1, 101)
]
MODELS = {"current": "a" * 64, "older": ["b" * 64], "resaved": "c" * 64}


def drawn(group, seed):
    return blind.draw(group, random.Random(seed), ["A", "B"], APPLICATIONS, MODELS)


def test_every_known_fault_has_a_fault_file_and_the_others_have_none():
    for seed in range(200):
        for group, right in (("one known", 1), ("two known", 2), ("unknown", 1), ("real change", 0), ("nothing wrong", 0)):
            changes = drawn(group, seed)
            truths = [build(change.truth) for change in changes if change.truth]
            assert len(truths) == right
            assert all(600 <= change.start < change.end <= blind.APPLICATIONS for change in changes)
            assert blind.right_causes(truths, changes) == bool(right)
            assert not blind.right_causes([], changes) and not blind.right_causes(truths[1:], changes)


def test_the_right_fault_file_undoes_the_fault():
    from recourse.correct import correct
    from recourse import mortgage

    whole = {name: 1.0 for name in mortgage.Input.model_fields}
    for seed in range(200):
        (change,) = drawn("one known", seed)
        if not change.alter:
            continue
        inputs = whole | APPLICATIONS[seed % 100]
        _, got = blind.arrives([change], change.start, {"supplier": change.supplier, "inputs": inputs})
        capsule = {"inputs": got["inputs"], "model_sha256": "", "cutoff": 0.5}
        fixed, _, _ = correct([build(change.truth)], capsule, mortgage)
        assert all(fixed[f] == inputs[f] or abs(fixed[f] / inputs[f] - 1) < 1e-9 for f in blind.FIELDS)
        other = {"supplier": "Z", "inputs": inputs}
        assert blind.arrives([change], change.start, other) == (other, other)


def test_people_who_really_changed_were_received_correctly():
    changed = 0
    for seed in range(200):
        (change,) = drawn("real change", seed)
        request = {"supplier": change.supplier, "inputs": APPLICATIONS[seed % 100]}
        should, did = blind.arrives([change], change.start, request)
        assert should == did and did["inputs"] in APPLICATIONS
        changed += did != request
    assert changed > 100


def test_only_a_complete_and_harmless_repair_is_perfect():
    row = {"error": None, "harmed": 3, "found": 3, "wrong": 0}
    assert blind.perfect(row)
    assert not any(blind.perfect(row | bad) for bad in ({"found": 2}, {"wrong": 1}, {"error": "x"}))
    assert blind.wilson(180, 200) == "180 of 200 (90%, 85% to 93%)"
