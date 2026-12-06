from typing import Literal

from pydantic import BaseModel, ConfigDict

Document = Literal["report", "policy"]
Field = Literal[
    "incident_date", "policy_number", "plate", "incident_description",
    "coverage_start", "coverage_end",
]


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: Field
    document: Document
    page: int
    value: str
    quote: str


class Extraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observations: list[Observation]
