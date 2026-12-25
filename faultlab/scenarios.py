"""The hidden faults: how each one breaks the bank, and the fault file that describes it."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    share: float  # of applications that come from supplier B
    start: float  # when the fault begins, as a fraction of the run
    end: float
    pay_periods: int  # supplier B sends income per period, not per year
    cutoff: float  # the wrong one
    seed: int


@dataclass(frozen=True)
class Scenario:
    name: str
    fault: str  # the fault file, without its window
    model: str
    cutoff: float
    field: str | None = None  # divided by `by` in supplier B's data
    by: float = 1

    def broken(self, request: dict) -> dict:
        value = request["inputs"].get(self.field)
        if request["supplier"] != "B" or value is None:
            return request
        return request | {"inputs": request["inputs"] | {self.field: value / self.by}}


def scenarios(settings: Settings, cutoff: float, current: str, older: str, resaved: str) -> list[Scenario]:
    """The last three arguments are model fingerprints."""

    def unit(name, field, by):
        fault = f"kind: unit_error\nfield: {field}\nwhere: {{ supplier: B }}\ncorrection: {{ multiply_by: {by} }}\n"
        return Scenario(name, fault, current, cutoff, field, by)

    use_current = f"kind: wrong_model\ncorrection: {{ use_model: {current} }}\n"
    return [
        unit("Income in the wrong unit", "income", settings.pay_periods),
        unit("Loan-to-value as a fraction", "loan_to_value_ratio", 100),
        Scenario(
            "Wrong approval cutoff",
            f"kind: wrong_cutoff\ncorrection: {{ set_cutoff: {cutoff} }}\n",
            current,
            settings.cutoff,
        ),
        Scenario("Wrong model version", use_current, older, cutoff),
        Scenario("Harmless re-release", use_current, resaved, cutoff),
    ]
