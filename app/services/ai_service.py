import time
import random

from google import genai
from google.genai import errors
from app.core.config import GEMINI_API_KEY
from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from app.models.content_generation import ContentGeneration

client = genai.Client(api_key=GEMINI_API_KEY)

# Pehla model primary, baqi fallback
MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
]

RETRYABLE_CODES = {429, 500, 502, 503, 504}


def _generate_with_retry_and_fallback(prompt: str, retries_per_model: int = 3) -> str:
    last_error = None

    for model in MODELS:
        for attempt in range(retries_per_model):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                )
                if response.text and response.text.strip():
                    return response.text.strip()
                last_error = Exception("Empty response")

            except (errors.ServerError, errors.ClientError) as e:
                code = getattr(e, "code", None)
                last_error = e
                if code not in RETRYABLE_CODES:
                    break

            except Exception as e:
                last_error = e

            if attempt < retries_per_model - 1:
                wait = (2 ** attempt) + random.uniform(0, 0.5)
                print(f"[Gemini] {model} busy, retry {attempt + 1} in {wait:.1f}s")
                time.sleep(wait)

        print(f"[Gemini] {model} failed, trying next model...")

    raise last_error or Exception("All Gemini models failed")


class AIService:

    @staticmethod
    def generate_content(
        db: Session,
        user_id: int,
        platform: str,
        content_type: str,
        topic: str,
        target_audience: list[str],
        tone: str,
        language: str,
        notes: str | None = None
    ) -> tuple[str, int]:

        audience_str = ", ".join(target_audience).replace("_", " ").title() if target_audience else "General Audience"

        language_map = {
            "English": "in English language only.",
            "Urdu": "in Urdu language using proper Urdu (Nastaliq) script (اردو رسم الخط). DO NOT use Roman Urdu.",
            "Roman Urdu": "in Roman Urdu (Urdu written using English letters).",
            "Hindi": "in Hindi language using Devanagari script (हिंदी). DO NOT use Roman Hindi.",
            "Arabic": "in Arabic language using Arabic script (اللغة العربية).",
        }
        language_instruction = language_map.get(language, "in English language only.")

        format_instructions = ""

        if content_type == "video":
            format_instructions = """
            Format: A well-structured YouTube/Video Script.
            - Include an engaging Hook (first 5 seconds).
            - Main Body (explain the topic).
            - Call to Action (CTA) at the end.
            """
        elif content_type == "adcopy":
            format_instructions = """
            Format: High-converting Ad Copy.
            - Include a Catchy Headline.
            - Primary Text (2-3 short paragraphs).
            - Clear Call to Action (CTA).
            - Suggested Hashtags (if platform is Instagram/Twitter).
            """
        elif content_type == "product":
            format_instructions = """
            Format: Detailed Product Description.
            - Catchy Product Title.
            - Key Features (bullet points).
            - Benefits (why it matters to the audience).
            - Closing line with purchase prompt.
            """
        else:
            format_instructions = "Format: Provide a well-structured, engaging content piece."

        prompt = f"""
        You are an expert marketing copywriter and content strategist.
        
        **Task:** Generate content based on the following details.
        
        **Context:**
        - Platform: {platform}
        - Content Type: {content_type}
        - Topic/Product: {topic}
        - Target Audience: {audience_str}
        - Tone of Voice: {tone}
        
        **Format Instructions:**
        {format_instructions}
        
        **🔥 CRITICAL REQUIREMENT:**
        1. You MUST generate the entire content {language_instruction}
        2. You MUST tailor the vocabulary, slang, and references specifically for a **{audience_str}** audience.
        3. Maintain a **{tone}** tone throughout.
        4. ONLY return the final content. No introductory remarks like "Here is your content".
        
        **Extra Instructions from User:** 
        {notes if notes else "None"}
        """

        # 1) AI generation
        try:
            generated_text = _generate_with_retry_and_fallback(prompt)
        except Exception as e:
            print(f"Gemini API Error: {str(e)}")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI service is busy right now. Please try again in a moment."
            )

        # 2) DB save
        try:
            content_record = ContentGeneration(
                user_id=user_id,
                platform=platform,
                content_type=content_type,
                topic=topic,
                target_audience=target_audience,
                tone=tone,
                language=language,
                notes=notes,
                generated_content=generated_text
            )
            db.add(content_record)
            db.commit()
            db.refresh(content_record)
        except Exception as e:
            db.rollback()
            print(f"DB Error: {str(e)}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Content generated but failed to save. Please try again."
            )

        return generated_text, content_record.id
    