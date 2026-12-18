# app/services/chat_service.py
"""Сервис чата: сохранение и рассылка сообщений."""

import logging

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app import models
from app.core.database import async_session_maker
from app.services.message_serializer import serialize_message

logger = logging.getLogger(__name__)


async def handle_chat_message(
    websocket,
    manager,
    room_id: str,
    user_id: str,
    user_id_int: int,
    my_role: str,
    roles_by_uid: dict,
    data: dict,
) -> None:
    """Обрабатывает сообщение чата: сохраняет и рассылает.

    Args:
        websocket: WebSocket-соединение отправителя.
        manager: Менеджер WebSocket-подключений.
        room_id: Идентификатор комнаты.
        user_id: ID пользователя (строка).
        user_id_int: ID пользователя (int).
        my_role: Роль отправителя.
        roles_by_uid: Словарь ``user_id -> role``.
        data: Входящее JSON-сообщение.
    """
    text = (data.get("text") or "").strip()
    if not text:
        return
    reply_to_id = data.get("reply_to")

    async with async_session_maker() as db:
        valid_reply_id = None
        if reply_to_id is not None:
            try:
                reply_to_id_int = int(reply_to_id)
            except (TypeError, ValueError):
                reply_to_id_int = None
            if reply_to_id_int is not None:
                parent = await db.get(models.Message, reply_to_id_int)
                if parent is not None and parent.room_id == room_id:
                    valid_reply_id = reply_to_id_int

        new_msg = models.Message(
            room_id=room_id,
            user_id=user_id_int,
            text=text,
            reply_to_id=valid_reply_id,
        )
        db.add(new_msg)
        await db.commit()

        refreshed = await db.execute(
            select(models.Message)
            .options(
                joinedload(models.Message.user),
                joinedload(models.Message.reply_to).joinedload(models.Message.user),
            )
            .where(models.Message.id == new_msg.id)
        )
        new_msg = refreshed.scalar_one()

        if user_id_int not in roles_by_uid:
            roles_by_uid[user_id_int] = my_role

        msg_self = serialize_message(new_msg, user_id, roles_by_uid)
        msg_others = {**msg_self, "is_self": False}

    await manager.broadcast(room_id, msg_others, sender_id=user_id)
    await websocket.send_json(msg_self)
    logger.debug("Сообщение в комнате %s от user_id=%s", room_id, user_id_int)