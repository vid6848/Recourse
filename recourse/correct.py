"""Work out what a decision's inputs, models and cutoff should have been."""
from recourse.fault import BadTraining, Fault, SwappedFields, UnitError, WrongCutoff, WrongModel


def correct(fault: Fault, capsule: dict, adapter) -> tuple[dict, list[str], float]:
    """More than one model means that all of them must agree. Raises ValueError if the corrected inputs are not a valid application."""
    inputs, models, cutoff = capsule["inputs"], [capsule["model_sha256"]], capsule["cutoff"]
    match fault:
        case UnitError():
            value = inputs[fault.field]
            if value is not None:
                inputs = inputs | {fault.field: value * fault.correction.multiply_by}
                inputs = adapter.Input(**inputs).model_dump()
        case SwappedFields():
            one, other = fault.fields
            inputs = adapter.Input(**inputs | {one: inputs[other], other: inputs[one]}).model_dump()
        case WrongCutoff():
            cutoff = fault.correction.set_cutoff
        case WrongModel():
            models = [fault.correction.use_model]
        case BadTraining():
            models = fault.correction.use_models
    return inputs, models, cutoff
