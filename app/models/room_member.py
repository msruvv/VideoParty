# app/models/room_member.py
"""ORM-модель участника комнаты."""

import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.constants import ROLE_MAX_LEN, ROLE_MEMBER, utcnow

if TYPE_CHECKING:
    from app.models.room import Room


class RoomMember(Base):
    """Участник комнаты.

    Attributes:
        id: Первичный ключ.
        room_id: ID комнаты.
        user_id: ID пользователя.
        role: Роль (``host`` или ``member``).
        joined_at: Время присоединения (UTC).
        room: Комната.
    """

    __tablename__ = "room_members"

    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[str] = mapped_column(
        ForeignKey("rooms.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(
        String(ROLE_MAX_LEN), default=ROLE_MEMBER
    )
    joined_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=utcnow
    )

    __table_args__ = (
        UniqueConstraint("room_id", "user_id", name="uq_room_member"),
    )

    room: Mapped["Room"] = relationship(back_populates="members")