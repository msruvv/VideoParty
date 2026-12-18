# app/models/message.py
"""ORM-модель сообщения в чате комнаты."""

import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.constants import utcnow

if TYPE_CHECKING:
    from app.models.room import Room
    from app.models.user import User


class Message(Base):
    """Сообщение в чате комнаты.

    Attributes:
        id: Первичный ключ.
        room_id: ID комнаты.
        user_id: ID автора (``None`` для системных сообщений).
        reply_to_id: ID сообщения, на которое это ответ.
        text: Текст сообщения.
        created_at: Время создания (UTC).
        room: Комната.
        user: Автор.
        reply_to: Родительское сообщение.
    """

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[str] = mapped_column(ForeignKey("rooms.id"))
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )

    reply_to_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("messages.id"), nullable=True
    )

    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, index=True
    )

    room: Mapped["Room"] = relationship(back_populates="messages")
    user: Mapped[Optional["User"]] = relationship(back_populates="messages")
    reply_to: Mapped[Optional["Message"]] = relationship(remote_side=[id])