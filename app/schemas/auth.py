# app/schemas/auth.py
"""Pydantic-схемы аутентификации."""

from pydantic import BaseModel


class UserCreate(BaseModel):
    """Схема запроса на регистрацию пользователя.

    Attributes:
        username: Логин пользователя.
        password: Пароль в открытом виде.
    """

    username: str
    password: str