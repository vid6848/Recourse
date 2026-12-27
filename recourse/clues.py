"""Turn decrypted records into facts that name nobody: what changed, for which supplier, by how much and when.

Nothing here returns a single person's value. Groups smaller than SMALLEST are left out.
"""
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise

import numpy as np
from psycopg.rows import dict_row

from recourse import keys, model

SMALLEST = 50
SHARED = 5  # people who must have the same value before it is shown as it is


def read(conn, vault, first: int = 1) -> list[dict]:
    """Every readable decision from number `first` on, in order."""
    with conn.transaction(), conn.cursor(name="clues", row_factory=dict_row) as capsules:
        capsules.execute("SELECT * FROM capsule WHERE seq >= %s ORDER BY seq", (first,))
        return [c for c in keys.unlock(conn, vault, capsules) if c["inputs"] is not None]


def notes(conn) -> list[tuple[datetime, str]]:
    return conn.execute("SELECT noted_at, note FROM change_note ORDER BY noted_at").fetchall()


def column(rows: list[dict], field: str) -> np.ndarray:
    """One input as numbers. A missing value is NaN, and a band such as '30%-<36%' is its first number."""

    def number(value):
        return re.search(r"\d+\.?\d*", value)[0] if isinstance(value, str) else value

    return np.array([number(row["inputs"][field]) for row in rows], dtype=float)


def distance(a: np.ndarray, b: np.ndarray) -> float:
    """How far apart two sets of numbers are, in units of chance. Above 1.63 happens 1 time in 100 by luck.

    This is the two-sample Kolmogorov-Smirnov statistic. Missing values count as one very low value.
    """
    a, b = (np.sort(np.nan_to_num(each, nan=-np.inf)) for each in (a, b))
    if not len(a) or not len(b):
        return 0.0
    points = np.concatenate([a, b])
    gap = np.abs(np.searchsorted(a, points, "right") / len(a) - np.searchsorted(b, points, "right") / len(b)).max()
    return float(gap * np.sqrt(len(a) * len(b) / (len(a) + len(b))))


def share_distance(a: np.ndarray, b: np.ndarray) -> float:
    """How far apart the shares of True in two groups are, in the same units as `distance`.

    This is half the root of the likelihood ratio (G) statistic. It is far stronger than `distance` for something that
    hardly ever or nearly always happened before.
    """

    def surprise(group, share):
        seen = np.array([group.sum(), len(group) - group.sum()])
        expected = len(group) * np.array([share, 1 - share])
        return (seen[seen > 0] * np.log(seen[seen > 0] / expected[seen > 0])).sum()

    if not len(a) or not len(b):
        return 0.0
    together = (a.sum() + b.sum()) / (len(a) + len(b))
    return float(np.sqrt(max(surprise(a, together) + surprise(b, together), 0) / 2))


def two_figures(value: float) -> float:
    return float(f"{value:.2g}")


def typical(values: np.ndarray) -> float:
    """The median, or the share of ones if all values are 0 or 1."""
    known = values[~np.isnan(values)]
    if not len(known):
        return 0.0
    return two_figures(known.mean() if np.isin(known, (0, 1)).all() else np.median(known))


def usual(rows: list[dict], field: str) -> list:
    """The values one input normally takes, rounded or shared by several people."""
    known = [row["inputs"][field] for row in rows if row["inputs"][field] is not None]
    if any(isinstance(value, str) for value in known):
        found = sorted(value for value, count in Counter(known).items() if count >= SHARED)
    else:
        found = sorted({two_figures(value) for value in np.quantile(known, np.linspace(0.01, 0.99, 50))}) if known else []
    return found + [None] * (len(rows) - len(known) >= SHARED)


@dataclass
class Shift:
    """One supplier's values for one input stopped looking like they used to."""

    supplier: str
    field: str
    start: datetime
    end: datetime  # just after the last affected decision
    before: float  # typical value, to two figures
    during: float
    missing_before: float
    missing_during: float
    distance: float


@dataclass
class Release:
    """The model or cutoff in use changed."""

    kind: str  # model or cutoff
    old: str | float
    new: str | float
    start: datetime
    end: datetime
    changed: float  # share of answers that would differ with the old setting


def worst_run(odd: np.ndarray) -> tuple[int, int]:
    """The stretch with the highest total: the most likely start and end of the trouble."""
    totals = np.concatenate([[0.0], np.cumsum(odd)])
    lowest = np.minimum.accumulate(totals)
    end = int(np.argmax(totals - lowest))
    return int(np.argmin(totals[: end + 1])), end


def end_of(rows: list[dict], index: int) -> datetime:
    """A window excludes its end, so it ends where the next decision starts."""
    return rows[index]["decided_at"] if index < len(rows) else rows[-1]["decided_at"] + timedelta(microseconds=1)


def shifts(rows: list[dict], healthy: int, fields: set[str], limit: float) -> list[Shift]:
    """Inputs that moved, compared with the first `healthy` decisions."""
    found = []
    for supplier in sorted({row["supplier"] for row in rows if row["supplier"]}):
        mine = [row for row in rows if row["supplier"] == supplier]
        normal = [row for row in mine if row["seq"] <= rows[healthy - 1]["seq"]]
        later = mine[len(normal) :]
        if len(normal) < SMALLEST or len(later) < SMALLEST:
            continue
        for field in sorted(fields):
            usual, values = column(normal, field), column(later, field)
            far, start, end = stretch(usual, values)
            if end - start < SMALLEST:
                continue
            during = values[start:end]
            if far > limit:
                found.append(
                    Shift(
                        supplier,
                        field,
                        later[start]["decided_at"],
                        end_of(later, end),
                        typical(usual),
                        typical(during),
                        two_figures(np.isnan(usual).mean()),
                        two_figures(np.isnan(during).mean()),
                        round(far, 1),
                    )
                )
    return sorted(found, key=lambda shift: -shift.distance)


def oddities(usual: np.ndarray, values: np.ndarray) -> list:
    """Ways in which one value can be odd: missing, low, high, or the same as many others."""
    tests = [np.isnan]
    known = usual[~np.isnan(usual)]
    for share in (0, 0.05, 0.25, 0.5) if len(known) else ():  # 0 is outside everything seen before
        low, high = np.quantile(known, [share, 1 - share])
        tests += [lambda each, low=low: each < low, lambda each, high=high: each > high]
    repeated, times = np.unique(values[~np.isnan(values)], return_counts=True)
    return tests + [lambda each, value=value: each == value for value in repeated[np.argsort(-times)[:3]]]  # it may be stuck


def unusual(usual: np.ndarray, values: np.ndarray) -> float:
    """How far these values are from the usual ones, as a whole or in the share of odd ones."""
    return max(distance(usual, values), *(share_distance(odd(usual), odd(values)) for odd in oddities(usual, values)))


def stretch(usual: np.ndarray, values: np.ndarray) -> tuple[float, int, int]:
    """The run of values least like the usual ones: how far it is from them, its start and its end."""
    best = (0.0, 0, 0)
    for test in oddities(usual, values):
        before, odd = test(usual), test(values)
        for extra in (0.2, 0.5):  # a small change and a large one
            normal = before.mean()
            start, end = worst_run(odd - (normal + extra * (1 - normal)))
            if end - start >= SMALLEST:
                far = max(distance(usual, values[start:end]), share_distance(before, odd[start:end]))
                best = max(best, (far, start, end))
    return best


def releases(conn, rows: list[dict], adapter) -> list[Release]:
    """Each change of model or cutoff, and how many answers it changed. Replays up to 500 decisions for each."""
    found, boosters = [], {}
    for kind, name in (("model", "model_sha256"), ("cutoff", "cutoff")):
        starts = [0] + [i for i, (a, b) in enumerate(pairwise(rows), 1) if a[name] != b[name]] + [len(rows)]
        for (previous, start), end in zip(pairwise(starts[:-1]), starts[2:]):
            old, new = rows[previous][name], rows[start][name]
            sample = rows[start:end][:500]
            answers = []
            for row in sample:
                score, cutoff = row["score"], row["cutoff"]
                if kind == "model":
                    if old not in boosters:
                        boosters[old] = model.load(conn, old)
                    score = model.score(boosters[old], row["features"])
                else:
                    cutoff = old
                answers.append(adapter.answer(score, cutoff) != row["answer"])
            changed = sum(answers) / len(answers) if len(answers) >= SMALLEST else 0.0
            found.append(Release(kind, old, new, rows[start]["decided_at"], end_of(rows, end), round(changed, 3)))
    return sorted(found, key=lambda release: release.start)
