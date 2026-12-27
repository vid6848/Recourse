import json
import random
from datetime import datetime, timedelta, timezone

import pytest

from conftest import OPERATOR, application, request
from recourse import model
from recourse.clues import Release, read, releases, usual
from recourse.correct import correct
from recourse.fault import build
from recourse.monitor import LIMIT, alarms, describe
from recourse.settings import adapter
from recourse.theory import CLEAR, confirmed_by_rule, test
from recourse.train_mortgage import train

START = datetime(2026, 3, 1, tzinfo=timezone.utc)
FIELD = "loan_to_value_ratio"


def history(change=lambda inputs: inputs, seed=1):
    """2,000 decisions. Supplier B's inputs pass through `change` from number 800 to 1,400."""
    rng, rows = random.Random(seed), []
    for i in range(2000):
        inputs, supplier = application(rng), rng.choice("AB")
        if supplier == "B" and 800 <= i < 1400:
            inputs = change(inputs)
        rows.append({"seq": i + 1, "supplier": supplier, "decided_at": START + timedelta(seconds=i), "inputs": inputs,
                     "model_sha256": "a" * 64, "cutoff": 0.5})
    return rows


def fraction(inputs):
    return inputs | {FIELD: inputs[FIELD] / 100}


def unit(by, supplier="B", field=FIELD, start=800, end=1400):
    window = {"from": START + timedelta(seconds=start), "to": START + timedelta(seconds=end)}
    return build({"kind": "unit_error", "field": field, "where": {"supplier": supplier}, "window": window,
                  "correction": {"multiply_by": by}})


def test_a_quiet_history_raises_no_alarm():
    assert [alarms(None, history(seed=seed), adapter) for seed in range(5)] == [[]] * 5


def test_the_shift_is_found_with_its_supplier_and_dates():
    (alarm,) = alarms(None, history(fraction), adapter)
    assert (alarm.supplier, alarm.field) == ("B", FIELD)
    assert abs((alarm.start - START).total_seconds() - 800) < 10
    assert abs((alarm.end - START).total_seconds() - 1400) < 10


def test_values_that_go_missing_are_noticed():
    (alarm,) = alarms(None, history(lambda inputs: inputs | {FIELD: None}), adapter)
    assert (alarm.missing_before, alarm.missing_during) == (0, 1)


@pytest.mark.parametrize(
    "theory, confirmed, reason",
    [
        (unit(100), True, "normal again"),
        (unit(12), False, "still too low"),
        (unit(1000), False, "still too high"),
        (unit(100, supplier="A"), False, "looked normal"),
        (unit(100, field="income"), False, "looked normal"),
        (unit(100, start=0, end=500), False, "looked normal"),
        (unit(100, supplier="Z"), False, "too few"),
    ],
)
def test_only_the_right_correction_is_confirmed(theory, confirmed, reason):
    verdict = test(history(fraction), [], theory)
    assert verdict.confirmed == confirmed and reason in verdict.reason


def test_a_real_change_in_applicants_is_not_a_unit_error():
    rng = random.Random(5)
    rows = history(lambda inputs: inputs | {"loan_amount": rng.uniform(20_000, 150_000)})
    (alarm,) = alarms(None, rows, adapter)
    for by in (1, 2, 4, 5, 6, 10, alarm.before / alarm.during):
        assert not test(rows, [], unit(by, field="loan_amount")).confirmed


def smaller_loans(inputs):
    """What a campaign for small loans brings: loans are half as large, and the homes are all of a middling price."""
    return inputs | {"loan_amount": inputs["loan_amount"] / 2, "property_value": 400_000 + inputs["property_value"] / 10}


def test_a_unit_error_is_not_believed_if_the_applicants_changed_too():
    rows = history(smaller_loans)
    raised = alarms(None, rows, adapter)
    assert {alarm.field for alarm in raised} == {"loan_amount", "property_value"}
    assert test(rows, [], unit(2, field="loan_amount")).confirmed  # on its own, this input looks like a unit error
    assert confirmed_by_rule(rows, [], raised) == []


@pytest.mark.parametrize(
    "field, value", [(FIELD, None), (FIELD, 60.0), ("debt_to_income_ratio", None), ("debt_to_income_ratio", ">60%")]
)
def test_values_that_no_correction_explains_are_lost(field, value):
    rows = history(lambda inputs: inputs | {field: value})
    raised = alarms(None, rows, adapter)
    (found,) = confirmed_by_rule(rows, [], raised)
    assert (found.kind, found.field, found.where.supplier) == ("lost_values", field, "B")
    assert test(rows, [], found).confirmed
    assert not test(rows, [], found.model_copy(update={"field": "income"})).confirmed


@pytest.mark.parametrize(
    "change",
    [
        lambda inputs, number: inputs | {"loan_term": 360.0},  # stuck at the value that most people have anyway
        lambda inputs, number: inputs | {"loan_term": inputs["loan_term"] / (12 if number % 5 == 0 else 1)},  # one in five
    ],
)
def test_faults_that_leave_most_values_ordinary_are_noticed(change):
    rows = history()
    for i, row in enumerate(rows):
        row["inputs"]["loan_term"] = 360.0 if i % 4 else 180.0
        if row["supplier"] == "B" and 800 <= i < 1400:
            row["inputs"] = change(row["inputs"], i)
    raised = alarms(None, rows, adapter)
    assert {(alarm.supplier, alarm.field) for alarm in raised} == {("B", "loan_term")}
    (found,) = confirmed_by_rule(rows, [], raised)
    assert (found.kind, found.field) == ("lost_values", "loan_term") and test(rows, [], found).confirmed


def test_a_weak_alarm_blames_nothing():
    """A few more of supplier B's applicants ask for large loans. That deserves an alarm, but not a suggested fault."""
    rng = random.Random(3)
    rows = history(lambda inputs: inputs | {"loan_amount": max(inputs["loan_amount"], rng.uniform(20_000, 800_000))})
    (alarm,) = raised = alarms(None, rows, adapter)
    assert alarm.field == "loan_amount" and LIMIT < alarm.distance < CLEAR
    assert confirmed_by_rule(rows, [], raised) == []


def test_two_faults_of_one_supplier_explain_each_other():
    rows = history(lambda inputs: fraction(inputs) | {"loan_amount": inputs["loan_amount"] / 12})
    raised = alarms(None, rows, adapter)
    assert {fault.field for fault in confirmed_by_rule(rows, [], raised)} == {FIELD, "loan_amount"}
    known = [unit(100)]
    left = [alarm for alarm in raised if alarm.field == "loan_amount"]
    assert [fault.field for fault in confirmed_by_rule(rows, [], left, known)] == ["loan_amount"]
    assert confirmed_by_rule(rows, [], left) == []  # without the other fault, the applicants may have changed


def test_settings_must_go_back_to_what_was_in_use(client, conn, model_body):
    rng = random.Random(6)
    for i in range(200):
        client.post("/v1/decisions", json=request(application(rng), f"a-{i}"))
    body = train([(application(rng), rng.random() < 0.5) for _ in range(300)], rounds=10)
    old, other = conn.execute("SELECT sha256 FROM model").fetchone()[0], model.save(conn, body)
    rows = read(conn, OPERATOR)
    for row in rows[100:]:  # as if the other model had made these
        row["model_sha256"] = other
        row["score"] = model.score(model.load(conn, other), row["features"])
        row["answer"] = adapter.answer(row["score"], 0.5)
    (release,) = found = releases(conn, rows, adapter)
    assert (release.old, release.new) == (old, other) and release.changed > 0.1
    window = {"from": release.start, "to": release.end}

    def theory(sha256, **more):
        return build({"kind": "wrong_model", "window": window, "correction": {"use_model": sha256}} | more)

    assert test(rows, found, theory(old)).confirmed
    assert "in use before" in test(rows, found, theory(other)).reason
    assert "every supplier" in test(rows, found, theory(old, where={"supplier": "A"})).reason
    harmless = [Release("model", old, other, release.start, release.end, 0.0)]
    assert "harmless" in test(rows, harmless, theory(old)).reason


def test_swapped_inputs():
    def swap(inputs):
        return inputs | {"loan_amount": inputs[FIELD], FIELD: inputs["loan_amount"]}

    rows = history(swap)
    (found,) = confirmed_by_rule(rows, [], alarms(None, rows, adapter))
    assert found.kind == "swapped_fields" and set(found.fields) == {"loan_amount", FIELD}
    wrong = found.model_copy(update={"fields": ["loan_amount", "property_value"]})
    assert not test(rows, [], wrong).confirmed
    before, after = rows[900:1400], history()[900:1400]
    assert all(correct([found], a, adapter)[0] == b["inputs"] for a, b in zip(before, after, strict=True) if a["supplier"] == "B")


def test_rules_alone_find_a_simple_unit_error():
    rows = history(fraction)
    (theory,) = confirmed_by_rule(rows, [], alarms(None, rows, adapter))
    assert theory.correction.multiply_by == 100


def test_usual_values_belong_to_nobody():
    rows = history()[:600]
    exact = {row["inputs"]["loan_amount"] for row in rows}
    assert 20 < len(usual(rows, "loan_amount")) <= 51 and not exact & set(usual(rows, "loan_amount"))
    rows[0]["inputs"]["debt_to_income_ratio"] = "37"
    seen = usual(rows, "debt_to_income_ratio")
    assert "41" in seen and None in seen and "37" not in seen


def test_alarms_show_no_single_value():
    rows = history(fraction)
    exact = {value for row in rows for value in row["inputs"].values() if isinstance(value, float) and value != round(value)}
    text = " ".join(describe(alarm) for alarm in alarms(None, rows, adapter))
    assert not any(str(value) in text for value in exact) and "a-" not in json.dumps(text)
