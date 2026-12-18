# app/core/config.py
"""Настройки приложения (Pydantic Settings)."""

from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Настройки, читаемые из переменных окружения / .env.

    Attributes:
        SECRET_KEY: Секретный ключ для подписи JWT.
        DATABASE_URL: URL подключения к БД.
        ACCESS_TOKEN_EXPIRE_MINUTES: Время жизни access-токена (мин).
        REFRESH_TOKEN_EXPIRE_DAYS: Время жизни refresh-токена (дн).
        ROOM_ACCESS_EXPIRE_HOURS: Время жизни room-токена (ч).
        ALLOWED_ORIGINS: Разрешённые источники для CORS.
    """

    SECRET_KEY: str
    DATABASE_URL: str

    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    ROOM_ACCESS_EXPIRE_HOURS: int = 12

    ALLOWED_ORIGINS: List[str] = [
        "http://127.0.0.1:8055",
        "http://localhost:8055",
        "https://videoparty-ne2z.onrender.com",
    ]

    class Config:
        env_file = str(BASE_DIR / ".env")
        env_file_encoding = "utf-8"


settings = Settings()