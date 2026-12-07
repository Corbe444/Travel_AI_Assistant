from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import get_db
from app.dependencies.auth import get_settings
from app.llm.vision_provider import GroqVisionProvider
from app.services.image_analysis_service import ImageAnalysisService


def get_image_service(db: Annotated[Session, Depends(get_db)], config: Annotated[Settings, Depends(get_settings)]):
    return ImageAnalysisService(db, lambda: GroqVisionProvider.from_settings(config))
