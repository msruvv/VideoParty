# app/services/room_service.py
"""Сервис комнат: доступ, участники, создание."""

import logging
import secrets
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError

from app import models
from app.core.config import settings
from app.core.database import async_session_maker

logger = logging.getLogger(__name__)

MAX_ROOM_ID_ATTEMPTS = 3


async def check_room_access(
    room_id: str,
    user_id: int,
    token: Optional[str],
) -> bool:
    """Проверяет наличие действующего доступа к приватной комнате.

    Просроченный токен удаляется из БД.

    Args:
        room_id: Идентификатор комнаты.
        user_id: ID пользователя.
        token: Значение room-токена из cookie.

    Returns:
        bool: ``True``, если доступ действителен.
    """
    if not token:
        return False
    async with async_session_maker() as db:
        result = await db.execute(
            select(models.RoomAccess).where(
                and_(
                    models.RoomAccess.token == token,
                    models.RoomAccess.room_id == room_id,
                    models.RoomAccess.user_id == user_id,
                )
            )
        )
        access = result.scalar_one_or_none()
        if access is None:
            return False
        if not access.is_valid():
            await db.delete(access)
            await db.commit()
            logger.info("Просроченный доступ удалён: room=%s, user=%s", room_id, user_id)
            return False
        return True


async def issue_room_access(room_id: str, user_id: int) -> str:
    """Создаёт новый room-токен и сохраняет его в БД.

    Args:
        room_id: Идентификатор комнаты.
        user_id: ID пользователя.

    Returns:
        str: Сгенерированный токен доступа.
    """
    token = models.RoomAccess.new_token()
    expires = datetime.utcnow() + timedelta(
        hours=settings.ROOM_ACCESS_EXPIRE_HOURS
    )
    async with async_session_maker() as db:
        db.add(models.RoomAccess(
            token=token,
            room_id=room_id,
            user_id=user_id,
            expires_at=expires,
        ))
        await db.commit()
    logger.info("Выдан доступ к комнате: room=%s, user=%s", room_id, user_id)
    return token


async def upsert_member(
    room_id: str,
    user_id: int,
    owner_id: Optional[int],
) -> None:
    """Создаёт запись участника комнаты, если её ещё нет.

    Роль ``host`` назначается владельцу комнаты.

    Args:
        room_id: Идентификатор комнаты.
        user_id: ID пользователя.
        owner_id: ID владельца комнаты (или ``None``).
    """
    async with async_session_maker() as db:
        result = await db.execute(
            select(models.RoomMember).where(
                models.RoomMember.room_id == room_id,
                models.RoomMember.user_id == user_id,
            )
        )
        if result.scalar_one_or_none() is not None:
            return
        role = "host" if (owner_id is not None and owner_id == user_id) else "member"
        db.add(models.RoomMember(
            room_id=room_id,
            user_id=user_id,
            role=role,
        ))
        await db.commit()
        logger.info("Участник добавлен: room=%s, user=%s, role=%s", room_id, user_id, role)


async def create_unique_room(
    video_id: str,
    platform: str,
    title: Optional[str],
    owner_id: int,
    is_private: bool,
    password_hash: Optional[str],
    control_mode: str,
) -> str:
    """Создаёт комнату с уникальным ID.

    Args:
        video_id: ID видео на платформе.
        platform: Имя платформы.
        title: Название комнаты или ``None``.
        owner_id: ID владельца.
        is_private: Признак приватной комнаты.
        password_hash: Хеш пароля комнаты или ``None``.
        control_mode: Режим управления плеером.

    Returns:
        str: Сгенерированный ID комнаты.

    Raises:
        RuntimeError: Если не удалось подобрать уникальный ID.
    """
    for _ in range(MAX_ROOM_ID_ATTEMPTS):
        candidate = secrets.token_urlsafe(8)
        try:
            async with async_session_maker() as db:
                db.add(models.Room(
                    id=candidate,
                    video_id=video_id,
                    platform=platform,
                    title=title,
                    owner_id=owner_id,
                    is_private=is_private,
                    password_hash=password_hash,
                    control_mode=control_mode,
                ))
                await db.flush()
                db.add(models.RoomMember(
                    room_id=candidate,
                    user_id=owner_id,
                    role="host",
                ))
                await db.commit()
            logger.info("Комната создана: room_id=%s, owner_id=%s", candidate, owner_id)
            return candidate
        except IntegrityError:
            continue
    logger.error("Не удалось создать комнату: owner_id=%s", owner_id)
    raise RuntimeError("Не удалось создать комнату")


async def ensure_member(
    db,
    room_id: str,
    user_id_int: int,
    room_owner_id: Optional[int],
) -> str:
    """Гарантирует наличие участника и возвращает его роль.

    Args:
        db: Асинхронная сессия БД.
        room_id: Идентификатор комнаты.
        user_id_int: ID пользователя (int).
        room_owner_id: ID владельца комнаты.

    Returns:
        str: Роль пользователя (``host`` или ``member``).
    """
    member_result = await db.execute(
        select(models.RoomMember).where(
            and_(
                models.RoomMember.room_id == room_id,
                models.RoomMember.user_id == user_id_int,
            )
        )
    )
    member = member_result.scalar_one_or_none()
    is_owner = (room_owner_id is not None and room_owner_id == user_id_int)

    if member is None:
        role = "host" if is_owner else "member"
        db.add(models.RoomMember(
            room_id=room_id,
            user_id=user_id_int,
            role=role,
        ))
        await db.commit()
        return role

    if is_owner and member.role != "host":
        member.role = "host"
        await db.commit()
        return "host"

    return member.role


async def load_roles(db, room_id: str) -> dict:
    """Загружает роли всех участников комнаты.

    Args:
        db: Асинхронная сессия БД.
        room_id: Идентификатор комнаты.

    Returns:
        dict: Словарь ``user_id -> role``.
    """
    members_result = await db.execute(
        select(models.RoomMember).where(models.RoomMember.room_id == room_id)
    )
    return {m.user_id: m.role for m in members_result.scalars().all()}


async def delete_room_data(room_id: str) -> None:
    """Удаляет комнату и все связанные записи из БД.

    Args:
        room_id: Идентификатор комнаты.
    """
    async with async_session_maker() as db:
        msg_result = await db.execute(
            select(models.Message).where(models.Message.room_id == room_id)
        )
        for m in msg_result.scalars().all():
            await db.delete(m)

        member_result = await db.execute(
            select(models.RoomMember).where(models.RoomMember.room_id == room_id)
        )
        for m in member_result.scalars().all():
            await db.delete(m)

        access_result = await db.execute(
            select(models.RoomAccess).where(models.RoomAccess.room_id == room_id)
        )
        for a in access_result.scalars().all():
            await db.delete(a)

        room = await db.get(models.Room, room_id)
        if room:
            await db.delete(room)
        await db.commit()
    logger.info("Комната удалена: room_id=%s", room_id)