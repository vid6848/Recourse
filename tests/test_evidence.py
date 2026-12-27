"""Try to cheat the verifier. Each test keeps a list of what got through, which must stay empty."""
import copy
import json
import subprocess
from pathlib import Path

import pytest
from psycopg.rows import dict_row

from conftest import OPERATOR, WORKER
from recourse.case import approve, list_sha256, open_case
from recourse.evidence import export
from recourse.log import Tree, checkpoint, covers, decision_entry, read
from recourse.worker import work
from test_case import decide, ended
from test_send import Business
from test_worker import LOOSER


@pytest.fixture(scope="session")
def verify(tmp_path_factory):
    """Run the Go verifier. Returns (accepted, what it printed)."""
    folder = tmp_path_factory.mktemp("verifier")
    source = Path(__file__).parent.with_name("verifier")
    subprocess.run(["go", "build", "-C", source, "-o", folder / "verifier", "."], check=True)
    (folder / "log.pub").write_text(OPERATOR.log_public_key())

    def run(evidence, since=None, key=folder / "log.pub"):
        (folder / "evidence.json").write_text(evidence if isinstance(evidence, str) else json.dumps(evidence))
        command = [folder / "verifier", "-key", key]
        if since:
            (folder / "since.json").write_text(json.dumps(since))
            command += ["-since", folder / "since.json"]
        done = subprocess.run([*command, folder / "evidence.json"], capture_output=True, text=True)
        assert done.returncode in (0, 1), done.stderr  # 2 means it did not run, or crashed
        return done.returncode == 0, done.stdout

    return run


def now_checkpoint(conn):
    log_id, entries = read(conn)
    return checkpoint(OPERATOR, log_id, Tree([entry.encode() for entry in entries]))


@pytest.fixture
def earlier(client, conn):
    """A finished case of 40 people, and a checkpoint saved before it was opened."""
    decide(client, 40)
    saved = now_checkpoint(conn)
    case_id = open_case(conn, OPERATOR, ended(LOOSER), "asha")
    while work(conn, WORKER, None, "w"):
        pass
    for name in ("ravi", "meera"):
        approve(conn, case_id, name, list_sha256(conn, case_id))
    while work(conn, WORKER, Business().client(), "w"):
        pass
    return saved


def test_a_real_file_is_accepted(conn, earlier, verify):
    accepted, text = verify(export(conn, OPERATOR, 1, earlier), earlier)
    owed = conn.execute("SELECT count(*) FROM remedy").fetchone()[0]
    assert accepted, text
    assert f"Exposed 40, touched 40, changed {owed}, harmed {owed}, cannot tell 0" in text
    assert 'proposed by "asha", approved by ["meera","ravi"]' in text and "first 40 log entries" in text
    accepted, text = verify(export(conn, OPERATOR, 1))
    assert accepted and "NOT CHECKED" in text


def test_it_holds_no_application_ids_or_inputs(conn, earlier):
    text = json.dumps(export(conn, OPERATOR, 1, earlier))
    assert "A-" not in text and "income" not in text


def edits(value, path=()):
    """(where, edited copy) for every value in the file, and for every list with an item removed, repeated or moved."""
    if isinstance(value, dict):
        for name, inner in value.items():
            yield f"{path} without {name}", {k: v for k, v in value.items() if k != name}
            for where, changed in edits(inner, (*path, name)):
                yield where, value | {name: changed}
    elif isinstance(value, list):
        for i, inner in enumerate(value):
            if i < 3 or i >= len(value) - 2 or path == ("events",):  # the middle of a long list adds nothing new
                yield f"{path} removed {i}", value[:i] + value[i + 1 :]
                yield f"{path} repeated {i}", value[: i + 1] + value[i:]
                for where, changed in edits(inner, (*path, i)):
                    yield where, value[:i] + [changed] + value[i + 1 :]
        if len(value) > 1 and path != ("decisions",):  # decisions may come in any order
            yield f"{path} swapped", [value[1], value[0], *value[2:]]
    elif isinstance(value, int):
        yield f"{path} + 1", value + 1
        yield f"{path} - 1", value - 1
    elif isinstance(value, str):
        yield f"{path} first letter", ("1" if value[0] != "1" else "2") + value[1:]
        yield f"{path} cut short", value[:-1]


def test_every_edited_file_is_rejected(conn, earlier, verify):
    real = export(conn, OPERATOR, 1, earlier)
    tried = list(edits(real))
    got_through = [where for where, changed in tried if verify(changed, earlier)[0]]
    assert got_through == [] and len(tried) > 300
    print(len(tried), "edited files rejected")


def test_changing_words_inside_a_logged_entry_is_rejected(conn, earlier, verify):
    text = json.dumps(export(conn, OPERATOR, 1, earlier))
    for old, new in [("harmed", "touched"), ("asha", "john"), ("ravi", "john"), ("0.3", "0.4"), ("reconsider", "specialist")]:
        assert old in text and not verify(text.replace(old, new), earlier)[0]


def test_another_key_or_another_log_is_rejected(conn, earlier, verify, tmp_path):
    real = export(conn, OPERATOR, 1, earlier)
    (tmp_path / "other.pub").write_text("A" * 43 + "=")
    assert not verify(real, earlier, tmp_path / "other.pub")[0]
    other = checkpoint(OPERATOR, "00000000-0000-0000-0000-000000000000", Tree([e.encode() for e in read(conn)[1][:40]]))
    accepted, text = verify(real, other)
    assert not accepted and "another log" in text


@pytest.mark.parametrize(
    "change",
    [
        "score = score + 1e-15",
        "answer = 'approved'",
        "cutoff = 0.500001",
        "supplier = 'Z'",
        "application_id = 'someone else'",
        "decided_at = decided_at + interval '1 microsecond'",
        "sealed = set_byte(sealed, 20, (get_byte(sealed, 20) + 1) % 256)",
        "code_sha256 = 'other'",
        "id = gen_random_uuid()",
    ],
)
def test_an_edited_database_record_is_rejected(conn, earlier, verify, change):
    conn.execute(f"UPDATE capsule SET {change} WHERE seq = (SELECT min(seq) FROM capsule WHERE answer = 'denied')")
    accepted, text = verify(export(conn, OPERATOR, 1, earlier), earlier)
    assert not accepted and "not in the signed log" in text


def test_a_rewritten_log_is_rejected_only_with_an_earlier_checkpoint(conn, earlier, verify):
    """Edit a record and its log entry, then have the vault sign the new log."""
    conn.execute("UPDATE capsule SET score = 0.9 WHERE seq = 5")
    capsule = conn.cursor(row_factory=dict_row).execute("SELECT * FROM capsule WHERE seq = 5").fetchone()
    conn.execute("UPDATE log SET entry = %s WHERE position = 5", (decision_entry(capsule),))
    forged = export(conn, OPERATOR, 1, earlier)
    accepted, text = verify(forged)
    assert accepted and "NOT CHECKED" in text  # the known limit, which the verifier states
    accepted, text = verify(forged, earlier)
    assert not accepted and "rewritten" in text


def test_a_deleted_event_is_rejected(conn, earlier, verify):
    count = conn.execute("SELECT count(*) FROM log WHERE case_id = 1").fetchone()[0]
    for position in range(41, 41 + count - 1):  # not the last, without which there is nothing to export
        with conn.transaction(force_rollback=True):
            conn.execute("DELETE FROM log WHERE position = %s", (position,))
            assert not verify(export(conn, OPERATOR, 1))[0], position


def signed_case(events, seqs=(1, 2, 3)):
    """A case nobody could make by using Recourse, in a log signed with the real key."""
    entries = [json.dumps({"kind": "decision", "seq": seq, "record": "0" * 64}) for seq in seqs]
    entries += [json.dumps({"case": 1, "n": n, **event}) for n, event in enumerate(events, 1)]
    tree = Tree([entry.encode() for entry in entries])
    items = [{"index": i, "entry": e, "proof": [h.hex() for h in tree.inclusion(i)]} for i, e in enumerate(entries)]
    signed = checkpoint(OPERATOR, "test", tree)
    return {"case": 1, "checkpoint": signed, "since": None, "events": items[len(seqs) :], "decisions": items[: len(seqs)]}


def test_a_signed_case_that_broke_the_rules_is_rejected(verify):
    owed = [[1, "reconsider"], [3, "specialist"]]
    good = [
        {"kind": "opened", "by": "asha", "fault": "{}", "exposed": 3},
        {"kind": "replayed", "results": [[1, "harmed"], [2, "touched"], [3, "cannot tell"]], "owed": owed},
        {"kind": "approved", "by": "ravi", "covers": covers(owed)},
        {"kind": "approved", "by": "meera", "covers": covers(owed)},
        {"kind": "sent", "seq": 1, "action": "reconsider"},
        {"kind": "sent", "seq": 3, "action": "specialist"},
        {"kind": "closed"},
    ]
    accepted, text = verify(signed_case(good))
    assert accepted, text

    def changed(i, **fields):
        events = copy.deepcopy(good)
        events[i] |= fields
        return events

    left = [[3, "specialist"]]
    dropped = {"kind": "dropped", "other": 7, "owed": owed[:1]}
    votes = [{"kind": "approved", "by": by, "covers": covers(left)} for by in ("ravi", "meera")]
    shared = [*good[:3], dropped, *votes, *good[5:]]  # another case already repairs the first person
    accepted, text = verify(signed_case(shared))
    assert accepted and "Left to case 7, which already repairs them: 1" in text, text

    spared = changed(1, results=[[1, "harmed"], [2, "not harmed"], [3, "cannot tell"]])
    accepted, text = verify(signed_case(spared))
    assert accepted and "Not harmed, with any usual value in place of the lost one: 1" in text, text

    broken = {
        "remedy for someone who got the better answer": changed(
            1, results=[[1, "harmed"], [2, "not harmed"], [3, "cannot tell"]], owed=[*owed, [2, "specialist"]]
        ),
        "left to itself": [*good[:3], dropped | {"other": 1}, *votes, *good[5:]],
        "left to no case": [*good[:3], dropped | {"other": 0}, *votes, *good[5:]],
        "left out, but not owed": [*good[:3], dropped | {"owed": [[2, "reconsider"]]}, *votes, *good[5:]],
        "left out without a new vote": [*good[:4], dropped, *good[5:]],
        "left out after sending began": [*good[:6], dropped | {"owed": owed[1:]}, good[6]],
        "left out nobody": [*good[:3], dropped | {"owed": []}, *good[3:]],
        "proposer approved": changed(3, by="asha"),
        "one person approved twice": changed(3, by="ravi"),
        "approved another list": changed(3, covers=covers(owed[:1])),
        "sent before the second approval": [*good[:3], good[4], good[3], *good[5:]],
        "one approval": good[:3] + good[4:],
        "not all sent": good[:5] + good[6:],
        "sent twice": good[:5] + good[4:],
        "sent something else": changed(5, action="reconsider"),
        "sent to someone not owed": changed(5, seq=2),
        "remedy for someone not harmed": changed(1, owed=[*owed, [2, "reconsider"]]),
        "owed twice": changed(1, owed=[owed[0], *owed]),
        "fewer replayed than exposed": changed(0, exposed=4),
        "a person left out": changed(1, results=[[1, "harmed"], [3, "cannot tell"]]),
        "a person counted twice": changed(1, results=[[1, "harmed"], [1, "harmed"], [3, "cannot tell"]]),
        "made-up ring": changed(1, results=[[1, "harmed"], [2, "fine"], [3, "cannot tell"]]),
        "unknown event": [*good[:6], {"kind": "note"}, good[6]],
        "never closed": good[:6],
        "never opened": good[1:],
        "opened twice": [good[0], *good],
        "empty": [],
    }
    assert [name for name, events in broken.items() if verify(signed_case(events))[0]] == []
    assert not verify(signed_case(good, seqs=(1, 2)))[0]
    assert not verify(signed_case(good, seqs=(1, 2, 3, 4)))[0]
    assert not verify(signed_case(good, seqs=(1, 2, 3, 3)))[0]
