# app/routers/auth.py
"""Роутер аутентификации: регистрация, вход, обновление токенов, профиль."""

import logging
import os
from typing import Optional

import jwt
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm
from jwt.exceptions import InvalidTokenError
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import models
from app.core.security import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    ALGORITHM,
    REFRESH_TOKEN_EXPIRE_DAYS,
    SECRET_KEY,
    create_access_token,
    create_refresh_token,
    get_password_hash,
    verify_password,
)
from app.core.database import get_db
from app.dependencies import get_current_user
from app.schemas.auth import UserCreate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Авторизация"])

COOKIE_SECURE = bool(os.getenv("RENDER"))

# Ограничения валидации
USERNAME_MIN_LEN = 3
USERNAME_MAX_LEN = 50
PASSWORD_MIN_LEN = 6


# --- Cookie helpers ---

def _set_auth_cookie(
    response: Response,
    key: str,
    token: str,
    max_age: int,
) -> None:
    """Устанавливает HttpOnly-cookie с токеном.

    Args:
        response: Объект ответа, в который добавляется cookie.
        key: Имя cookie.
        token: Значение токена.
        max_age: Время жизни cookie в секундах.
    """
    response.set_cookie(
        key=key,
        value=token,
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
        max_age=max_age,
    )


def _set_access_cookie(response: Response, token: str) -> None:
    """Устанавливает cookie с access-токеном.

    Args:
        response: Объект ответа.
        token: Значение access-токена.
    """
    _set_auth_cookie(
        response,
        key="access_token",
        token=token,
        max_age=60 * ACCESS_TOKEN_EXPIRE_MINUTES,
    )


def _set_refresh_cookie(response: Response, token: str) -> None:
    """Устанавливает cookie с refresh-токеном.

    Args:
        response: Объект ответа.
        token: Значение refresh-токена.
    """
    _set_auth_cookie(
        response,
        key="refresh_token",
        token=token,
        max_age=60 * 60 * 24 * REFRESH_TOKEN_EXPIRE_DAYS,
    )


def _delete_auth_cookie(response: Response, key: str) -> None:
    """Удаляет auth-cookie с корректными параметрами.

    Args:
        response: Объект ответа.
        key: Имя удаляемой cookie.
    """
    response.delete_cookie(
        key,
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
        path="/",
    )


# --- Валидация ---

def _validate_credentials(username: str, password: str) -> None:
    """Проверяет длину логина и пароля.

    Args:
        username: Логин пользователя.
        password: Пароль пользователя.

    Raises:
        HTTPException: 400, если данные не проходят валидацию.
    """
    if len(username) < USERNAME_MIN_LEN:
        raise HTTPException(
            status_code=400,
            detail=f"Логин должен быть не короче {USERNAME_MIN_LEN} символов",
        )
    if len(username) > USERNAME_MAX_LEN:
        raise HTTPException(
            status_code=400,
            detail=f"Логин должен быть не длиннее {USERNAME_MAX_LEN} символов",
        )
    if len(password) < PASSWORD_MIN_LEN:
        raise HTTPException(
            status_code=400,
            detail=f"Пароль должен быть не короче {PASSWORD_MIN_LEN} символов",
        )


# --- Роуты ---

@router.post("/register")
async def register(
    user_data: UserCreate,
    db: AsyncSession = Depends(get_db),
):
    """Регистрирует нового пользователя.

    Args:
        user_data: Данные для регистрации (логин и пароль).
        db: Асинхронная сессия БД.

    Returns:
        dict: Сообщение об успехе и ID созданного пользователя.

    Raises:
        HTTPException: 400, если логин занят или данные невалидны.
    """
    _validate_credentials(user_data.username, user_data.password)

    result = await db.execute(
        select(models.User).where(models.User.username == user_data.username)
    )
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Пользователь уже существует")

    new_user = models.User(
        username=user_data.username,
        hashed_password=get_password_hash(user_data.password),
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)

    logger.info("Пользователь зарегистрирован: %s", new_user.username)
    return {"message": "Пользователь создан", "user_id": new_user.id}


@router.post("/login")
async def login(
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    """Аутентифицирует пользователя и устанавливает access/refresh cookie.

    Args:
        response: Объект ответа для установки cookie.
        form_data: Учётные данные из OAuth2-формы.
        db: Асинхронная сессия БД.

    Returns:
        dict: Данные пользователя при успешном входе.

    Raises:
        HTTPException: 401, если логин или пароль неверны.
    """
    result = await db.execute(
        select(models.User).where(models.User.username == form_data.username)
    )
    user = result.scalar_one_or_none()

    if not user or not verify_password(form_data.password, user.hashed_password):
        logger.warning("Неудачный вход: %s", form_data.username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверное имя пользователя или пароль",
        )

    token_data = {"sub": str(user.id), "username": user.username}
    access_token = create_access_token(data=token_data)
    refresh_token = create_refresh_token(data=token_data)

    _set_access_cookie(response, access_token)
    _set_refresh_cookie(response, refresh_token)

    logger.info("Вход: %s", user.username)
    return {
        "message": "Успешный вход",
        "username": user.username,
        "user_id": user.id,
    }


@router.post("/refresh")
async def refresh_access_token(refresh_token: Optional[str] = Cookie(None)):
    """Обновляет access-токен по refresh-cookie.

    Args:
        refresh_token: Значение refresh-токена из cookie.

    Returns:
        JSONResponse: Новый access-токен и установленная cookie.

    Raises:
        HTTPException: 401, если refresh-токен отсутствует или невалиден.
    """
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token не найден",
        )

    try:
        payload = jwt.decode(refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
    except InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный refresh token",
        )

    if payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный тип токена",
        )

    user_id = payload.get("sub")
    username = payload.get("username")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный refresh token",
        )

    new_access = create_access_token(data={"sub": user_id, "username": username})

    resp = JSONResponse({"message": "Токен обновлён", "access_token": new_access})
    _set_access_cookie(resp, new_access)
    return resp


@router.get("/me")
async def read_users_me(current_user: models.User = Depends(get_current_user)):
    """Возвращает профиль текущего пользователя.

    Args:
        current_user: Аутентифицированный пользователь.

    Returns:
        dict: ID, имя и дата регистрации пользователя.
    """
    return {
        "id": current_user.id,
        "username": current_user.username,
        "created_at": current_user.created_at,
    }


@router.get("/my_rooms")
async def my_rooms(
    current_user: models.User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Возвращает список комнат, в которых состоит пользователь.

    Args:
        current_user: Аутентифицированный пользователь из зависимостей.
        db: Асинхронная сессия БД.

    Returns:
        list[dict]: Комнаты, отсортированные по дате обновления.
    """
    result = await db.execute(
        select(models.Room)
        .join(models.RoomMember, models.RoomMember.room_id == models.Room.id)
        .where(models.RoomMember.user_id == current_user.id)
        .order_by(desc(models.Room.updated_at))
    )
    rooms = result.scalars().all()

    return [
        {
            "id": room.id,
            "title": room.title,
            "platform": room.platform,
            "video_id": room.video_id,
            "updated_at": room.updated_at.isoformat() if room.updated_at else None,
            "is_host": room.owner_id == current_user.id,
        }
        for room in rooms
    ]


@router.post("/logout")
async def logout(response: Response):
    """Очищает auth-cookie, завершая сессию пользователя.

    Args:
        response: Объект ответа для удаления cookie.

    Returns:
        dict: Сообщение о выходе.
    """
    _delete_auth_cookie(response, "access_token")
    _delete_auth_cookie(response, "refresh_token")
    return {"message": "Выход выполнен"}