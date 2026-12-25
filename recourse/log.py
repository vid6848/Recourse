"""An append-only log of decisions and case events, kept as a Merkle tree (RFC 6962).

Changing, removing or reordering an old entry changes the root, which the vault signs.
"""
import hashlib
import json
from datetime import timezone
from functools import cache

from psycopg.rows import tuple_row


def record_sha256(capsule: dict) -> str:
    """Fingerprint of a whole decision record. The encrypted part is random, so its contents cannot be guessed."""
    fields = [
        str(capsule["id"]),
        capsule["seq"],
        capsule["decided_at"].astimezone(timezone.utc).isoformat(),
        capsule["application_id"],
        capsule["supplier"],
        capsule["sealed"].hex(),
        capsule["model_sha256"],
        capsule["code_sha256"],
        capsule["cutoff"],
        capsule["score"],
        capsule["answer"],
    ]
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def decision_entry(capsule: dict) -> str:
    return json.dumps({"kind": "decision", "seq": capsule["seq"], "record": record_sha256(capsule)})


def covers(owed: list[tuple[int, str]]) -> str:
    """Fingerprint of a list of remedies, as (decision number, action). It holds no application IDs."""
    return hashlib.sha256(json.dumps(sorted(map(list, owed)), separators=(",", ":")).encode()).hexdigest()


def append(conn, entry: str, case_id: int | None = None):
    """Call inside the transaction that makes the change, and last, because the log stays locked until commit."""
    conn.execute(
        "WITH next AS (UPDATE log_head SET last = last + 1 RETURNING last)"
        " INSERT INTO log (position, case_id, entry) SELECT last, %s, %s FROM next",
        (case_id, entry),
    )


def append_event(conn, case_id: int, kind: str, **details):
    """Case events are numbered 1, 2, 3 and so on, so that a missing one shows."""
    cursor = conn.cursor(row_factory=tuple_row)
    cursor.execute("SELECT 1 FROM log_head FOR UPDATE")
    n = cursor.execute("SELECT count(*) + 1 FROM log WHERE case_id = %s", (case_id,)).fetchone()[0]
    append(conn, json.dumps({"kind": kind, "case": case_id, "n": n, **details}), case_id)


class Tree:
    # shortcut: every entry is read and hashed for each checkpoint, fine to about a million. Store subtree hashes after that.
    def __init__(self, entries: list[bytes]):
        self.leaves = [hashlib.sha256(b"\x00" + entry).digest() for entry in entries]
        self.node = cache(self.node)

    def node(self, low: int, high: int) -> bytes:
        """Hash of the leaves from low up to, but not including, high."""
        if high - low == 0:
            return hashlib.sha256().digest()
        if high - low == 1:
            return self.leaves[low]
        middle = split(low, high)
        return hashlib.sha256(b"\x01" + self.node(low, middle) + self.node(middle, high)).digest()

    def root(self) -> bytes:
        return self.node(0, len(self.leaves))

    def inclusion(self, index: int) -> list[bytes]:
        """The hashes that lead from one leaf to the root."""
        low, high, path = 0, len(self.leaves), []
        while high - low > 1:
            middle = split(low, high)
            if index < middle:
                path.append(self.node(middle, high))
                high = middle
            else:
                path.append(self.node(low, middle))
                low = middle
        return path[::-1]

    def consistency(self, size: int) -> list[bytes]:
        """The hashes that show the first `size` leaves have not changed since."""
        if not 0 <= size <= len(self.leaves):
            raise LookupError("the earlier checkpoint is longer than this log")
        if size == 0:
            return []
        low, high, path = 0, len(self.leaves), []
        while size != high:
            middle = split(low, high)
            if size <= middle:
                path.append(self.node(middle, high))
                high = middle
            else:
                path.append(self.node(low, middle))
                low = middle
        if low > 0:
            path.append(self.node(low, high))
        return path[::-1]


def split(low: int, high: int) -> int:
    """The left side is the largest power of two smaller than the whole."""
    return low + (1 << (high - low - 1).bit_length() - 1)


def read(conn) -> tuple[str, list[str]]:
    """The log's own ID and every entry, in order."""
    cursor = conn.cursor(row_factory=tuple_row)
    log_id = str(cursor.execute("SELECT id FROM log_head").fetchone()[0])
    return log_id, [row[0] for row in cursor.execute("SELECT entry FROM log ORDER BY position")]


def checkpoint(vault, log_id: str, tree: Tree) -> dict:
    size, root = len(tree.leaves), tree.root().hex()
    text = f"recourse log checkpoint\n{log_id}\n{size}\n{root}\n"
    return {"log": log_id, "size": size, "root": root, "signature": vault.sign(text.encode())}
