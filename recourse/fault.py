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


class UseModels(Strict):
    """Clean retrainings. Two could disagree by chance, so all of them must agree."""

    use_models: list[Annotated[str, Field(pattern="^[0-9a-f]{64}$")]] = Field(min_length=5)

    @model_validator(mode="after")
    def different(self):
        if len(set(self.use_models)) < len(self.use_models):
            raise ValueError("the same model is listed twice")
        return self


class AnyFault(Strict):
    where: Where | None = None
    window: Window


class UnitError(AnyFault):
    kind: Literal["unit_error"]
    field: Literal[tuple(sorted(adapter.NUMBER_FIELDS))]
    correction: MultiplyBy


class SwappedFields(AnyFault):
    """Two inputs arrived in each other's place. The correction is to swap them back."""

    kind: Literal["swapped_fields"]
    fields: list[Literal[tuple(sorted(adapter.NUMBER_FIELDS))]] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def different(self):
        if self.fields[0] == self.fields[1]:
            raise ValueError("a field cannot be swapped with itself")
        return self


class WrongCutoff(AnyFault):
    kind: Literal["wrong_cutoff"]
    correction: SetCutoff


class WrongModel(AnyFault):
    kind: Literal["wrong_model"]
    correction: UseModel


class BadTraining(AnyFault):
    kind: Literal["bad_training"]
    correction: UseModels


Fault = Annotated[UnitError | SwappedFields | WrongCutoff | WrongModel | BadTraining, Field(discriminator="kind")]


def parse(text: str) -> Fault:
    return build(yaml.safe_load(text))


def build(value: dict) -> Fault:
    return TypeAdapter(Fault).validate_python(value)
