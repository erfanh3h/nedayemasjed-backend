"""FastAPI entrypoint for Nedayemasjed (ندای مسجد) backend."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import uvicorn

from app.core.config import get_settings
from app.core.database import mongo_manager
from app.core.seeder import seed_initial_data
from app.services.quran_service import ensure_sahifa_duas_seeded
from app.routers import admin, auth, payments, public

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = mongo_manager.connect()
    seed_initial_data(db)
    ensure_sahifa_duas_seeded(db)
    yield
    mongo_manager.close()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="بک‌اند رسمی پایگاه فرهنگی و اطلاع‌رسانی ندای مسجد",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(public.router)
app.include_router(payments.router)
app.include_router(admin.router)

# Serve uploaded media files directly from the same server
app.mount("/media", StaticFiles(directory=str(settings.media_path)), name="media")


@app.get("/health", tags=["System"])
def health_check():
    mongo_ok = mongo_manager.ping()
    return {
        "status": "ok" if mongo_ok else "degraded",
        "service": "nedayemasjed-backend",
        "mongodb": mongo_ok,
        "version": settings.APP_VERSION,
    }


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.ENVIRONMENT == "development",
    )
