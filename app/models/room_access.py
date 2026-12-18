# app/models/room_access.py
"""ORM-модель токена доступа к приватной комнате."""

import datetime
import secrets

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.constants import ROOM_ID_MAX_LEN, TOKEN_MAX_LEN, utcnow


class RoomAccess(Base):
    """Токен доступа к приватной комнате.

    Attributes:
        id: Первичный ключ.
        token: Уникальный токен доступа.
        room_id: ID комнаты.
        user_id: ID пользователя.
        expires_at: Время истечения доступа (UTC).
        created_at: Время создания (UTC).
    """

    __tablename__ = "room_access"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    token: Mapped[str] = mapped_column(
        String(TOKEN_MAX_LEN), unique=True, nullable=False, index=True
    )
    room_id: Mapped[str] = mapped_column(
        String(ROOM_ID_MAX_LEN),
        ForeignKey("rooms.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    expires_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, nullable=False
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, nullable=False
    )

    __table_args__ = (
        Index("ix_room_access_room_user", "room_id", "user_id"),
    )

    @staticmethod
    def new_token() -> str:
        """Генерирует новый токен доступа.

        Returns:
            str: URL-безопасный токен (32 байта).
        """
        return secrets.token_urlsafe(32)

    def is_valid(self) -> bool:
        """Проверяет, не истёк ли срок действия токена.

        Returns:
            bool: ``True``, если доступ ещё действителен.
        """
        return self.expires_at > utcnow()