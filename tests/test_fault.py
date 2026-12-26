from pathlib import Path

import pytest
from yaml import YAMLError

from recourse.fault import parse

GOOD = """
kind: unit_error
field: income
where: { supplier: B }
window: { from: 2026-03-03T00:00:00Z, to: 2026-03-20T00:00:00Z }
correction: { multiply_by: 12 }
"""


def test_reads_each_kind():
    assert parse(GOOD).correction.multiply_by == 12
    window = "window: { from: 2026-03-03T00:00:00Z, to: 2026-03-20T00:00:00Z }\n"
    assert parse(window + "kind: wrong_cutoff\ncorrection: { set_cutoff: 0.5 }").where is None
    model = "a" * 64
    assert parse(window + f"kind: wrong_model\ncorrection: {{ use_model: {model} }}").correction.use_model == model


def test_bad_training_needs_five_different_models():
    window = "kind: bad_training\nwindow: { from: 2026-03-03T00:00:00Z, to: 2026-03-20T00:00:00Z }\n"
    models = [str(i) * 64 for i in range(5)]
    assert parse(window + f"correction: {{ use_models: {models} }}").correction.use_models == models
    for bad in (models[:4], models[:4] + models[:1]):
        with pytest.raises(ValueError):
            parse(window + f"correction: {{ use_models: {bad} }}")


@pytest.mark.parametrize(
    "old, new",
    [
        ("kind: unit_error", "kind: something_else"),
        ("field: income", "field: interest_rate"),
        ("field: income", "field: debt_to_income_ratio"),
        ("field: income", "field: income\nnote: extra"),
        ("supplier: B", "supplier: B, state: VT"),
        (", to: 2026-03-20T00:00:00Z", ""),
        ("2026-03-20T00:00:00Z", "2026-03-20T00:00:00"),
        ("2026-03-20T00:00:00Z", "2026-03-01T00:00:00Z"),
        ("multiply_by: 12", "multiply_by: 0"),
        ("multiply_by: 12", "multiply_by: .inf"),
        ("multiply_by: 12", "set_cutoff: 0.5"),
        ("multiply_by: 12", "multiply_by: !!python/object/apply:os.getcwd []"),
    ],
)
def test_refuses_anything_else(old, new):
    assert old in GOOD
    with pytest.raises((ValueError, YAMLError)):
        parse(GOOD.replace(old, new))


def together(*faults):
    return parse("kind: combined\nfaults:\n" + "".join(f"  - {{ {fault} }}\n" for fault in faults))


MARCH = "window: { from: 2026-03-01T00:00:00Z, to: 2026-04-01T00:00:00Z }"
APRIL = "window: { from: 2026-04-01T00:00:00Z, to: 2026-05-01T00:00:00Z }"
INCOME = "kind: unit_error, field: income, correction: { multiply_by: 12 }"
CUTOFF = "kind: wrong_cutoff, correction: { set_cutoff: 0.5 }"


def test_faults_can_be_combined_unless_their_order_would_matter():
    assert len(together(f"{INCOME}, {MARCH}", f"{CUTOFF}, {MARCH}").faults) == 2
    assert together(f"{INCOME}, {MARCH}", f"{INCOME}, {APRIL}")
    assert together(f"{INCOME}, {MARCH}, where: {{ supplier: A }}", f"{INCOME}, {MARCH}, where: {{ supplier: B }}")
    swap = "kind: swapped_fields, fields: [income, loan_amount]"
    for clash in (INCOME, f"{INCOME}, where: {{ supplier: B }}", swap):
        with pytest.raises(ValueError, match="same income"):
            together(f"{INCOME}, {MARCH}", f"{clash}, {MARCH}")
    with pytest.raises(ValueError):
        together(f"{INCOME}, {MARCH}")
    with pytest.raises(ValueError):
        together(f"{INCOME}, {MARCH}", f"kind: combined, faults: [{{ {INCOME}, {MARCH} }}, {{ {CUTOFF}, {MARCH} }}]")


def test_readme_example_is_valid():
    readme = (Path(__file__).parent.parent / "README.md").read_text()
    assert parse(readme.split("```yaml\n")[1].split("```")[0]).field == "income"
