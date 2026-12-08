"""Read-only owned analysis; no DB transaction crosses external inference."""

from pydantic import ValidationError

from app.repositories.conversation_repository import ConversationRepository
from app.schemas.chat import deserialize_document
from app.schemas.vision import ImageAnalysis, ImageSuggestions
from app.services.conversation_persistence_service import ConversationFailure, unavailable
from app.services.image_validation import normalize_image


class ImageAnalysisService:
    def __init__(self, session, provider_factory):
        self.session = session
        self.repository = ConversationRepository(session)
        self.provider_factory = provider_factory

    def prepare(self, user_id, conversation_id, expected=None):
        try:
            snapshot = self.repository.get_owned(user_id, conversation_id)
            if snapshot is None:
                raise ConversationFailure(404, "not_found", "Conversazione non trovata.")
            document = deserialize_document(snapshot.preferences)
            if snapshot.state == "booked" or (document.booking_receipt is not None and document.modification is None):
                raise ConversationFailure(409, "conversation_booked", "Conversazione prenotata: immagini non disponibili.")
            if snapshot.state == "booking_in_progress" or document.pending_booking is not None:
                raise ConversationFailure(409, "booking_in_progress", "Annulla o completa la selezione prima di analizzare un'immagine.")
            if snapshot.state not in {"collecting_requirements", "itinerary_proposed"}:
                raise ConversationFailure(409, "unsupported_state", "Analisi non disponibile in questo stato.")
            if expected is not None and snapshot.updated_at != expected:
                raise ConversationFailure(409, "concurrent_update", "Conversazione modificata: ripeti l'analisi sullo stato aggiornato.")
            return snapshot
        except ConversationFailure:
            raise
        except (ValidationError, TypeError, ValueError):
            raise ConversationFailure(503, "invalid_state", "Impossibile riprendere la conversazione.") from None
        except Exception:
            raise unavailable() from None
        finally:
            self.session.rollback()

    def analyze(self, user_id, snapshot, data):
        image = normalize_image(data)
        self.prepare(user_id, snapshot.id, snapshot.updated_at)
        with self.provider_factory() as provider:
            raw = provider.analyze(image)
        suggestions = ImageSuggestions.model_validate_json(raw.model_dump_json(), strict=True)
        # A concurrent selection/booking/change makes the result stale. Reading
        # fresh state never writes JSONB, proposals, inventory or transcript.
        self.prepare(user_id, snapshot.id, snapshot.updated_at)
        return ImageAnalysis(**suggestions.model_dump(), conversation_id=snapshot.id,
                             conversation_updated_at=snapshot.updated_at)
