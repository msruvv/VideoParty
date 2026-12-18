# app/services/auth_service.py
"""Сервис аутентификации: декодирование cookie, проверка пароля."""

import logging
from typing import Optional

import jwt
from jwt.exceptions import InvalidTokenError

from app.core.security import (
    ALGORITHM,
    SECRET_KEY,
    TOKEN_TYPE_ACCESS,
    verify_password,
)

logger = logging.getLogger(__name__)


def get_user_from_cookie(access_token: Optional[str]) -> Optional[dict]:
    """Декодирует access-токен из cookie без обращения к БД.

    Args:
        access_token: Значение cookie ``access_token``.

    Returns:
        Optional[dict]: ``{"user_id", "username"}`` или ``None``.
    """
    if not access_token:
        return None
    try:
        payload = jwt.decode(access_token, SECRET_KEY, algorithms=[ALGORITHM])
    except InvalidTokenError:
        logger.warning("Неверный access-токен в cookie")
        return None
    if payload.get("type") != TOKEN_TYPE_ACCESS:
        logger.warning("Неверный тип токена в cookie")
        return None
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        logger.warning("Некорректный sub в токене")
        return None
    return {"user_id": user_id, "username": payload.get("username", "Пользователь")}


def password_matches(raw_password: str, password_hash: Optional[str]) -> bool:
    """Проверяет пароль комнаты.

    Args:
        raw_password: Пароль в открытом виде.
        password_hash: Хеш пароля из БД или ``None``.

    Returns:
        bool: ``True``, если пароль совпадает.
    """
    return bool(raw_password) and bool(password_hash) and verify_password(
        raw_password, password_hash
    )