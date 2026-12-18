# app/main.py
"""Точка входа приложения VideoParty."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.core.database import Base, engine
from app.routers import auth as auth_router
from app.routers import pages as pages_router
from app.routers import websocket as websocket_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)

logger = logging.getLogger(__name__)

# Корень проекта (app/main.py → app/ → корень)
BASE_DIR = Path(__file__).resolve().parent.parent

# --- Константы ---

# Путь к статике
STATIC_DIR = BASE_DIR / "static"
STATIC_MOUNT_PATH = "/static"
STATIC_NAME = "static"


# --- Lifespan ---

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Создаёт таблицы БД при старте приложения.

    Args:
        app: Экземпляр FastAPI.
    """
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        logger.info("Таблицы успешно созданы в БД")
    yield


# --- Приложение ---

app = FastAPI(
    title="VideoParty",
    description="Совместный просмотр видео: чат и синхронизация плеера.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Роутеры
app.include_router(auth_router.router)
app.include_router(pages_router.router)
app.include_router(websocket_router.router)

# Статика
app.mount(STATIC_MOUNT_PATH, StaticFiles(directory=STATIC_DIR), name=STATIC_NAME)