import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.core.limiter import limiter
from app.api.routers.product import router as product_router
from app.api.routers.auth import router as auth_router
from app.api.routers.business_profile import router as business_profile_router
from app.api.routers.admin_auth import router as admin_auth_router
from app.api.routers.ai import router as ai_router
from app.api.routers.campaign import router as campaign_router
from app.api.routers.growth_recommendations import router as growth_router
from app.api.routers.history import router as history_router
from app.api.routers.dashboard import router as dashboard_router
from app.api.routers.admin_stats import router as admin_stats_router
from app.api.routers.admin_users import router as admin_users_router
from app.api.routers.admin_dashboard import router as admin_dashboard
from app.api.routers import admin_usage
from app.api.routers import contact
from app.api.routers.support import router as support_router, admin_router as admin_support_router

load_dotenv()

# main.py ke saath wala folder: python-backend/
BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"

for folder in ["products", "users", "admins", "support", "generated"]:
    (UPLOAD_DIR / folder).mkdir(parents=True, exist_ok=True)

app = FastAPI(
    title="Python Backend API",
    description="Product Management API",
    version="1.0.0"
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Comma separated: "https://my-app.vercel.app,http://localhost:3000"
ALLOWED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv("FRONTEND_URLS", "http://localhost:3000").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(product_router)
app.include_router(auth_router)
app.include_router(business_profile_router)
app.include_router(admin_auth_router)
app.include_router(ai_router)
app.include_router(campaign_router)
app.include_router(growth_router)
app.include_router(history_router)
app.include_router(dashboard_router)
app.include_router(support_router)
app.include_router(admin_support_router)
app.include_router(admin_stats_router)
app.include_router(admin_users_router)
app.include_router(admin_dashboard)
app.include_router(admin_usage.router)
app.include_router(contact.router)
app.include_router(contact.admin_router)

# Static files (uploaded + generated images)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")


@app.get("/")
def home():
    return {"message": "API is running successfully"}