"""Append-only public turns; transaction ownership stays with the service."""

from sqlalchemy import func, select, text, tuple_

from app.models import Conversation, Message
from app.schemas.message import MessagePage, MessageRead


class MessageRepository:
    def __init__(self, session):
        self.session = session

    def append_turn(self, conversation_id, user_content, assistant_content):
        # Reuse the caller's CAS/FOR UPDATE lock, or acquire it for direct use.
        # Read the clock and previous timestamp in a SEPARATE statement after
        # acquiring the lock: a waiter must see the preceding writer's commit.
        self.session.execute(select(Conversation.id).where(
            Conversation.id == conversation_id).with_for_update()).scalar_one()
        previous = select(Message.created_at).where(Message.conversation_id == conversation_id).order_by(
            Message.created_at.desc(), Message.id.desc()).limit(1).scalar_subquery()
        timestamp = self.session.scalar(select(func.greatest(
            func.clock_timestamp(), previous + text("interval '1 microsecond'"))))
        # One timestamp per turn; IDs keep user before assistant on this tie.
        rows = [Message(conversation_id=conversation_id, role=role, content=content, created_at=timestamp)
                for role, content in (("user", user_content), ("assistant", assistant_content))]
        self.session.add_all(rows)
        self.session.flush()
        # Snapshot server IDs/timestamps before commit expires any ORM objects.
        return [MessageRead.model_validate(row) for row in rows]

    def page(self, conversation_id, limit=50, before_id=None):
        query = select(Message).where(Message.conversation_id == conversation_id)
        if before_id is not None:
            cursor = self.session.execute(select(Message.created_at, Message.id).where(
                Message.conversation_id == conversation_id, Message.id == before_id)).first()
            if cursor is None:
                return None
            query = query.where(tuple_(Message.created_at, Message.id) < tuple_(cursor.created_at, cursor.id))
        rows = self.session.scalars(query.order_by(Message.created_at.desc(), Message.id.desc()).limit(limit + 1)).all()
        more = len(rows) > limit
        items = [MessageRead.model_validate(row) for row in reversed(rows[:limit])]
        return MessagePage(items=items, limit=limit, next_before_id=items[0].id if more else None)

    def recent(self, conversation_id):
        """Detached public text, oldest first; caller has checked ownership."""
        from app.schemas.conversation import RecentMessage

        rows = self.session.execute(select(Message.role, Message.content).where(
            Message.conversation_id == conversation_id).order_by(
                Message.created_at.desc(), Message.id.desc()).limit(8)).all()
        return [RecentMessage(role=row.role, content=row.content) for row in reversed(rows)]
