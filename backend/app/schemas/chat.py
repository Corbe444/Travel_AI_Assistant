"""Private versioned JSONB envelope and explicit public Chat API contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.conversation import ConversationState, PartialPreferences, PreferenceField
from app.schemas.itinerary import ItineraryProposal, PlanningIssue
from app.schemas.persisted_itinerary import SavedProposal
from app.schemas.message import MessageRead
from app.schemas.booking import BookingDetail, BookingPreview, BookingProblem, BookingReceipt, PendingBooking, ModificationPreview
from app.schemas.persisted_itinerary import PersistedItinerary

ApplicationState = Literal["collecting_requirements", "generating_itinerary", "itinerary_proposed", "booking_in_progress", "booked"]


class StoredConversationV1(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    conversation_state: ConversationState


class StoredConversationV2(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[2]
    conversation_state: ConversationState
    itinerary_ids: list[int] = Field(default_factory=list, max_length=3)

    @field_validator("itinerary_ids")
    @classmethod
    def valid_identifiers(cls, values):
        if len(set(values)) != len(values) or any(type(value) is not int or value < 1 for value in values):
            raise ValueError("Invalid ordered itinerary links")
        return values


class BookingModification(BaseModel):
    model_config = ConfigDict(extra="forbid")
    modification_id: str = Field(pattern=r"^[0-9a-f]{12}$")
    booking_id: int = Field(gt=0)
    original_itinerary: PersistedItinerary
    original_state: ConversationState
    original_receipt: BookingReceipt


class ModificationRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    modification_id: str
    booking_id: int
    original_itinerary_id: int
    new_itinerary_id: int | None
    original_total: str
    new_total: str | None
    outcome: Literal["confirmed", "cancelled"]
    completed_at: datetime


class StoredConversation(StoredConversationV2):
    schema_version: Literal[3]
    pending_booking: PendingBooking | None = None
    booking_receipt: BookingReceipt | None = None
    modification: BookingModification | None = None
    modification_history: list[ModificationRecord] = Field(default_factory=list)


def without_cached_proposals(state):
    return state.model_copy(update={"last_result": None, "last_planned_preferences": None,
        "last_text_preferences": [], "last_presentation": None, "last_presentation_fallback": False})


def serialize_state(state: ConversationState, itinerary_ids=(), *, pending_booking=None, booking_receipt=None,
                    modification=None, modification_history=()) -> dict:
    document = StoredConversation(schema_version=3, conversation_state=state, itinerary_ids=list(itinerary_ids),
        pending_booking=pending_booking, booking_receipt=booking_receipt, modification=modification,
        modification_history=list(modification_history))
    # Additive v3 extension: keep legacy envelopes byte-for-byte compatible when unused.
    exclude = set()
    if modification is None:
        exclude.add("modification")
    if not modification_history:
        exclude.add("modification_history")
    return document.model_dump(mode="json", exclude=exclude)


def deserialize_document(payload: dict) -> StoredConversation:
    if payload == {}:
        return StoredConversation(schema_version=3, conversation_state=ConversationState())
    if payload.get("schema_version") == 1:
        old = StoredConversationV1.model_validate(payload)
        # Preserve every requirement/context flag, but do not promote unsaved v1
        # offers to official itineraries or reuse them without fresh generation.
        return StoredConversation(schema_version=3, conversation_state=without_cached_proposals(old.conversation_state))
    if payload.get("schema_version") == 2:
        old = StoredConversationV2.model_validate(payload)
        return StoredConversation(schema_version=3, conversation_state=old.conversation_state, itinerary_ids=old.itinerary_ids)
    return StoredConversation.model_validate(payload)


def deserialize_state(payload: dict) -> ConversationState:
    # Existing ORM/server default: an empty object represents an initial context.
    return deserialize_document(payload).conversation_state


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
    itineraries: list[SavedProposal]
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
    requires_regeneration: bool = False
    pending_booking: BookingPreview | None = None
    booking: BookingDetail | None = None
    modification: ModificationPreview | None = None


class ConversationPage(BaseModel):
    items: list[ConversationSummary]
    total: int
    limit: int
    offset: int


class ChatError(BaseModel):
    code: Literal["not_configured", "timeout", "rate_limit", "provider_error", "invalid_response", "planning_error", "invalid_message"]
    message: str


class ChatResponse(ConversationDetail):
    messages: list[MessageRead] = Field(default_factory=list)
    message: str
    questions: list[str]
    reused_result: bool
    presentation_fallback: bool
    error: ChatError | None
    booking_problem: BookingProblem | None = None
