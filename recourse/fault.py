"""Read a fault file: what broke, when, for whom, and how to correct it. It cannot contain code."""
from itertools import combinations
from typing import Annotated, Literal

import yaml
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from recourse.settings import adapter


def one_of(names: set[str]):
    """If this kind of decision has no such inputs, no name is accepted."""
    return Literal[tuple(sorted(names)) or ("",)]


Number = one_of(adapter.NUMBER_FIELDS)
Any = one_of(set(adapter.Input.model_fields))
Text = one_of(getattr(adapter, "TEXT_FIELDS", set()))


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
    field: Number
    correction: MultiplyBy


class SwappedFields(AnyFault):
    """Two inputs arrived in each other's place. The correction is to swap them back."""

    kind: Literal["swapped_fields"]
    fields: list[Number] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def different(self):
        if self.fields[0] == self.fields[1]:
            raise ValueError("a field cannot be swapped with itself")
        return self


class JoinedFields(AnyFault):
    """One text arrived with another in front of it. The correction is to take that away again."""

    kind: Literal["joined_fields"]
    field: Text
    front: Text
    separator: str = Field(max_length=10)  # what was put between the two

    @model_validator(mode="after")
    def different(self):
        if self.field == self.front:
            raise ValueError("a field cannot be joined with itself")
        return self


class CutShort(AnyFault):
    """A text lost everything after some length. What is lost cannot be put back, so nobody it hit can be judged."""

    kind: Literal["cut_short"]
    field: Text
    length: int = Field(gt=0)


class LostValues(AnyFault):
    """One input was missing, stuck, capped or otherwise wrong, and the record does not show the right values."""

    kind: Literal["lost_values"]
    field: Any
    # If given, someone refused with every one of these was not harmed. Rounded, so that they belong to nobody.
    usual: list[float | str | None] = Field(default=[], max_length=100)


class WrongCutoff(AnyFault):
    kind: Literal["wrong_cutoff"]
    correction: SetCutoff


class WrongModel(AnyFault):
    kind: Literal["wrong_model"]
    correction: UseModel


class BadTraining(AnyFault):
    kind: Literal["bad_training"]
    correction: UseModels


Single = UnitError | SwappedFields | JoinedFields | CutShort | LostValues | WrongCutoff | WrongModel | BadTraining


def target(fault: Single) -> set[str]:
    """What the correction changes."""
    match fault:
        case UnitError() | JoinedFields() | CutShort() | LostValues():
            return {fault.field}
        case SwappedFields():
            return set(fault.fields)
        case WrongCutoff():
            return {"cutoff"}
    return {"model"}


class Combined(Strict):
    """Several faults, repaired together. Each keeps its own window and supplier, because one person may be hit by two."""

    kind: Literal["combined"]
    faults: list[Annotated[Single, Field(discriminator="kind")]] = Field(min_length=2, max_length=10)

    @model_validator(mode="after")
    def in_any_order(self):
        """Two corrections of the same thing would depend on which comes first."""
        for a, b in combinations(self.faults, 2):
            together = a.window.start < b.window.end and b.window.start < a.window.end
            if together and target(a) & target(b) and (a.where is None or b.where is None or a.where == b.where):
                raise ValueError(f"two faults correct the same {', '.join(sorted(target(a) & target(b)))} at the same time")
        return self


Fault = Annotated[Single | Combined, Field(discriminator="kind")]


def parts(fault: Fault) -> list[Single]:
    return fault.faults if isinstance(fault, Combined) else [fault]


def parse(text: str) -> Fault:
    return build(yaml.safe_load(text))


def build(value: dict) -> Fault:
    return TypeAdapter(Fault).validate_python(value)
