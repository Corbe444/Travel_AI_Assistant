"""Private versioned JSONB envelope and explicit public Chat API contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.conversation import ConversationState, PartialPreferences, PreferenceField
from app.schemas.itinerary import ItineraryProposal, PlanningIssue

ApplicationState = Literal["collecting_requirements", "itinerary_proposed"]


class StoredConversation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    conversation_state: ConversationState


def serialize_state(state: ConversationState) -> dict:
    return StoredConversation(schema_version=1, conversation_state=state).model_dump(mode="json")


def deserialize_state(payload: dict) -> ConversationState:
    # Existing ORM/server default: an empty object represents an initial context.
    if payload == {}:
        return ConversationState()
    return StoredConversation.model_validate(payload).conversation_state


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    message: str = Field(min_length=1, max_length=8000, strict=True)

    @field_validator("message")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Il messaggio non puo essere vuoto.")
        return value


class PublicPlanningResult(BaseModel):
    itineraries: list[ItineraryProposal]
    issues: list[PlanningIssue]
    synthetic_catalog: bool = True


class ConversationSummary(BaseModel):
    id: int
    state: ApplicationState
    created_at: datetime
    updated_at: datetime


class ConversationDetail(ConversationSummary):
    preferences: PartialPreferences
    activity_preferences_known: bool
    year_inferred: bool
    missing_fields: list[PreferenceField]
    unresolved_fields: list[PreferenceField]
    previous_question: str | None
    planning_result: PublicPlanningResult | None


class ConversationPage(BaseModel):
    items: list[ConversationSummary]
    total: int
    limit: int
    offset: int


class ChatError(BaseModel):
    code: Literal["not_configured", "timeout", "rate_limit", "provider_error", "invalid_response", "planning_error", "invalid_message"]
    message: str


class ChatResponse(ConversationDetail):
    message: str
    questions: list[str]
    reused_result: bool
    presentation_fallback: bool
    error: ChatError | None
