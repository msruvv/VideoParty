# routers/router_auth.py
import os
from fastapi import APIRouter, Depends, HTTPException, status, Response, Cookie
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from pydantic import BaseModel
from typing import Optional
import jwt
import models

from database import get_db
from auth import (
    get_password_hash, verify_password,
    create_access_token, create_refresh_token,
    get_current_user, SECRET_KEY, ALGORITHM,
    ACCESS_TOKEN_EXPIRE_MINUTES, REFRESH_TOKEN_EXPIRE_DAYS,
)
import models

router = APIRouter(prefix="/auth", tags=["Авторизация"])


class UserCreate(BaseModel):
    username: str
    password: str


def _set_access_cookie(response, token: str):
    response.set_cookie(
        key="access_token",
        value=token,
        httponly=True,
        samesite="lax",
        secure=True if os.getenv("RENDER") else False,
        max_age=60 * ACCESS_TOKEN_EXPIRE_MINUTES,
    )


def _set_refresh_cookie(response, token: str):
    response.set_cookie(
        key="refresh_token",
        value=token,
        httponly=True,
        samesite="lax",
        secure=True if os.getenv("RENDER") else False,
        max_age=60 * 60 * 24 * REFRESH_TOKEN_EXPIRE_DAYS,
    )


@router.post("/register")
async def register(user_data: UserCreate, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(models.User).where(models.User.username == user_data.username))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Пользователь уже существует")

    new_user = models.User(
        username=user_data.username,
        hashed_password=get_password_hash(user_data.password)
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)

    return {"message": "Пользователь создан", "user_id": new_user.id}


@router.post("/login")
async def login(
        response: Response,
        form_data: OAuth2PasswordRequestForm = Depends(),
        db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(models.User).where(models.User.username == form_data.username))
    user = result.scalar_one_or_none()

    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверное имя пользователя или пароль",
        )

    access_token = create_access_token(data={"sub": str(user.id), "username": user.username})
    refresh_token = create_refresh_token(data={"sub": str(user.id), "username": user.username})

    _set_access_cookie(response, access_token)
    _set_refresh_cookie(response, refresh_token)

    return {"message": "Успешный вход", "username": user.username, "user_id": user.id}


@router.post("/refresh")
async def refresh_token(refresh_token: Optional[str] = Cookie(None)):
    if not refresh_token:
        raise HTTPException(status_code=401, detail="Refresh token не найден")

    try:
        payload = jwt.decode(refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("type") != "refresh":
            raise HTTPException(status_code=401, detail="Неверный тип токена")
        user_id = payload.get("sub")
        username = payload.get("username")
        if not user_id:
            raise HTTPException(status_code=401, detail="Неверный refresh token")
    except Exception:
        raise HTTPException(status_code=401, detail="Неверный refresh token")

    new_access = create_access_token(data={"sub": user_id, "username": username})

    resp = JSONResponse({"message": "Токен обновлён", "access_token": new_access})
    _set_access_cookie(resp, new_access)
    return resp


@router.get("/me")
async def read_users_me(current_user: models.User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "username": current_user.username,
        "created_at": current_user.created_at
    }


@router.get("/my_rooms")
async def my_rooms(
    current_user: models.User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(models.Room)
        .join(models.RoomMember, models.RoomMember.room_id == models.Room.id)
        .where(models.RoomMember.user_id == current_user.id)
        .order_by(desc(models.Room.updated_at))
    )
    rooms = result.scalars().all()
    return [
        {
            "id": r.id,
            "title": r.title,
            "platform": r.platform,
            "video_id": r.video_id,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        }
        for r in rooms
    ]

@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(
        "access_token",
        httponly=True,
        samesite="lax",
        secure=True if os.getenv("RENDER") else False,
    )
    response.delete_cookie(
        "refresh_token",
        httponly=True,
        samesite="lax",
        secure=True if os.getenv("RENDER") else False,
    )
    return {"message": "Выход выполнен"}
