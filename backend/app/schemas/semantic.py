from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RetrievedActivity(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    activity_id: int
    city_id: int
    country: str
    category: str
    document: str
    similarity: Decimal = Field(ge=-1, le=1, allow_inf_nan=False)


class SemanticResult(BaseModel):
    hits: list[RetrievedActivity] = Field(default_factory=list)
    status: Literal["not_requested", "applied", "fallback"] = "not_requested"
    fallback_reason: Literal["index_unavailable", "incompatible_index", "incomplete_index", "embedding_error"] | None = None


class ActivityHighlight(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal_index: int
    activity_id: int


class ItineraryPresentation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    highlights: list[ActivityHighlight]
