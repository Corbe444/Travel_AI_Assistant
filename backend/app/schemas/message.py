"""Public transcript only; never includes private conversational state."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, hide_input_in_errors=True)
    id: int
    conversation_id: int
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1)
    created_at: datetime

    @field_validator("content")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Il messaggio non puo essere vuoto.")
        return value


class MessagePage(BaseModel):
    items: list[MessageRead]
    limit: int
    next_before_id: int | None
