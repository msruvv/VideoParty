# database.py
"""Настройка асинхронного подключения к БД и зависимость FastAPI."""

from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

# --- Константы ---

DATABASE_URL = settings.DATABASE_URL

# --- Движок и сессия ---

engine = create_async_engine(DATABASE_URL, echo=False)

async_session_maker = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


# --- Базовый класс моделей ---

class Base(DeclarativeBase):
    """Базовый класс для всех ORM-моделей."""
    pass


# --- Зависимость FastAPI ---

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Предоставляет асинхронную сессию БД на время запроса.

    Yields:
        AsyncSession: Сессия автоматически закрывается после завершения запроса.
    """
    async with async_session_maker() as session:
        yield session