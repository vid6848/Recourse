"""Everything Recourse knows about loans: the input fields, feature code and decision rule.

The rest of Recourse uses only `Input`, `NUMBER_FIELDS`, `features`, `answer`, `harmed` and
`CODE_SHA256`.
"""
import hashlib
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

Number = Annotated[float, Field(ge=-1e12, le=1e12)]


def debt_ratio(value: str | None) -> float | None:
    """The public data gives bands such as '30%-<36%' for some people and '41' for others."""
    if value is None:
        return None
    if value == "<20%":
        return 15.0
    if value == ">60%":
        return 65.0
    low, dash, high = value.replace("%", "").replace("<", "").partition("-")
    number = (float(low) + float(high)) / 2 if dash else float(low)
    if not 0 <= number <= 100:
        raise ValueError("debt ratio must be between 0 and 100")
    return number


class Input(BaseModel):
    # Fields may be null but not absent, so a feed that drops one is refused.
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    income: Number | None  # thousands of dollars a year
    loan_amount: Number | None
    property_value: Number | None
    loan_to_value_ratio: Number | None  # percent
    debt_to_income_ratio: str | None
    loan_term: Number | None  # months
    loan_purpose: Number | None
    loan_type: Number | None
    lien_status: Number | None
    occupancy_type: Number | None

    @field_validator("debt_to_income_ratio")
    @classmethod
    def readable_ratio(cls, value):
        debt_ratio(value)
        return value


NUMBER_FIELDS = set(Input.model_fields) - {"debt_to_income_ratio"}


def features(inputs: dict) -> list[float | None]:
    income, loan = inputs["income"], inputs["loan_amount"]
    # Incomes under a dollar would make the ratio overflow.
    loan_to_income = loan / (income * 1000) if loan and income and abs(income) >= 0.001 else None
    return [
        income,
        loan,
        inputs["property_value"],
        inputs["loan_to_value_ratio"],
        debt_ratio(inputs["debt_to_income_ratio"]),
        inputs["loan_term"],
        inputs["loan_purpose"],
        inputs["loan_type"],
        inputs["lien_status"],
        inputs["occupancy_type"],
        loan_to_income,
    ]


def answer(score: float, cutoff: float) -> str:
    return "approved" if score >= cutoff else "denied"


def harmed(original: str, corrected: str) -> bool:
    """Whether the original answer was worse for the person than the corrected one."""
    return original == "denied" and corrected == "approved"


CODE_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
