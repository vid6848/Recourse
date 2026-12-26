import json

import pytest

from faultlab import record
from recourse.settings import secret


def test_the_published_recording_holds_nothing_private():
    files = list(record.FOLDER.iterdir())
    assert {file.name for file in files} == {"recording.json", "evidence-1.json", "log.pub"}
    for file in files:
        assert record.private(file.read_text()) == []
    for text in (secret("RECOURSE_UNSEAL_KEY"), "demo-17", "/Users/someone/recourse", "postgresql://recourse"):
        assert record.private(json.dumps({"said": f"it was {text}."}))


def test_two_runs_that_disagree_are_not_joined():
    def run(harmed):
        return {"replay": [{"case": {"exposed": 9, "rings": {"harmed": harmed}}}], "killed": {}, "started": "", "repair": []}

    assert record.joined(run(3), run(3))["crash"]["killed"] == {}
    with pytest.raises(SystemExit):
        record.joined(run(3), run(4))
