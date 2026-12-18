# app/schemas/room.py
"""Pydantic-схемы комнат."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class RoomResponse(BaseModel):
    """Ответ с данными комнаты.

    Attributes:
        id: ID комнаты.
        title: Название комнаты (опционально).
        platform: Платформа видео (``youtube``/``vk``/``rutube``).
        video_id: ID видео на платформе.
        updated_at: Время последнего обновления.
        is_host: Является ли текущий пользователь хостом.
    """

    id: str
    title: Optional[str] = None
    platform: Optional[str] = None
    video_id: Optional[str] = None
    updated_at: Optional[datetime] = None
    is_host: bool

    model_config = {
        "from_attributes": True,
    }