"""Lazy provider composition and read-only planner sessions scoped per search."""

from contextlib import contextmanager
from typing import Annotated

from fastapi import Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal, get_db
from app.llm.groq_provider import GroqProvider
from app.rag.factory import get_semantic_search
from app.repositories.destination_repository import DestinationRepository
from app.services.conversation_persistence_service import ConversationPersistenceService
from app.services.conversation_service import ConversationService
from app.services.itinerary_presenter import ItineraryPresenter
from app.services.itinerary_service import ItineraryService
from app.services.detached_semantic_search import detached_search


class ScopedItineraryService:
    def generate(self, preferences, **kwargs):
        semantic = get_semantic_search()
        with SessionLocal() as session:
            try:
                session.execute(text("SET TRANSACTION READ ONLY"))
                return ItineraryService(session, semantic_search=detached_search(session, semantic)).generate(preferences, **kwargs)
            finally:
                # This completes before ConversationService calls provider.present.
                session.rollback()


@contextmanager
def conversation_engine():
    with SessionLocal() as session:
        try:
            airports = DestinationRepository(session).airport_catalog()
        finally:
            session.rollback()
    with GroqProvider.from_settings(settings) as provider:
        yield ConversationService(provider, ScopedItineraryService(), presenter=ItineraryPresenter(provider),
                                  airport_catalog=airports)


def get_conversation_service(db: Annotated[Session, Depends(get_db)]):
    return ConversationPersistenceService(db, conversation_engine)
