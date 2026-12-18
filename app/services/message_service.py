# app/services/message_service.py
"""Сервис сообщений: загрузка истории, сохранение системных."""

import logging

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app import models
from app.core.database import async_session_maker
from app.services.message_serializer import serialize_message, system_message

logger = logging.getLogger(__name__)

HISTORY_LIMIT = 100


async def load_history(
    db,
    room_id: str,
    viewer_id,
    roles_by_uid: dict,
) -> list:
    """Загружает последние сообщения комнаты.

    Args:
        db: Асинхронная сессия БД.
        room_id: Идентификатор комнаты.
        viewer_id: ID пользователя для флага ``is_self``.
        roles_by_uid: Словарь ``user_id -> role``.

    Returns:
        list[dict]: Список сериализованных сообщений.
    """
    msg_result = await db.execute(
        select(models.Message)
        .options(
            joinedload(models.Message.user),
            joinedload(models.Message.reply_to).joinedload(models.Message.user),
        )
        .where(models.Message.room_id == room_id)
        .order_by(models.Message.id.desc())
        .limit(HISTORY_LIMIT)
    )
    db_messages = list(reversed(msg_result.scalars().all()))
    return [serialize_message(m, viewer_id, roles_by_uid) for m in db_messages]


async def save_system_message(room_id: str, text: str) -> dict:
    """Сохраняет системное сообщение в БД и возвращает его JSON.

    Args:
        room_id: Идентификатор комнаты.
        text: Текст сообщения.

    Returns:
        dict: JSON-представление сохранённого сообщения.
    """
    async with async_session_maker() as db:
        sys_msg = models.Message(room_id=room_id, user_id=None, text=text)
        db.add(sys_msg)
        await db.commit()
        await db.refresh(sys_msg)
        logger.debug("Системное сообщение в комнате %s: %s", room_id, text)
        return system_message(text, sys_msg.created_at)