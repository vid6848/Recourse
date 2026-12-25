"""Send every held-out application to a running API, as the simulated bank.

Run: uv run python -m experiments.send_applications data/vermont.csv
"""
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx

from recourse.train_mortgage import split


def main():
    held_out = split(sys.argv[1])[1]
    started = time.perf_counter()
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=30) as api, ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda row: api.post("/v1/decisions", json=row[0]), held_out))
    seconds = time.perf_counter() - started
    print(f"sent {len(replies)} in {seconds:.1f} s, status {dict(Counter(r.status_code for r in replies))}")
    print("answers", dict(Counter(r.json().get("answer") for r in replies)))
    sys.exit(any(r.status_code != 201 for r in replies))


if __name__ == "__main__":
    main()
