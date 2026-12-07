"""Authenticated bounded multipart upload; images are not conversation messages."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.dependencies.auth import get_current_user
from app.dependencies.images import get_image_service
from app.llm.vision_provider import VisionError
from app.models import User
from app.schemas.vision import ImageAnalysis
from app.services.conversation_persistence_service import ConversationFailure
from app.services.image_analysis_service import ImageAnalysisService
from app.services.image_validation import InvalidImage, MAX_IMAGE_BYTES

router = APIRouter(prefix="/api/v1/conversations", tags=["Images"])
MAX_MULTIPART_BYTES = MAX_IMAGE_BYTES + 64 * 1024
ERRORS = {
    "not_configured": (503, "Analisi immagini non configurata."),
    "timeout": (504, "Analisi scaduta. Riprova."),
    "rate_limit": (429, "Limite del provider raggiunto. Riprova piu tardi."),
    "model_unavailable": (503, "Modello immagini non disponibile per questo account."),
    "invalid_response": (502, "Risposta di analisi non valida. Riprova."),
    "provider_error": (503, "Analisi immagini temporaneamente non disponibile."),
}


async def uploaded_bytes(request):
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise HTTPException(415, detail={"code": "multipart_required", "message": "Carica una sola immagine JPEG o PNG."})
    consumed = 0
    async def receive():
        nonlocal consumed
        message = await request.receive()
        consumed += len(message.get("body", b""))
        if consumed > MAX_MULTIPART_BYTES:
            raise HTTPException(413, detail={"code": "image_too_large", "message": "Immagine troppo grande: massimo 4 MB."})
        return message
    bounded = Request(request.scope, receive=receive)
    try:
        async with bounded.form(max_files=1, max_fields=0, max_part_size=MAX_IMAGE_BYTES) as form:
            parts = list(form.multi_items())
            if len(parts) != 1 or parts[0][0] != "image" or not isinstance(parts[0][1], UploadFile):
                raise ValueError()
            return await parts[0][1].read(MAX_IMAGE_BYTES + 1)
    except StarletteHTTPException as error:
        if error.status_code == 413:
            raise
        raise HTTPException(422, detail={"code": "invalid_upload", "message": "Carica un solo file nel campo image."}) from None
    except (ValueError, KeyError):
        raise HTTPException(422, detail={"code": "invalid_upload", "message": "Upload non valido."}) from None


@router.post("/{conversation_id}/images/analyze", response_model=ImageAnalysis, summary="Analizza preferenze da un'immagine",
    description="Una sola immagine JPEG/PNG, massimo 4 MiB. Suggerimenti da confermare: nessuna scrittura DB. "
        "Non disponibile durante una selezione/prenotazione. Immagine normalizzata trasmessa a Groq, mai archiviata.",
    openapi_extra={"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
        "type": "object", "required": ["image"], "additionalProperties": False,
        "properties": {"image": {"type": "string", "format": "binary"}}}}}}},
    responses={404: {"description": "Conversazione inesistente o non accessibile."},
        409: {"description": "Stato incompatibile o conversazione modificata durante l'analisi."},
        413: {"description": "Upload oltre il limite."}, 415: {"description": "Richiesto multipart/form-data."},
        422: {"description": "File/formato/dimensioni non validi."}, 429: {"description": "Quota Groq raggiunta."},
        502: {"description": "Output multimodale non valido."}, 503: {"description": "Provider non disponibile."},
        504: {"description": "Timeout provider."}})
async def analyze(conversation_id: Annotated[int, Path(ge=1, le=2_147_483_647)], request: Request,
                  user: Annotated[User, Depends(get_current_user)],
                  service: Annotated[ImageAnalysisService, Depends(get_image_service)]):
    user_id = user.id  # Capture before rollback expires the auth ORM instance.
    try:
        snapshot = await run_in_threadpool(service.prepare, user_id, conversation_id)
        data = await uploaded_bytes(request)
        return await run_in_threadpool(service.analyze, user_id, snapshot, data)
    except ConversationFailure as error:
        raise HTTPException(error.status, detail={"code": error.code, "message": error.message}) from None
    except InvalidImage as error:
        text = "Immagine troppo grande: massimo 4 MB." if error.status == 413 else "Immagine non valida: usa JPEG/PNG, massimo 12 megapixel e 8192 pixel per lato."
        raise HTTPException(error.status, detail={"code": error.code, "message": text}) from None
    except VisionError as error:
        status, message = ERRORS.get(error.code, ERRORS["provider_error"])
        raise HTTPException(status, detail={"code": error.code if error.code in ERRORS else "provider_error", "message": message}) from None
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, detail={"code": "provider_error", "message": ERRORS["provider_error"][1]}) from None
