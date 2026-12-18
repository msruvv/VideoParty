# app/core/security.py
"""Безопасность: хеширование паролей, JWT-токены."""

import datetime
from typing import Any, Dict, Optional

import jwt
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash

from app.core.config import settings

# --- Константы ---

SECRET_KEY = settings.SECRET_KEY
ALGORITHM = "HS256"

ACCESS_TOKEN_EXPIRE_MINUTES = settings.ACCESS_TOKEN_EXPIRE_MINUTES
REFRESH_TOKEN_EXPIRE_DAYS = settings.REFRESH_TOKEN_EXPIRE_DAYS
ROOM_ACCESS_EXPIRE_HOURS = settings.ROOM_ACCESS_EXPIRE_HOURS

TOKEN_TYPE_ACCESS = "access"
TOKEN_TYPE_REFRESH = "refresh"

password_hash = PasswordHash.recommended()


# --- Хеширование паролей ---

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Проверяет, соответствует ли пароль хешу.

    Args:
        plain_password: Пароль в открытом виде.
        hashed_password: Хеш пароля из БД.

    Returns:
        bool: ``True``, если пароль совпадает.
    """
    return password_hash.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """Возвращает хеш пароля.

    Args:
        password: Пароль в открытом виде.

    Returns:
        str: Хешированная строка.
    """
    return password_hash.hash(password)


# --- JWT-токены ---

def _create_token(
    data: Dict[str, Any],
    token_type: str,
    expires_delta: datetime.timedelta,
) -> str:
    """Создаёт JWT-токен с указанным типом и сроком жизни.

    Args:
        data: Полезная нагрузка (payload).
        token_type: Тип токена (``access`` или ``refresh``).
        expires_delta: Время жизни токена.

    Returns:
        str: Подписанный JWT.
    """
    to_encode = data.copy()
    expire = datetime.datetime.utcnow() + expires_delta
    to_encode.update({"exp": expire, "type": token_type})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def create_access_token(
    data: Dict[str, Any],
    expires_delta: Optional[datetime.timedelta] = None,
) -> str:
    """Создаёт access-токен.

    Args:
        data: Полезная нагрузка.
        expires_delta: Время жизни токена. Если ``None`` - используется
            ``ACCESS_TOKEN_EXPIRE_MINUTES``.

    Returns:
        str: Подписанный JWT.
    """
    if expires_delta is None:
        expires_delta = datetime.timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    return _create_token(data, TOKEN_TYPE_ACCESS, expires_delta)


def create_refresh_token(data: Dict[str, Any]) -> str:
    """Создаёт refresh-токен.

    Args:
        data: Полезная нагрузка (payload).

    Returns:
        str: Подписанный JWT.
    """
    expires_delta = datetime.timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    return _create_token(data, TOKEN_TYPE_REFRESH, expires_delta)


def decode_token(token: str) -> Optional[Dict[str, Any]]:
    """Декодирует JWT-токен, возвращая payload или ``None``.

    Args:
        token: JWT-строка.

    Returns:
        Optional[Dict[str, Any]]: Payload или ``None``, если токен невалиден.
    """
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except InvalidTokenError:
        return None


def extract_user_id(payload: Dict[str, Any]) -> Optional[int]:
    """Извлекает и валидирует ID пользователя из payload.

    Args:
        payload: Декодированный payload токена.

    Returns:
        Optional[int]: ID пользователя или ``None``.
    """
    if payload.get("type") != TOKEN_TYPE_ACCESS:
        return None
    try:
        return int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        return None