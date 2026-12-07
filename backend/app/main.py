from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.routers.auth import router as auth_router
from app.routers.conversations import router as conversations_router
from app.routers.itineraries import router as itineraries_router
from app.routers.bookings import router as bookings_router
from app.routers.images import router as images_router

app = FastAPI(
    title="Travel AI Assistant",
    description="AI-powered personalized travel assistant",
    version="0.1.0"
)

app.include_router(itineraries_router)
app.include_router(auth_router)
app.include_router(conversations_router)
app.include_router(bookings_router)
app.include_router(images_router)


@app.exception_handler(RequestValidationError)
async def safe_validation_errors(request: Request, error: RequestValidationError):
    if request.url.path.startswith(("/api/v1/auth/", "/api/v1/conversations")):
        # FastAPI normally echoes invalid input, including a rejected password.
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": item["loc"], "type": item["type"], "msg": "Dati della richiesta non validi."}
            for item in error.errors()]})
    return await request_validation_exception_handler(request, error)


@app.get("/health")
def health_check():
    return {"status": "ok"}
