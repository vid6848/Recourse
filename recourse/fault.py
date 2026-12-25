"""Read a fault file: what broke, when, for whom, and how to correct it. It cannot contain code."""
from typing import Annotated, Literal

import yaml
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from recourse.settings import adapter


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Window(Strict):
    """Includes `from` and excludes `to`. Both need a time zone."""

    start: AwareDatetime = Field(alias="from")
    end: AwareDatetime = Field(alias="to")

    @model_validator(mode="after")
    def in_order(self):
        if self.start >= self.end:
            raise ValueError("window must start before it ends")
        return self


class Where(Strict):
    supplier: str


class MultiplyBy(Strict):
    multiply_by: float = Field(gt=0)


class SetCutoff(Strict):
    set_cutoff: float = Field(ge=0, le=1)


class UseModel(Strict):
    use_model: str = Field(pattern="^[0-9a-f]{64}$")


class AnyFault(Strict):
    where: Where | None = None
    window: Window


class UnitError(AnyFault):
    kind: Literal["unit_error"]
    field: Literal[tuple(sorted(adapter.NUMBER_FIELDS))]
    correction: MultiplyBy


class WrongCutoff(AnyFault):
    kind: Literal["wrong_cutoff"]
    correction: SetCutoff


class WrongModel(AnyFault):
    kind: Literal["wrong_model"]
    correction: UseModel


Fault = Annotated[UnitError | WrongCutoff | WrongModel, Field(discriminator="kind")]


def parse(text: str) -> Fault:
    return TypeAdapter(Fault).validate_python(yaml.safe_load(text))
