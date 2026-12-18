# app/dependencies.py
"""Зависимости FastAPI: текущий пользователь, опциональный пользователь."""

from typing import Optional

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import decode_token, extract_user_id
from app.models import User


def _unauthorized(detail: str = "Неверный токен") -> HTTPException:
    """Возвращает HTTPException 401 с указанным сообщением.

    Args:
        detail: Текст ошибки.

    Returns:
        HTTPException: Исключение со статусом 401.
    """
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
    )


async def get_current_user(
    db: AsyncSession = Depends(get_db),
    access_token: Optional[str] = Cookie(None),
) -> User:
    """Возвращает текущего пользователя или бросает 401.

    Args:
        db: Асинхронная сессия БД.
        access_token: Access-токен из cookie.

    Returns:
        User: Аутентифицированный пользователь.

    Raises:
        HTTPException: 401, если токен отсутствует, невалиден или
            пользователь не найден.
    """
    if not access_token:
        raise _unauthorized("Токен не найден в куки")

    payload = decode_token(access_token)
    if payload is None:
        raise _unauthorized()

    user_id = extract_user_id(payload)
    if user_id is None:
        raise _unauthorized()

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise _unauthorized("Пользователь не найден")
    return user


async def get_optional_user(
    db: AsyncSession = Depends(get_db),
    access_token: Optional[str] = Cookie(None),
) -> Optional[User]:
    """Возвращает текущего пользователя или ``None``.

    Args:
        db: Асинхронная сессия БД.
        access_token: Access-токен из cookie.

    Returns:
        Optional[User]: Пользователь или ``None``.
    """
    if not access_token:
        return None

    payload = decode_token(access_token)
    if payload is None:
        return None

    user_id = extract_user_id(payload)
    if user_id is None:
        return None

    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()