# app/models/user.py
"""ORM-модель пользователя."""

import datetime
from typing import TYPE_CHECKING, List

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.constants import USERNAME_MAX_LEN, utcnow

if TYPE_CHECKING:
    from app.models.message import Message


class User(Base):
    """Пользователь приложения.

    Attributes:
        id: Первичный ключ.
        username: Уникальный логин.
        hashed_password: Хеш пароля.
        created_at: Время регистрации (UTC).
        messages: Сообщения пользователя.
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(
        String(USERNAME_MAX_LEN), unique=True, index=True
    )
    hashed_password: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )

    messages: Mapped[List["Message"]] = relationship(back_populates="user")