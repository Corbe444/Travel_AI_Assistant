"""Owned snapshots and atomic compare-and-swap updates; no external calls."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.models import Conversation


@dataclass(frozen=True)
class ConversationSnapshot:
    id: int
    preferences: dict
    state: str
    created_at: datetime
    updated_at: datetime


_COLUMNS = (Conversation.id, Conversation.preferences, Conversation.state,
            Conversation.created_at, Conversation.updated_at)


class ConversationRepository:
    def __init__(self, session: Session):
        self.session = session

    def create(self, user_id: int, preferences: dict) -> ConversationSnapshot:
        row = Conversation(user_id=user_id, preferences=preferences, state="collecting_requirements")
        self.session.add(row)
        self.session.flush()
        return ConversationSnapshot(row.id, dict(row.preferences), row.state, row.created_at, row.updated_at)

    def get_owned(self, user_id: int, conversation_id: int) -> ConversationSnapshot | None:
        row = self.session.execute(select(*_COLUMNS).where(
            Conversation.id == conversation_id, Conversation.user_id == user_id)).mappings().one_or_none()
        return ConversationSnapshot(**row) if row is not None else None

    def list_owned(self, user_id: int, limit: int, offset: int):
        total = self.session.scalar(select(func.count()).select_from(Conversation).where(Conversation.user_id == user_id))
        rows = self.session.execute(select(*_COLUMNS).where(Conversation.user_id == user_id)
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc()).limit(limit).offset(offset)).mappings()
        return [ConversationSnapshot(**row) for row in rows], total

    def lock_owned(self, user_id: int, conversation_id: int) -> ConversationSnapshot | None:
        # Deterministic clarification needs no LLM: read current state under
        # the same row lock used by CAS, without invalidating a pending booking.
        row = self.session.execute(select(*_COLUMNS).where(
            Conversation.id == conversation_id, Conversation.user_id == user_id
        ).with_for_update()).mappings().one_or_none()
        return ConversationSnapshot(**row) if row is not None else None

    def replace_if_version(self, user_id: int, snapshot: ConversationSnapshot, preferences: dict,
                           state: str) -> ConversationSnapshot | None:
        # clock_timestamp is wall-clock time, unlike transaction-fixed now().
        # The +1 microsecond guard makes every successful version strictly greater,
        # even within the same microsecond or after a backwards clock adjustment.
        statement = update(Conversation).where(
            Conversation.id == snapshot.id, Conversation.user_id == user_id,
            Conversation.updated_at == snapshot.updated_at,
        ).values(preferences=preferences, state=state,
                 updated_at=func.greatest(func.clock_timestamp(), Conversation.updated_at + text("interval '1 microsecond'")))
        row = self.session.execute(statement.returning(*_COLUMNS),
                                   execution_options={"synchronize_session": False}).mappings().one_or_none()
        return ConversationSnapshot(**row) if row is not None else None

    def complete_claimed(self, user_id, snapshot, preferences, state):
        # The preceding CAS holds this row's lock until the caller commits. Keep
        # its version unchanged while attaching newly flushed relational IDs.
        row = self.session.execute(update(Conversation).where(
            Conversation.id == snapshot.id, Conversation.user_id == user_id,
            Conversation.updated_at == snapshot.updated_at).values(
                preferences=preferences, state=state, updated_at=snapshot.updated_at).returning(*_COLUMNS),
                execution_options={"synchronize_session": False}).mappings().one()
        return ConversationSnapshot(**row)
