"""Export what an outsider needs to check a closed case. It holds no application IDs and no inputs.

Run: uv run python -m recourse.evidence key > log.pub
     uv run python -m recourse.evidence checkpoint > earlier.json
     uv run python -m recourse.evidence case 1 --since earlier.json > evidence.json

Give the key and the checkpoint to the checker early, and separately from the evidence file.
"""
import argparse
import json
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from recourse.log import Tree, checkpoint, decision_entry, read
from recourse.settings import DATABASE_URL, secret
from recourse.vault import Vault


def export(conn, vault: Vault, case_id: int, since: dict | None = None) -> dict:
    """Decisions are fingerprinted again from the database, so an edited record will not match the log."""
    log_id, entries = read(conn)
    tree = Tree([entry.encode() for entry in entries])
    logged = [json.loads(entry) for entry in entries]
    events = [i for i, entry in enumerate(logged) if entry.get("case") == case_id]
    if not events or logged[events[-1]]["kind"] != "closed":
        raise LookupError(f"case {case_id} is not closed")
    seqs = {seq for i in events if logged[i]["kind"] == "replayed" for seq, _ in logged[i]["results"]}
    decisions = {entry["seq"]: i for i, entry in enumerate(logged) if entry["kind"] == "decision" and entry["seq"] in seqs}
    capsules = conn.cursor(row_factory=dict_row).execute(
        "SELECT * FROM capsule WHERE seq = ANY(%s) ORDER BY seq", (list(seqs),)
    )

    def item(index: int, entry: str) -> dict:
        return {"index": index, "entry": entry, "proof": [each.hex() for each in tree.inclusion(index)]}

    return {
        "case": case_id,
        "checkpoint": checkpoint(vault, log_id, tree),
        "since": since and {"size": since["size"], "proof": [each.hex() for each in tree.consistency(since["size"])]},
        "events": [item(i, entries[i]) for i in events],
        "decisions": [item(decisions[c["seq"]], decision_entry(c)) for c in capsules],
    }


def main():
    parser = argparse.ArgumentParser(prog="recourse.evidence")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("key")
    commands.add_parser("checkpoint")
    case = commands.add_parser("case")
    case.add_argument("case", type=int)
    case.add_argument("--since", type=Path, help="a checkpoint exported earlier")
    args = parser.parse_args()
    vault = Vault(secret("RECOURSE_OPERATOR_TOKEN"))
    if args.command == "key":
        print(vault.log_public_key())
        return
    with psycopg.connect(DATABASE_URL) as conn:
        if args.command == "checkpoint":
            log_id, entries = read(conn)
            print(json.dumps(checkpoint(vault, log_id, Tree([entry.encode() for entry in entries]))))
        else:
            since = json.loads(args.since.read_text()) if args.since else None
            print(json.dumps(export(conn, vault, args.case, since)))


if __name__ == "__main__":
    main()
