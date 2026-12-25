"""One encryption key for each person. The database stores it locked, and only the vault can unlock it.

Run: uv run python -m recourse.keys destroy <application id>
"""
import json
import os
import sys
from itertools import batched
from uuid import uuid4

import psycopg
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from recourse.settings import DATABASE_URL
from recourse.vault import Vault

BATCH = 200  # the vault refuses a request with more than 1,000 strings, and each key takes two


def seal(key: bytes, value) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, json.dumps(value).encode(), None)


def unseal(key: bytes, sealed: bytes):
    return json.loads(AESGCM(key).decrypt(sealed[:12], sealed[12:], None))


def person_key(conn, vault: Vault, application_id: str) -> bytes:
    """This person's key, made on first use. Call inside the transaction that uses it."""
    find = "SELECT wrapped FROM person_key WHERE application_id = %s"
    row = conn.execute(find, (application_id,)).fetchone()
    if row is None:
        key, wrapped = vault.new_person_key()
        made = conn.execute(
            "INSERT INTO person_key (application_id, wrapped) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (application_id, wrapped),
        )
        if made.rowcount == 1:
            return key
        row = conn.execute(find, (application_id,)).fetchone()  # another request made it first
    (key,) = vault.unwrap("people", [row["wrapped"]])
    if key is None:
        raise ValueError("this person's key is damaged")
    return key


def unlock(conn, vault: Vault, capsules, case_id: int | None = None):
    """Add `inputs` and `features` to each capsule, or None for both if its key is gone.

    With a case, only the keys shared with that case are used.
    """
    name, table = "people", "person_key"
    if case_id is not None:
        name = conn.execute("SELECT vault_key FROM recall_case WHERE id = %s", (case_id,)).fetchone()[0]
        table = "case_key"
    for batch in batched(capsules, BATCH):
        rows = conn.execute(
            f"SELECT application_id, wrapped FROM {table} WHERE application_id = ANY(%(people)s)"
            + (" AND case_id = %(case)s" if case_id is not None else ""),
            {"people": [capsule["application_id"] for capsule in batch], "case": case_id},
        ).fetchall()
        found = dict(zip((row[0] for row in rows), vault.unwrap(name, [row[1] for row in rows]), strict=True))
        for capsule in batch:
            key, inputs, features = found.get(capsule["application_id"]), None, None
            if key:
                try:
                    inputs, features = unseal(key, capsule["sealed"])
                except InvalidTag:
                    pass  # locked with an earlier key that was destroyed, or changed since
            yield capsule | {"inputs": inputs, "features": features}


def share(conn, vault: Vault, case_id: int, application_ids: list[str]):
    """Copy these people's keys, locked with a new key that opens this case only."""
    name = f"case-{uuid4()}"
    vault.new_case_key(name)
    conn.execute("UPDATE recall_case SET vault_key = %s WHERE id = %s", (name, case_id))
    # The lock makes `destroy` wait, so that it also finds the copies made here.
    rows = conn.execute(
        "SELECT application_id, wrapped FROM person_key WHERE application_id = ANY(%s) FOR KEY SHARE", (application_ids,)
    ).fetchall()
    for batch in batched(rows, BATCH):
        unlocked = vault.unwrap("people", [wrapped for _, wrapped in batch])
        whole = [(person, key) for (person, _), key in zip(batch, unlocked, strict=True) if key]
        if whole:
            wrapped = vault.wrap(name, [key for _, key in whole])
            conn.cursor().executemany(
                "INSERT INTO case_key (case_id, application_id, wrapped) VALUES (%s, %s, %s)",
                [(case_id, person, each) for (person, _), each in zip(whole, wrapped, strict=True)],
            )


def end_access(conn, vault: Vault):
    """Delete the key of every case that has finished replaying. Safe to repeat after a crash."""
    finished = conn.execute(
        "SELECT id, vault_key FROM recall_case WHERE vault_key IS NOT NULL AND NOT EXISTS"
        " (SELECT 1 FROM job WHERE case_id = recall_case.id AND kind = 'replay' AND done_at IS NULL)"
    ).fetchall()
    for case_id, name in finished:
        vault.delete_case_key(name)
        with conn.transaction():
            conn.execute("DELETE FROM case_key WHERE case_id = %s", (case_id,))
            conn.execute("UPDATE recall_case SET vault_key = NULL WHERE id = %s", (case_id,))


def destroy(conn, application_id: str) -> bool:
    """Make this person's records unreadable for good. False if there was no key."""
    with conn.transaction():
        gone = conn.execute("DELETE FROM person_key WHERE application_id = %s", (application_id,))
        conn.execute("DELETE FROM case_key WHERE application_id = %s", (application_id,))
    return gone.rowcount == 1


def main():
    if len(sys.argv) != 3 or sys.argv[1] != "destroy":
        raise SystemExit(__doc__)
    with psycopg.connect(DATABASE_URL) as conn:
        if not destroy(conn, sys.argv[2]):
            raise SystemExit("no key for this person")
    print("destroyed")


if __name__ == "__main__":
    main()
