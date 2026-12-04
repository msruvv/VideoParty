# routers/router_auth.py
from fastapi import APIRouter, Depends, HTTPException, status, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel

from database import get_db
from auth import get_password_hash, verify_password, create_access_token, get_current_user
import models

router = APIRouter(prefix="/auth", tags=["Авторизация"])


# Схема для регистрации
class UserCreate(BaseModel):
    username: str
    password: str


# 1. РЕГИСТРАЦИЯ
@router.post("/register")
async def register(user_data: UserCreate, db: AsyncSession = Depends(get_db)):
    # Проверяем, есть ли такой пользователь
    result = await db.execute(select(models.User).where(models.User.username == user_data.username))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Пользователь уже существует")

    # Создаем нового (пароль хешируем!)
    new_user = models.User(
        username=user_data.username,
        hashed_password=get_password_hash(user_data.password)
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)

    return {"message": "Пользователь создан", "user_id": new_user.id}


# 2. ЛОГИН (Установка HttpOnly Cookie)
@router.post("/login")
async def login(
        response: Response,  # <--- Добавляем Response для установки куки
        form_data: OAuth2PasswordRequestForm = Depends(),
        db: AsyncSession = Depends(get_db)
):
    # Ищем пользователя по имени
    result = await db.execute(select(models.User).where(models.User.username == form_data.username))
    user = result.scalar_one_or_none()

    # Проверяем пароль
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверное имя пользователя или пароль",
        )

    # Генерируем токен (кладем ID и username)
    access_token = create_access_token(data={"sub": str(user.id), "username": user.username})

    # Устанавливаем токен в HttpOnly Cookie
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,  # Защита от XSS (JS не увидит токен)
        samesite="lax",  # Защита от CSRF
        secure=False,  # Поставьте True, если перейдете на HTTPS
        max_age=60 * 60 * 24 * 7  # Живет 7 дней
    )

    # В ответе возвращаем только данные пользователя (без токена!)
    return {"message": "Успешный вход", "username": user.username, "user_id": user.id}


# 3. ПОЛУЧЕНИЕ ДАННЫХ ПРОФИЛЯ (Защищенный эндпоинт)
@router.get("/me")
async def read_users_me(current_user: models.User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "username": current_user.username,
        "created_at": current_user.created_at
    }