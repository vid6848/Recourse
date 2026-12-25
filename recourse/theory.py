"""Test a theory about what broke. Fixed rules decide, whoever or whatever suggested it.

A confirmed theory still needs a person: a rule can show that a new cutoff changed answers, not that it was a mistake.
"""
from dataclasses import dataclass

import numpy as np

from recourse.clues import SMALLEST, Release, Shift, column, distance
from recourse.fault import Fault, UnitError, WrongCutoff, WrongModel
from recourse.monitor import CHANGED, HEALTHY, LIMIT

LOOKS_NORMAL = 1.63  # healthy data passes 99 times in 100


@dataclass
class Verdict:
    confirmed: bool
    reason: str  # safe to show to the investigator: it holds no single person's value


def test(rows: list[dict], found: list[Release], fault: Fault, healthy: int = HEALTHY) -> Verdict:
    """`found` is every release, including those that changed nothing."""
    match fault:
        case UnitError():
            return unit(rows, fault, healthy)
        case WrongCutoff():
            return setting(found, fault, "cutoff", fault.correction.set_cutoff)
        case WrongModel():
            return setting(found, fault, "model", fault.correction.use_model)
    return Verdict(False, f"{fault.kind} cannot be tested here")


test.__test__ = False  # not a pytest test


def unit(rows: list[dict], fault: UnitError, healthy: int) -> Verdict:
    if fault.where is None:
        return Verdict(False, "a unit error needs a supplier")
    name = f"supplier {fault.where.supplier}'s {fault.field}"
    mine = [row for row in rows if row["supplier"] == fault.where.supplier]
    usual = column([row for row in mine if row["seq"] <= rows[healthy - 1]["seq"]], fault.field)
    window = [row for row in mine if fault.window.start <= row["decided_at"] < fault.window.end]
    if len(usual) < SMALLEST or len(window) < SMALLEST:
        return Verdict(False, f"too few decisions to test {name}")
    during = column(window, fault.field)
    if distance(usual, during) <= LIMIT:
        return Verdict(False, f"{name} looked normal in this window, so there is nothing to correct")
    corrected = during * fault.correction.multiply_by
    far = distance(usual, corrected)
    if far <= LOOKS_NORMAL:
        return Verdict(True, f"after the correction, {name} looks normal again")
    if np.isnan(usual).all() or np.isnan(during).all():
        return Verdict(False, f"{name} has no values to correct")
    ratio = np.nanmedian(usual) / np.nanmedian(corrected) if np.nanmedian(corrected) else 0
    if 0.95 < ratio < 1.05:
        return Verdict(False, f"after the correction, {name} has the right typical value but the wrong spread, so this is not a unit error")
    return Verdict(False, f"after the correction, {name} is still too {'low' if ratio > 1 else 'high'}: usual is {ratio:.2g} times it")


def setting(found: list[Release], fault: Fault, kind: str, value) -> Verdict:
    """The correction must be the setting that was in use before, and the change must have mattered."""
    if fault.where is not None:
        return Verdict(False, f"a {kind} applies to every supplier")
    release = next((r for r in found if r.kind == kind and r.start == fault.window.start and r.end == fault.window.end), None)
    if release is None:
        return Verdict(False, f"the {kind} did not change in this window")
    if release.old != value:
        return Verdict(False, f"that is not the {kind} that was in use before")
    if release.changed < CHANGED:
        return Verdict(False, f"the new {kind} changed {release.changed:.1%} of answers, so it is harmless")
    return Verdict(True, f"the new {kind} changed {release.changed:.1%} of answers")


SIMPLE = (1000, 100, 52, 26, 24, 12, 4, 0.25, 1 / 12, 0.01, 0.001)  # common unit mistakes


def by_rule(alarms: list[Shift | Release]) -> list[dict]:
    """Theories worth trying without any AI: undo each release, and scale each shifted input by the nearest simple number."""
    theories = []
    for alarm in alarms:
        window = {"from": alarm.start, "to": alarm.end}
        if isinstance(alarm, Release):
            kind, correction = ("wrong_model", "use_model") if alarm.kind == "model" else ("wrong_cutoff", "set_cutoff")
            theories.append({"kind": kind, "window": window, "correction": {correction: alarm.old}})
        elif alarm.during and alarm.before / alarm.during > 0:
            ratio = alarm.before / alarm.during
            nearest = min(SIMPLE, key=lambda each: abs(np.log(each / ratio)))
            theories.append(
                {
                    "kind": "unit_error",
                    "field": alarm.field,
                    "where": {"supplier": alarm.supplier},
                    "window": window,
                    "correction": {"multiply_by": nearest},
                }
            )
    return theories
