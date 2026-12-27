"""Work out what a decision's inputs, models and cutoff should have been."""
from recourse.fault import BadTraining, CutShort, JoinedFields, LostValues, Single, SwappedFields, UnitError, WrongCutoff, WrongModel


class Lost(ValueError):
    """The record does not hold the right value, so nobody can say what the answer should have been."""


def correct(faults: list[Single], capsule: dict, adapter) -> tuple[dict, list[str], float]:
    """Undo each fault. They change different things, so their order does not matter.

    More than one model means that all of them must agree. Raises ValueError if the corrected inputs are not a valid application,
    and Lost if they cannot be known.
    """
    inputs, models, cutoff = capsule["inputs"], [capsule["model_sha256"]], capsule["cutoff"]
    for fault in faults:
        match fault:
            case UnitError():
                value = inputs[fault.field]
                if value is not None:
                    inputs = inputs | {fault.field: value * fault.correction.multiply_by}
                    inputs = adapter.Input(**inputs).model_dump()
            case SwappedFields():
                one, other = fault.fields
                inputs = adapter.Input(**inputs | {one: inputs[other], other: inputs[one]}).model_dump()
            case JoinedFields():
                front = inputs[fault.front]
                if front is not None:
                    front += fault.separator
                    if not inputs[fault.field].startswith(front):
                        raise ValueError(f"{fault.field} does not start with {fault.front}")
                    inputs = inputs | {fault.field: inputs[fault.field].removeprefix(front)}
            case CutShort():
                if len(inputs[fault.field] or "") >= fault.length:
                    raise Lost(f"the rest of {fault.field} is lost")
            case LostValues():
                raise Lost(f"the right {fault.field} is not in the record")
            case WrongCutoff():
                cutoff = fault.correction.set_cutoff
            case WrongModel():
                models = [fault.correction.use_model]
            case BadTraining():
                models = fault.correction.use_models
    return inputs, models, cutoff
