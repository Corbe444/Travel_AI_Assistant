from fastapi import FastAPI

from app.routers.itineraries import router as itineraries_router

app = FastAPI(
    title="Travel AI Assistant",
    description="AI-powered personalized travel assistant",
    version="0.1.0"
)

app.include_router(itineraries_router)


@app.get("/health")
def health_check():
    return {"status": "ok"}
