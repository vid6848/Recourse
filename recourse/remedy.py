"""Decide what each person is owed. There is no remedy that can make anyone worse off."""
from recourse.recall import Result

ACTIONS = {"harmed": "reconsider", "cannot tell": "specialist"}


def remedy(case_id: int, result: Result) -> tuple | None:
    """(key, case, seq, application, action), or None. The key is the same however often this runs."""
    action = ACTIONS.get(result.ring)
    if action is None:
        return None
    if result.application_id is None:
        key = f"{case_id}/{action}-by-number/{result.seq}"
    else:
        key = f"{case_id}/{action}/{result.application_id}"
    return key, case_id, result.seq, result.application_id, action
