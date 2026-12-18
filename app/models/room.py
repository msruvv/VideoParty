# app/models/room.py
"""ORM-модель комнаты совместного просмотра."""

import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.constants import (
    CONTROL_MODE_ALL,
    CONTROL_MODE_MAX_LEN,
    ROOM_ID_MAX_LEN,
    ROOM_TITLE_MAX_LEN,
    utcnow,
)

if TYPE_CHECKING:
    from app.models.message import Message
    from app.models.room_member import RoomMember


class Room(Base):
    """Комната совместного просмотра.

    Attributes:
        id: Строковый первичный ключ (генерируется в роутере).
        owner_id: ID владельца (может быть ``None``).
        title: Название комнаты (опционально).
        is_private: Признак приватной комнаты.
        password_hash: Хеш пароля комнаты (если приватная).
        control_mode: Режим управления плеером (``all`` или ``host``).
        video_id: ID видео на платформе.
        platform: Имя платформы (``youtube``/``vk``/``rutube``).
        current_time: Текущая позиция воспроизведения (сек).
        is_playing: Идёт ли воспроизведение.
        created_at: Время создания (UTC).
        updated_at: Время последнего обновления (UTC).
        messages: Сообщения комнаты.
        members: Участники комнаты.
    """

    __tablename__ = "rooms"

    id: Mapped[str] = mapped_column(String(ROOM_ID_MAX_LEN), primary_key=True)
    owner_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )

    title: Mapped[Optional[str]] = mapped_column(
        String(ROOM_TITLE_MAX_LEN), nullable=True
    )

    is_private: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    password_hash: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    control_mode: Mapped[str] = mapped_column(
        String(CONTROL_MODE_MAX_LEN),
        default=CONTROL_MODE_ALL,
        server_default=CONTROL_MODE_ALL,
    )

    video_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    platform: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    current_time: Mapped[float] = mapped_column(Float, default=0.0)
    is_playing: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )

    messages: Mapped[List["Message"]] = relationship(back_populates="room")

    members: Mapped[List["RoomMember"]] = relationship(
        back_populates="room", cascade="all, delete-orphan"
    )