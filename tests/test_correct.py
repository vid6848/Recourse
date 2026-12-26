import random

import pytest

from conftest import application
from recourse.correct import correct
from recourse.fault import parse
from recourse.settings import adapter

WINDOW = "window: { from: 2026-03-03T00:00:00Z, to: 2026-03-20T00:00:00Z }\n"
MONTHLY = parse(WINDOW + "kind: unit_error\nfield: income\ncorrection: { multiply_by: 12 }")


def capsule(**change):
    inputs = application(random.Random(1)) | {"income": 5.0} | change
    return {"inputs": inputs, "model_sha256": "a" * 64, "cutoff": 0.65}


def test_unit_error_changes_only_its_field():
    before = capsule()
    inputs, models, cutoff = correct([MONTHLY], before, adapter)
    assert inputs == before["inputs"] | {"income": 60.0}
    assert (models, cutoff) == (["a" * 64], 0.65)
    assert before["inputs"]["income"] == 5.0


def test_missing_value_stays_missing():
    assert correct([MONTHLY], capsule(income=None), adapter)[0]["income"] is None


def test_impossible_correction_is_an_error():
    with pytest.raises(ValueError):
        correct([MONTHLY], capsule(income=9e11), adapter)


def test_cutoff_and_model():
    fault = parse(WINDOW + "kind: wrong_cutoff\ncorrection: { set_cutoff: 0.5 }")
    assert correct([fault], capsule(), adapter)[2] == 0.5
    fault = parse(WINDOW + f"kind: wrong_model\ncorrection: {{ use_model: {'b' * 64} }}")
    assert correct([fault], capsule(), adapter)[1] == ["b" * 64]
