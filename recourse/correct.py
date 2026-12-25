"""Work out what a decision's inputs, model and cutoff should have been."""
from recourse.fault import Fault, UnitError, WrongCutoff, WrongModel


def correct(fault: Fault, capsule: dict, adapter) -> tuple[dict, str, float]:
    """Raises ValueError if the corrected inputs are not a valid application."""
    inputs, model_sha256, cutoff = capsule["inputs"], capsule["model_sha256"], capsule["cutoff"]
    match fault:
        case UnitError():
            value = inputs[fault.field]
            if value is not None:
                inputs = inputs | {fault.field: value * fault.correction.multiply_by}
                inputs = adapter.Input(**inputs).model_dump()
        case WrongCutoff():
            cutoff = fault.correction.set_cutoff
        case WrongModel():
            model_sha256 = fault.correction.use_model
    return inputs, model_sha256, cutoff
