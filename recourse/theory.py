"""Test a theory about what broke. Fixed rules decide, whoever or whatever suggested it.

A confirmed theory still needs a person: a rule can show that a new cutoff changed answers, not that it was a mistake.
"""
from dataclasses import dataclass
from itertools import combinations

import numpy as np

from recourse.clues import SMALLEST, Release, Shift, column, distance, unusual, usual
from recourse.fault import Fault, LostValues, SwappedFields, UnitError, WrongCutoff, WrongModel, build
from recourse.monitor import CHANGED, HEALTHY, LIMIT
from recourse.settings import adapter

LOOKS_NORMAL = 1.63  # healthy data passes 99 times in 100
CLEAR = 4.0  # an alarm needs LIMIT, but blaming a fault needs this: real changes in applicants are often just over LIMIT


@dataclass
class Verdict:
    confirmed: bool
    reason: str  # safe to show to the investigator: it holds no single person's value


def test(rows: list[dict], found: list[Release], fault: Fault, healthy: int = HEALTHY) -> Verdict:
    """`found` is every release, including those that changed nothing."""
    match fault:
        case UnitError():
            return unit(rows, fault, healthy)
        case SwappedFields():
            return swapped(rows, fault, healthy)
        case LostValues():
            return lost_values(rows, fault, healthy)
        case WrongCutoff():
            return setting(found, fault, "cutoff", fault.correction.set_cutoff)
        case WrongModel():
            return setting(found, fault, "model", fault.correction.use_model)
    return Verdict(False, f"{fault.kind} cannot be tested here")


test.__test__ = False  # not a pytest test


def periods(rows: list[dict], fault: Fault, healthy: int) -> tuple[list[dict], list[dict]] | None:
    """This supplier's healthy decisions, and those in the window. None if either is too small to judge."""
    if fault.where is None:
        return None
    mine = [row for row in rows if row["supplier"] == fault.where.supplier]
    usual = [row for row in mine if row["seq"] <= rows[healthy - 1]["seq"]]
    window = [row for row in mine if fault.window.start <= row["decided_at"] < fault.window.end]
    return (usual, window) if min(len(usual), len(window)) >= SMALLEST else None


def swapped(rows: list[dict], fault: SwappedFields, healthy: int) -> Verdict:
    both = periods(rows, fault, healthy)
    if both is None:
        return Verdict(False, "swapped inputs need a supplier with enough decisions in the window")
    usual, window = both
    for one, other in (fault.fields, fault.fields[::-1]):
        if distance(column(usual, one), column(window, one)) <= LIMIT:
            return Verdict(False, f"{one} looked normal in this window, so it was not swapped")
        if distance(column(usual, one), column(window, other)) > LOOKS_NORMAL:
            return Verdict(False, f"{other} does not look like the usual {one}, so these two were not swapped")
    return Verdict(True, f"after swapping {fault.fields[0]} and {fault.fields[1]} back, both look normal again")


def unit(rows: list[dict], fault: UnitError, healthy: int) -> Verdict:
    both = periods(rows, fault, healthy)
    if both is None:
        return Verdict(False, "a unit error needs a supplier with enough decisions, but there are too few")
    name = f"supplier {fault.where.supplier}'s {fault.field}"
    usual, during = (column(each, fault.field) for each in both)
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


def lost_values(rows: list[dict], fault: LostValues, healthy: int) -> Verdict:
    both = periods(rows, fault, healthy)
    if both is None:
        return Verdict(False, "lost values need a supplier with enough decisions in the window")
    if unusual(*(column(each, fault.field) for each in both)) <= LIMIT:
        return Verdict(False, f"supplier {fault.where.supplier}'s {fault.field} looked normal in this window, so nothing was lost")
    return Verdict(True, f"supplier {fault.where.supplier}'s {fault.field} is not what it used to be")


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


def confirmed_by_rule(rows: list[dict], found: list[Release], alarms: list[Shift | Release], known: list[Fault] = ()) -> list[Fault]:
    """Every confirmed theory, but only one for each thing that moved. `known` faults were already confirmed for other alarms.

    If no correction explains the only input of a supplier that moved, its right values are lost.
    """
    confirmed, explained = [], set()
    for fault in map(build, by_rule(alarms)):
        about = {fault.kind} if fault.where is None else {(fault.where.supplier, f) for f in fields_of(fault)}
        if not about & explained and test(rows, found, fault).confirmed:
            confirmed.append(fault)
            explained |= about
    confirmed = believable(rows, confirmed, [*confirmed, *known])
    proven = confirmed + believable(rows, known, [*confirmed, *known])
    lost = []
    for alarm in alarms:
        if isinstance(alarm, Shift) and alarm.field in adapter.Input.model_fields and not any(explains(f, alarm) for f in confirmed):
            window = {"from": alarm.start, "to": alarm.end}
            fault = build({"kind": "lost_values", "field": alarm.field, "where": {"supplier": alarm.supplier}, "window": window,
                           "usual": usual(rows[:HEALTHY], alarm.field)})
            lost += believable(rows, [fault], proven)
    return confirmed + lost


def believable(rows: list[dict], faults: list[Fault], known: list[Fault], healthy: int = HEALTHY) -> list[Fault]:
    """Leave out input faults if the input moved too little to be sure, or if the same supplier's other inputs moved too
    and no known fault explains them.

    A unit error moves one input. When different people apply, several move together, and one of them can look like a
    unit error by chance. Lost values explain nothing but themselves, because no correction shows that they are right.
    """

    def alone(fault: Fault) -> bool:
        if fault.where is None:
            return True
        proven = [fault, *(each for each in known if each.where == fault.where and not isinstance(each, LostValues))]
        explained = {field for each in proven for field in fields_of(each)}
        usual, window = periods(rows, fault, healthy)
        if all(unusual(column(usual, field), column(window, field)) <= CLEAR for field in fields_of(fault)):
            return False
        others = set(adapter.Input.model_fields) - explained
        return all(distance(column(usual, field), column(window, field)) <= LOOKS_NORMAL for field in others)

    return [fault for fault in faults if alone(fault)]


def fields_of(fault: UnitError | SwappedFields | LostValues) -> list[str]:
    return fault.fields if isinstance(fault, SwappedFields) else [fault.field]


def explains(fault: Fault, alarm: Shift | Release) -> bool:
    """Whether this fault is about what the alarm noticed."""
    if isinstance(alarm, Release):
        return fault.kind == f"wrong_{alarm.kind}" and fault.window.start == alarm.start
    return fault.where is not None and fault.where.supplier == alarm.supplier and alarm.field in fields_of(fault)


SIMPLE = (1000, 100, 52, 26, 24, 12, 4, 0.25, 1 / 12, 0.01, 0.001)  # common unit mistakes


def by_rule(alarms: list[Shift | Release]) -> list[dict]:
    """Theories worth trying without any AI: undo each release, swap inputs that moved together, and scale each
    input that moved, first by the nearest common unit mistake and then by the measured ratio.
    """
    theories = []
    alarms = [alarm for alarm in alarms if isinstance(alarm, Release) or alarm.field in adapter.NUMBER_FIELDS]
    moved = [alarm for alarm in alarms if isinstance(alarm, Shift)]
    for one, other in combinations(moved, 2):
        if one.supplier == other.supplier:
            window = {"from": min(one.start, other.start), "to": max(one.end, other.end)}
            theories.append(
                {"kind": "swapped_fields", "fields": [one.field, other.field], "where": {"supplier": one.supplier}, "window": window}
            )
    for alarm in alarms:
        window = {"from": alarm.start, "to": alarm.end}
        if isinstance(alarm, Release):
            kind, correction = ("wrong_model", "use_model") if alarm.kind == "model" else ("wrong_cutoff", "set_cutoff")
            theories.append({"kind": kind, "window": window, "correction": {correction: alarm.old}})
        elif alarm.during and alarm.before / alarm.during > 0:
            ratio = alarm.before / alarm.during
            nearest = min(SIMPLE, key=lambda each: abs(np.log(each / ratio)))
            theories += [
                {
                    "kind": "unit_error",
                    "field": alarm.field,
                    "where": {"supplier": alarm.supplier},
                    "window": window,
                    "correction": {"multiply_by": by},
                }
                for by in (nearest, float(f"{ratio:.2g}"))
            ]
    return theories
