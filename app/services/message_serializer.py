# app/services/message_serializer.py
"""Сериализация сообщений чата в JSON для клиента."""

from typing import Optional

from app import models


def serialize_message(
    message: models.Message,
    viewer_id,
    roles_by_uid: dict,
) -> dict:
    """Преобразует ORM-сообщение в JSON-структуру для клиента.

    Args:
        message: ORM-объект сообщения.
        viewer_id: ID пользователя, для которого сериализуется.
        roles_by_uid: Словарь ``user_id -> role``.

    Returns:
        dict: JSON-представление сообщения.
    """
    is_my = (
        message.user_id is not None
        and str(message.user_id) == str(viewer_id)
    )

    if message.user_id is None:
        author_name = "Система"
        author_role = None
    else:
        author_name = message.user.username if message.user else "Пользователь"
        author_role = roles_by_uid.get(message.user_id)

    reply = None
    if message.reply_to is not None:
        rt = message.reply_to
        if rt.user_id is None:
            rt_name, rt_role = "Система", None
        else:
            rt_name = rt.user.username if rt.user else "Пользователь"
            rt_role = roles_by_uid.get(rt.user_id)
        reply = {
            "id": rt.id,
            "user": rt_name,
            "role": rt_role,
            "text": rt.text,
        }

    return {
        "action": "chat",
        "id": message.id,
        "user": author_name,
        "role": author_role,
        "text": message.text,
        "is_self": is_my,
        "time": (
            message.created_at.isoformat() + "Z"
            if message.created_at else None
        ),
        "reply_to": reply,
    }


def system_message(text: str, created_at) -> dict:
    """Формирует JSON системного сообщения.

    Args:
        text: Текст системного сообщения.
        created_at: Время создания (datetime или ``None``).

    Returns:
        dict: JSON-представление системного сообщения.
    """
    return {
        "action": "chat",
        "user": "Система",
        "text": text,
        "is_self": False,
        "time": created_at.isoformat() + "Z" if created_at else None,
    }