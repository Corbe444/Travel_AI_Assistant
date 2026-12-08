"""Extraction contract and JSON-compatible conversation state; no ORM coupling."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.itinerary import PlanningResult
from app.schemas.preferences import TravelPreferences

PreferenceField = Literal[
    "country", "month", "year", "departure_airport", "duration_days", "travelers",
    "budget_amount", "budget_unit", "activity_preferences", "text_preferences",
]
ScalarPreferenceField = Literal[
    "country", "month", "year", "departure_airport", "duration_days", "travelers",
    "budget_amount", "budget_unit",
]
BudgetUnit = Literal["total", "per_person"]
Intent = Literal[
    "update_preferences", "generate_itinerary", "modify_preferences",
    "regenerate_itinerary", "book", "cancel_booking", "information", "off_topic",
]


class ConversationModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, revalidate_instances="always")


class ExtractedValues(ConversationModel):
    # All fields required, nullable: null means no update, never deletion.
    country: str | None
    month: int | None
    year: int | None
    departure_airport: str | None
    duration_days: int | None
    travelers: int | None
    budget_amount: str | None
    budget_unit: BudgetUnit | None


class ListPreferenceChange(ConversationModel):
    """Exactly one operation per list; replace already includes deletion of old values."""

    operation: Literal["keep", "replace", "add", "remove", "clear"]
    values: list[str]

    @model_validator(mode="after")
    def validate_operation(self):
        if self.operation in {"keep", "clear"} and self.values:
            raise ValueError("keep/clear require an empty values list")
        if self.operation in {"add", "remove"} and not self.values:
            raise ValueError("add/remove require values")
        return self


class PreferenceClarification(ConversationModel):
    field: PreferenceField
    quote: str


class ProposalSelection(ConversationModel):
    """Untrusted literal selector; never authority to confirm a booking."""
    kind: Literal["position", "destination", "itinerary_id", "cheapest"]
    value: str
    quote: str


class PreferenceExtraction(ConversationModel):
    intent: Intent
    force_regeneration: bool
    values: ExtractedValues
    activity_change: ListPreferenceChange
    text_change: ListPreferenceChange
    clear_fields: list[ScalarPreferenceField]
    ambiguous_fields: list[PreferenceField]
    clarifications: list[PreferenceClarification]
    selection: ProposalSelection | None


class PartialPreferences(ConversationModel):
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    month: int | None = Field(default=None, ge=1, le=12)
    year: int | None = Field(default=None, ge=1, le=9998)
    departure_airport: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    duration_days: int | None = Field(default=None, ge=2, le=14)
    travelers: int | None = Field(default=None, gt=0)
    budget_amount: Decimal | None = Field(
        default=None, gt=0, allow_inf_nan=False, max_digits=12, decimal_places=2,
    )
    budget_unit: BudgetUnit | None = None
    activity_preferences: list[str] = Field(default_factory=list)
    text_preferences: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(
        default_factory=list, max_length=20,
    )

    @field_validator("country", "departure_airport", mode="before")
    @classmethod
    def normalize_codes(cls, value):
        return TravelPreferences.normalize_codes(value)

    @field_validator("activity_preferences")
    @classmethod
    def validate_categories(cls, values):
        return TravelPreferences.validate_categories(values)

    @field_validator("text_preferences")
    @classmethod
    def normalize_text(cls, values):
        if any(not value.strip() for value in values):
            raise ValueError("Empty text preference")
        return list(dict.fromkeys(value.strip() for value in values))


class ConversationState(ConversationModel):
    preferences: PartialPreferences = Field(default_factory=PartialPreferences)
    activity_preferences_known: bool = False
    year_inferred: bool = False
    budget_unit_inferred: bool = False
    unresolved_fields: list[PreferenceField] = Field(default_factory=list)
    previous_question: str | None = None
    asked_fields: list[PreferenceField] = Field(default_factory=list)
    last_planned_preferences: TravelPreferences | None = None
    last_result: PlanningResult | None = None
    last_text_preferences: list[str] = Field(default_factory=list)
    last_presentation: str | None = None
    last_presentation_fallback: bool = False


class RecentMessage(ConversationModel):
    role: Literal["user", "assistant"]
    content: str


class AirportOption(ConversationModel):
    code: str
    name: str
    city: str


class QuestionGroup(ConversationModel):
    fields: list[PreferenceField]
    text: str = Field(min_length=1, max_length=600)


class ConversationalWording(ConversationModel):
    acknowledgement: str = Field(max_length=400)
    questions: list[QuestionGroup] = Field(max_length=3)


class ExtractionContext(ConversationModel):
    preferences: PartialPreferences
    previous_question: str | None
    current_date: date
    supported_categories: list[str]
    unresolved_fields: list[PreferenceField]
    activity_preferences_known: bool = False
    recent_messages: list[RecentMessage] = Field(default_factory=list, max_length=8)
    airports: list[AirportOption] = Field(default_factory=list)
    asked_fields: list[PreferenceField] = Field(default_factory=list)


class ConversationResponse(ConversationModel):
    state: ConversationState
    message: str
    questions: list[str] = Field(default_factory=list)
    missing_fields: list[PreferenceField] = Field(default_factory=list)
    planning_result: PlanningResult | None = None
    reused_result: bool = False
    presentation_fallback: bool = False
    booking_requested: bool = False
    booking_selection: ProposalSelection | None = None
    cancel_booking: bool = False
    error: Literal[
        "not_configured", "timeout", "rate_limit", "provider_error",
        "invalid_response", "invalid_message", "planning_error",
    ] | None = None
