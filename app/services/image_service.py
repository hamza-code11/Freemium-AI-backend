import os
import uuid
import time
import random
import base64
import json
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Optional

from google import genai
from google.genai import errors
from app.core.config import (
    GEMINI_API_KEY,
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_API_TOKEN,
    CLOUDFLARE_IMAGE_MODEL
)

# Gemini client (sirf image prompts generate karne ke liye)
client = genai.Client(api_key=GEMINI_API_KEY)

RETRYABLE_CODES = {429, 500, 502, 503, 504}
UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "uploads", "generated")
os.makedirs(UPLOAD_DIR, exist_ok=True)


def _retry_image_generation(prompt: str, retries: int = 3) -> Optional[str]:
    """
    Cloudflare API se image generate karta hai, file save karta hai, URL return karta hai.
    Fail hone par None return karta hai.
    """
    url = f"https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/run/{CLOUDFLARE_IMAGE_MODEL}"
    
    headers = {
        "Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "prompt": prompt
    }

    for attempt in range(retries):
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=60)
            response.raise_for_status()

            # 🔥 FIX: Cloudflare Base64 JSON response return karta hai
            data = response.json()
            
            if not data.get("success") or "image" not in data.get("result", {}):
                raise Exception(f"Cloudflare API Error: {data}")

            # Base64 string ko decode karke image bytes banayein
            image_b64 = data["result"]["image"]
            image_bytes = base64.b64decode(image_b64)

            if not image_bytes:
                raise Exception("Decoded image is empty")

            # File save karein
            filename = f"{uuid.uuid4().hex}.png"
            filepath = os.path.join(UPLOAD_DIR, filename)

            with open(filepath, "wb") as f:
                f.write(image_bytes)

            return f"/uploads/generated/{filename}"

        except requests.exceptions.HTTPError as e:
            status_code = e.response.status_code
            if status_code not in RETRYABLE_CODES:
                print(f"[Cloudflare] Non-retryable error ({status_code}): {e.response.text}")
                return None
            print(f"[Cloudflare] Retryable error {status_code}, attempt {attempt + 1}")

        except Exception as e:
            print(f"[Cloudflare] Error: {e}")

        if attempt < retries - 1:
            wait = (2 ** attempt) + random.uniform(0, 0.5)
            time.sleep(wait)

    return None


def build_image_prompts(
    topic: str,
    platform: str,
    content_type: str,
    target_audience: List[str],
    tone: str,
    notes: Optional[str],
    count: int,
) -> List[Dict[str, str]]:
    """
    Gemini Text Model se image prompts ki JSON list mangwata hai.
    """
    audience_str = ", ".join(target_audience).replace("_", " ").title() if target_audience else "General Audience"
    notes_str = notes if notes else "None"

    if content_type == "video":
        strategy = f"""
        Generate image prompts for a video about "{topic}".
        - 1 Thumbnail: eye-catching, clickable, platform-optimized for {platform}.
        - {max(1, count - 1)} Scene images: key moments from the video script.
        """
    elif content_type == "product":
        strategy = f"""
        Generate image prompts for a product description about "{topic}".
        - 1 Hero Product Image: main product shot, professional lighting.
        - {max(1, count - 1)} Additional Product Images: different angles, lifestyle shots, or feature close-ups.
        """
    else:  # adcopy
        strategy = f"""
        Generate {count} advertising visual prompts for "{topic}".
        - Focus on conveying the ad message visually.
        - Platform: {platform}.
        """

    prompt = f"""
    You are an expert visual content strategist.
    
    Task: Create image generation prompts based on the following context.
    
    Context:
    - Topic/Product: {topic}
    - Platform: {platform}
    - Content Type: {content_type}
    - Target Audience: {audience_str}
    - Tone: {tone}
    - Extra Notes: {notes_str}
    
    Strategy:
    {strategy}
    
    Output Format: Return ONLY a valid JSON array. No markdown, no explanation.
    [
      {{"label": "Thumbnail", "prompt": "detailed English image prompt..."}},
      {{"label": "Scene 1", "prompt": "detailed English image prompt..."}}
    ]
    
    Rules:
    - Prompts MUST be in English (image models work best in English).
    - Be specific: describe composition, lighting, mood, colors, style.
    - Match the {tone} tone visually.
    - Total images: {count}.
    - DO NOT ask for text inside the images (AI models struggle with spelling).
    """

    try:
        # 🔥 FIX: Gemini 3.5 flash lite use kiya gaya hai (404 error khatam)
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite", 
            contents=prompt,
        )
        text = response.text.strip()

        # Markdown formatting clean karein
        if text.startswith("```"):
            text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        prompts = json.loads(text)

        if not isinstance(prompts, list) or len(prompts) == 0:
            raise Exception("Invalid prompt list")

        return prompts[:count]

    except Exception as e:
        print(f"[ImagePrompt] Failed to build prompts: {e}")
        # Fallback prompts agar Gemini fail ho jaye
        fallback = []
        for i in range(count):
            label = "Thumbnail" if i == 0 else f"Image {i}"
            fallback.append({
                "label": label,
                "prompt": f"Professional visual for {topic}, {tone} style, high quality, suitable for {platform}. No text in image."
            })
        return fallback


def generate_images_for_content(
    content_id: int,
    topic: str,
    platform: str,
    content_type: str,
    target_audience: List[str],
    tone: str,
    notes: Optional[str],
    count: int,
    db,
) -> List[Dict]:
    """
    Images parallel generate karta hai.
    Har image ka result DB mein save hota hai (success ya fail).
    """
    from app.models.generated_image import GeneratedImage

    # 1) Gemini se prompts banwayein
    prompt_list = build_image_prompts(
        topic=topic,
        platform=platform,
        content_type=content_type,
        target_audience=target_audience,
        tone=tone,
        notes=notes,
        count=count,
    )

    results = []

    # 2) Cloudflare par parallel requests bhejein
    with ThreadPoolExecutor(max_workers=3) as executor:
        future_map = {
            executor.submit(_retry_image_generation, item["prompt"]): item
            for item in prompt_list
        }

        for future in as_completed(future_map):
            item = future_map[future]
            try:
                url = future.result()
            except Exception:
                url = None

            status = "success" if url else "failed"
            img_record = GeneratedImage(
                content_id=content_id,
                label=item["label"],
                prompt=item["prompt"],
                url=url or "",
                status=status,
            )
            db.add(img_record)

            results.append({
                "label": item["label"],
                "url": url,
                "status": status,
            })

    db.commit()

    # Original order maintain karein
    order = {item["label"]: i for i, item in enumerate(prompt_list)}
    results.sort(key=lambda x: order.get(x["label"], 999))

    return results

