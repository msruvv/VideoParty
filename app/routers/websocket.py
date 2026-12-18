# app/routers/websocket.py
"""WebSocket-роутер."""

import asyncio
import logging
import time
from typing import Optional

import jwt
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from jwt.exceptions import InvalidTokenError
from sqlalchemy import select

from app import models
from app.core.database import async_session_maker
from app.core.security import ALGORITHM, SECRET_KEY
from app.services.chat_service import handle_chat_message
from app.services.message_service import load_history, save_system_message
from app.services.room_manager import manager
from app.services.room_service import (
    check_room_access,
    delete_room_data,
    ensure_member,
    load_roles,
)

logger = logging.getLogger(__name__)

router = APIRouter()

CONTROL_ACTIONS = {
    "play", "pause", "seek", "ad_pause", "ad_resume", "time_update",
}

RECEIVE_TIMEOUT_SEC = 10.0
TOKEN_REFRESH_THRESHOLD_SEC = 60


# --- Аутентификация ---

async def _authenticate_websocket(
    websocket: WebSocket,
    fallback_username: str,
) -> Optional[dict]:
    """Аутентифицирует WebSocket по access-cookie.

    Args:
        websocket: WebSocket-соединение.
        fallback_username: Имя пользователя по умолчанию.

    Returns:
        Optional[dict]: ``{"user_id", "username", "exp"}`` или ``None``.
    """
    token = websocket.cookies.get("access_token")
    if not token:
        await websocket.close(code=1008, reason="No token provided")
        return None

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("type") != "access":
            raise InvalidTokenError
        authenticated_user_id = payload.get("sub")
        if not authenticated_user_id:
            raise InvalidTokenError
        return {
            "user_id": str(authenticated_user_id),
            "username": payload.get("username", fallback_username),
            "exp": payload.get("exp"),
        }
    except InvalidTokenError:
        await websocket.close(code=1008, reason="Invalid token")
        return None


async def _check_room_access_for_ws(
    websocket: WebSocket,
    room_id: str,
    user_id_int: int,
) -> bool:
    """Проверяет доступ к комнате (приватность и room-токен) до ``accept()``.

    Args:
        websocket: WebSocket-соединение.
        room_id: Идентификатор комнаты.
        user_id_int: ID пользователя (int).

    Returns:
        bool: ``True``, если доступ разрешён.
    """
    async with async_session_maker() as db:
        room_check = await db.get(models.Room, room_id)
        if room_check is None:
            await websocket.close(code=1008, reason="Room not found")
            return False

        if not room_check.is_private:
            return True

        is_owner = (room_check.owner_id == user_id_int)
        if is_owner:
            return True

        room_token = websocket.cookies.get(f"room_access_{room_id}")
        has_access = await check_room_access(room_id, user_id_int, room_token)
        if not has_access:
            await websocket.close(code=1008, reason="Room access required")
            return False
        return True


async def _receive_with_token_check(
    websocket: WebSocket,
    token_exp: Optional[float],
    awaiting_token: bool,
):
    """Принимает JSON-сообщение с таймаутом и проверкой истечения токена.

    Args:
        websocket: WebSocket-соединение.
        token_exp: Unix-время истечения access-токена.
        awaiting_token: Флаг, что уже отправлено ``token_expired``.

    Returns:
        dict | None | object: Сообщение, ``None`` при таймауте или
        маркер ``_TOKEN_EXPIRED``.
    """
    try:
        return await asyncio.wait_for(
            websocket.receive_json(), timeout=RECEIVE_TIMEOUT_SEC
        )
    except asyncio.TimeoutError:
        if (
            token_exp
            and time.time() > token_exp - TOKEN_REFRESH_THRESHOLD_SEC
            and not awaiting_token
        ):
            try:
                await websocket.send_json({"action": "token_expired"})
            except Exception:
                return None
            return _TOKEN_EXPIRED
        return None


_TOKEN_EXPIRED = object()


# --- WebSocket ---

@router.websocket("/ws/{room_id}/{user_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    room_id: str,
    user_id: str,
    username: str = Query("Аноним"),
):
    """WebSocket-эндпоинт комнаты: чат и синхронизация плеера.

    Args:
        websocket: WebSocket-соединение.
        room_id: Идентификатор комнаты.
        user_id: ID пользователя из пути (перезаписывается токеном).
        username: Имя пользователя по умолчанию.
    """
    auth_data = await _authenticate_websocket(websocket, username)
    if auth_data is None:
        return

    user_id = auth_data["user_id"]
    username = auth_data["username"]
    token_exp = auth_data["exp"]
    user_id_int = int(auth_data["user_id"])

    if not await _check_room_access_for_ws(websocket, room_id, user_id_int):
        return

    await websocket.accept()
    manager.add_connection(room_id, user_id, websocket)

    logger.info("WS подключён: room=%s, user=%s", room_id, username)

    left = False
    my_role: str = "member"
    roles_by_uid: dict = {}
    room_owner_id: Optional[int] = None

    async with async_session_maker() as db:
        room_result = await db.execute(select(models.Room).where(models.Room.id == room_id))
        room = room_result.scalar_one()
        room_owner_id = room.owner_id

        my_role = await ensure_member(db, room_id, user_id_int, room_owner_id)
        roles_by_uid = await load_roles(db, room_id)
        history = await load_history(db, room_id, user_id, roles_by_uid)

        await websocket.send_json({
            "action": "sync_state",
            "videoId": room.video_id,
            "platform": room.platform,
            "playing": room.is_playing,
            "time": room.current_time,
            "messages": history,
            "my_role": my_role,
            "owner_id": room_owner_id,
            "control_mode": room.control_mode,
        })

        join_msg = await save_system_message(room_id, f"{username} присоединился")
        await manager.broadcast(room_id, join_msg, sender_id=user_id)
        await websocket.send_json(join_msg)

    awaiting_token = False
    control_mode = room.control_mode or "all"

    try:
        while True:
            data = await _receive_with_token_check(
                websocket, token_exp, awaiting_token,
            )
            if data is _TOKEN_EXPIRED:
                awaiting_token = True
                continue
            if data is None:
                continue
            if not isinstance(data, dict):
                continue

            action = data.get("action")

            if action in CONTROL_ACTIONS and control_mode == "host" and my_role != "host":
                await websocket.send_json({
                    "action": "error",
                    "message": "Управлять плеером может только хост",
                })
                continue

            if action == "update_token":
                awaiting_token = False
                new_token = data.get("token")
                if not new_token:
                    continue
                try:
                    new_payload = jwt.decode(
                        new_token, SECRET_KEY, algorithms=[ALGORITHM]
                    )
                    if new_payload.get("type") != "access":
                        raise InvalidTokenError
                    token_exp = new_payload.get("exp")
                    await websocket.send_json({"action": "token_updated"})
                except InvalidTokenError:
                    await websocket.close(code=1008, reason="Invalid new token")
                    break
                continue

            if action == "leave":
                if not left:
                    left = True
                    manager.remove_connection(room_id, user_id)
                    leave_msg = await save_system_message(
                        room_id, f"{username} покинул"
                    )
                    await manager.broadcast(room_id, leave_msg, sender_id=user_id)
                break

            if action == "delete_room":
                if my_role != "host":
                    await websocket.send_json({
                        "action": "error",
                        "message": "Только хост может удалить комнату",
                    })
                    continue
                await delete_room_data(room_id)
                await manager.broadcast(
                    room_id, {"action": "room_deleted"}, sender_id=user_id
                )
                for uid, conn in list(manager.connections.get(room_id, {}).items()):
                    try:
                        await conn.close(code=1000, reason="Room deleted")
                    except Exception:
                        pass
                manager.connections.pop(room_id, None)
                break

            if action == "time_update":
                async with async_session_maker() as db:
                    room = await db.get(models.Room, room_id)
                    if room:
                        room.current_time = data.get("time", 0)
                        room.is_playing = True
                        await db.commit()
                continue

            if action == "ad_pause":
                async with async_session_maker() as db:
                    room = await db.get(models.Room, room_id)
                    if room:
                        room.is_playing = False
                        await db.commit()
                await manager.broadcast(
                    room_id, {"action": "ad_pause"}, sender_id=user_id
                )
                continue

            if action == "request_sync":
                async with async_session_maker() as db:
                    room = await db.get(models.Room, room_id)
                    if room:
                        history = await load_history(
                            db, room_id, user_id, roles_by_uid
                        )
                        await websocket.send_json({
                            "action": "sync_state",
                            "videoId": room.video_id,
                            "platform": room.platform,
                            "playing": room.is_playing,
                            "time": room.current_time,
                            "messages": history,
                            "my_role": my_role,
                            "owner_id": room_owner_id,
                            "control_mode": room.control_mode,
                        })
                continue

            if action == "chat":
                await handle_chat_message(
                    websocket, manager, room_id, user_id, user_id_int,
                    my_role, roles_by_uid, data,
                )
                continue

            if action == "change_video":
                if control_mode == "host" and my_role != "host":
                    await websocket.send_json({
                        "action": "error",
                        "message": "Менять видео может только хост",
                    })
                    continue
                async with async_session_maker() as db:
                    room = await db.get(models.Room, room_id)
                    if room:
                        room.video_id = data.get("videoId")
                        room.platform = data.get("platform")
                        room.current_time = 0.0
                        room.is_playing = False
                        await db.commit()
                await manager.broadcast(room_id, data, sender_id=user_id)
                await websocket.send_json(data)
                continue

            if action == "ad_resume":
                async with async_session_maker() as db:
                    room = await db.get(models.Room, room_id)
                    if room:
                        incoming_time = data.get("time")
                        if incoming_time is not None and incoming_time > 0:
                            room.current_time = incoming_time
                        room.is_playing = True
                        await db.commit()
                        time_val = room.current_time
                    else:
                        time_val = data.get("time", 0)
                await manager.broadcast(
                    room_id,
                    {"action": "play", "time": time_val},
                    sender_id=user_id,
                )
                continue

            if action in ("play", "pause", "seek"):
                async with async_session_maker() as db:
                    room = await db.get(models.Room, room_id)
                    if room:
                        if action == "play":
                            room.is_playing = True
                        if action == "pause":
                            room.is_playing = False
                        if data.get("time") is not None:
                            room.current_time = data.get("time")
                        await db.commit()
                await manager.broadcast(room_id, data, sender_id=user_id)

    except WebSocketDisconnect:
        if not left:
            left = True
            manager.remove_connection(room_id, user_id)
            logger.info("WS отключён: room=%s, user=%s", room_id, username)
            leave_msg = await save_system_message(room_id, f"{username} покинул.")
            await manager.broadcast(room_id, leave_msg, sender_id=user_id)