from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from typing import List, Optional
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import verify_access_token
from app.services.ai_service import AIService
from app.services.image_service import generate_images_for_content

router = APIRouter(prefix="/api/ai", tags=["AI Content Generation"])


class GenerateContentRequest(BaseModel):
    platform: str
    content_type: str
    topic: str = Field(..., min_length=2, max_length=200)
    target_audience: List[str] = []
    tone: str
    language: str
    notes: Optional[str] = None
    generate_images: bool = False
    image_count: int = 1


class ImageResult(BaseModel):
    label: str
    url: Optional[str]
    status: str


class GenerateContentResponse(BaseModel):
    content: str
    images: List[ImageResult] = []


@router.post("/generate", response_model=GenerateContentResponse, status_code=status.HTTP_200_OK)
def generate_ai_content(
    data: GenerateContentRequest,
    user_id: int = Depends(verify_access_token),
    db: Session = Depends(get_db),
):
    # 1) Text content generate — returns (content, content_id)
    content, content_id = AIService.generate_content(
        db=db,
        user_id=user_id,
        platform=data.platform,
        content_type=data.content_type,
        topic=data.topic,
        target_audience=data.target_audience,
        tone=data.tone,
        language=data.language,
        notes=data.notes,
    )

    # 2) Images generate (agar user ne toggle on kiya)
    images = []
    if data.generate_images and data.image_count > 0:
        try:
            images = generate_images_for_content(
                content_id=content_id,
                topic=data.topic,
                platform=data.platform,
                content_type=data.content_type,
                target_audience=data.target_audience,
                tone=data.tone,
                notes=data.notes,
                count=min(data.image_count, 5),
                db=db,
            )
        except Exception as e:
            print(f"[Router] Image generation failed: {e}")

    return GenerateContentResponse(content=content, images=images)
