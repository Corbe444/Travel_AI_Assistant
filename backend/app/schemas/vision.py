"""Untrusted visual suggestions, never an executable preference update."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.schemas.preferences import ACTIVITY_CATEGORIES

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class ImageSuggestions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True, frozen=True)
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    activity_categories: list[str] = Field(max_length=8)
    qualitative_preferences: list[ShortText] = Field(max_length=6)
    uncertainties: list[ShortText] = Field(max_length=4)
    travel_relevant: bool

    @field_validator("activity_categories")
    @classmethod
    def supported_categories(cls, values):
        if set(values) - ACTIVITY_CATEGORIES or len(values) != len(set(values)):
            raise ValueError("Categorie non valide.")
        return values

    @model_validator(mode="after")
    def relevant_suggestions(self):
        if not self.travel_relevant and (self.activity_categories or self.qualitative_preferences):
            raise ValueError("Immagine non pertinente: nessuna preferenza applicabile.")
        return self


class ImageAnalysis(ImageSuggestions):
    conversation_id: int
    conversation_updated_at: datetime
