from fastapi import FastAPI

app = FastAPI(
    title="Travel AI Assistant",
    description="AI-powered personalized travel assistant",
    version="0.1.0"
)


@app.get("/health")
def health_check():
    return {"status": "ok"}