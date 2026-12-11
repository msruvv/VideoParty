# routers/router_socket.py
import time
import asyncio
from typing import Dict, Optional

from fastapi import WebSocket, WebSocketDisconnect, APIRouter, Query
from sqlalchemy import select, and_
from sqlalchemy.orm import joinedload

from database import async_session_maker
import models
import auth
import jwt
from jwt.exceptions import InvalidTokenError

router = APIRouter()


class RoomManager:
    def __init__(self):
        self.connections: Dict[str, Dict[str, WebSocket]] = {}

    def add_connection(self, room_id: str, user_id: str, ws: WebSocket):
        self.connections.setdefault(room_id, {})[user_id] = ws

    def remove_connection(self, room_id: str, user_id: str):
        if room_id in self.connections and user_id in self.connections[room_id]:
            del self.connections[room_id][user_id]
            if not self.connections[room_id]:
                del self.connections[room_id]

    async def broadcast(self, room_id: str, message: dict, sender_id: Optional[str] = None):
        for uid, conn in list(self.connections.get(room_id, {}).items()):
            if uid == sender_id:
                continue
            try:
                await conn.send_json(message)
            except Exception:
                pass


manager = RoomManager()


# ============================================================
# СЕРИАЛИЗАЦИЯ
# ============================================================

def _serialize_message(m: models.Message, viewer_id, roles_by_uid: dict) -> dict:
    is_my = (m.user_id is not None and str(m.user_id) == str(viewer_id))
    if m.user_id is None:
        author_name = "Система"
        author_role = None
    else:
        author_name = m.user.username if m.user else "Пользователь"
        author_role = roles_by_uid.get(m.user_id)

    reply = None
    if m.reply_to is not None:
        rt = m.reply_to
        if rt.user_id is None:
            rt_name = "Система"
            rt_role = None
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
        "id": m.id,
        "user": author_name,
        "role": author_role,
        "text": m.text,
        "is_self": is_my,
        "time": m.created_at.isoformat() + "Z" if m.created_at else None,
        "reply_to": reply,
    }


def _system_message(text: str, created_at) -> dict:
    return {
        "action": "chat",
        "user": "Система",
        "text": text,
        "is_self": False,
        "time": created_at.isoformat() + "Z" if created_at else None,
    }


# ============================================================
# WEBSOCKET
# ============================================================

@router.websocket("/ws/{room_id}/{user_id}")
async def websocket_endpoint(
        websocket: WebSocket,
        room_id: str,
        user_id: str,
        username: str = Query("Аноним"),
):
    # --- Аутентификация ---
    token = websocket.cookies.get("access_token")
    if not token:
        await websocket.close(code=1008, reason="No token provided")
        return

    try:
        payload = jwt.decode(token, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
        if payload.get("type") != "access":
            raise InvalidTokenError
        authenticated_user_id = payload.get("sub")
        authenticated_username = payload.get("username", username)
        if not authenticated_user_id:
            raise InvalidTokenError
        token_exp = payload.get("exp")
    except InvalidTokenError:
        await websocket.close(code=1008, reason="Invalid token")
        return

    user_id = str(authenticated_user_id)
    username = authenticated_username
    user_id_int = int(authenticated_user_id)

    await websocket.accept()
    manager.add_connection(room_id, user_id, websocket)
    left = False

    # Эти переменные нужны вне `async with` (в цикле сообщений)
    my_role: str = "member"
    roles_by_uid: dict = {}
    room_owner_id: Optional[int] = None

    async with async_session_maker() as db:
        # --- Комната ---
        room_result = await db.execute(select(models.Room).where(models.Room.id == room_id))
        room = room_result.scalar_one_or_none()
        if not room:
            room = models.Room(id=room_id)
            db.add(room)
            await db.commit()
            await db.refresh(room)

        room_owner_id = room.owner_id

        # --- Upsert участника ---
        member_result = await db.execute(
            select(models.RoomMember).where(
                and_(
                    models.RoomMember.room_id == room_id,
                    models.RoomMember.user_id == user_id_int,
                )
            )
        )
        member = member_result.scalar_one_or_none()

        is_owner = room.owner_id is not None and room.owner_id == user_id_int

        if member is None:
            role = "host" if is_owner else "member"
            db.add(models.RoomMember(
                room_id=room_id,
                user_id=user_id_int,
                role=role,
            ))
            await db.commit()
            my_role = role
        elif is_owner and member.role != "host":
            member.role = "host"
            await db.commit()
            my_role = "host"
        else:
            my_role = member.role

        # --- Роли всех участников комнаты (для бейджей авторов) ---
        members_result = await db.execute(
            select(models.RoomMember).where(models.RoomMember.room_id == room_id)
        )
        roles_by_uid = {m.user_id: m.role for m in members_result.scalars().all()}

        # --- История ---
        msg_result = await db.execute(
            select(models.Message)
            .options(
                joinedload(models.Message.user),
                joinedload(models.Message.reply_to).joinedload(models.Message.user),
            )
            .where(models.Message.room_id == room_id)
            .order_by(models.Message.id.desc())
            .limit(100)
        )
        db_messages = list(reversed(msg_result.scalars().all()))
        history = [_serialize_message(m, authenticated_user_id, roles_by_uid) for m in db_messages]

        await websocket.send_json({
            "action": "sync_state",
            "videoId": room.video_id,
            "platform": room.platform,
            "playing": room.is_playing,
            "time": room.current_time,
            "messages": history,
            "my_role": my_role,
            "owner_id": room_owner_id,
        })

        # --- Системное «присоединился» ---
        join_text = f"{username} присоединился"
        sys_msg = models.Message(room_id=room_id, user_id=None, text=join_text)
        db.add(sys_msg)
        await db.commit()
        await db.refresh(sys_msg)

        join_msg = _system_message(join_text, sys_msg.created_at)
        await manager.broadcast(room_id, join_msg, sender_id=user_id)
        await websocket.send_json(join_msg)

    # ============================================================
    # ЦИКЛ СООБЩЕНИЙ
    # ============================================================
    awaiting_token = False

    try:
        while True:
            try:
                data = await asyncio.wait_for(websocket.receive_json(), timeout=10.0)
            except asyncio.TimeoutError:
                if token_exp and time.time() > token_exp - 60 and not awaiting_token:
                    awaiting_token = True
                    try:
                        await websocket.send_json({"action": "token_expired"})
                    except Exception:
                        break
                continue

            if not isinstance(data, dict):
                continue
            action = data.get("action")

            # ---------- Токен ----------
            if action == "update_token":
                new_token = data.get("token")
                if not new_token:
                    awaiting_token = False
                    continue
                try:
                    new_payload = jwt.decode(new_token, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
                    if new_payload.get("type") != "access":
                        raise InvalidTokenError
                    token_exp = new_payload.get("exp")
                    awaiting_token = False
                    await websocket.send_json({"action": "token_updated"})
                except InvalidTokenError:
                    await websocket.close(code=1008, reason="Invalid new token")
                    break
                continue

            # ---------- Выход ----------
            if action == "leave":
                if not left:
                    left = True
                    manager.remove_connection(room_id, user_id)
                    leave_text = f"{username} покинул"
                    async with async_session_maker() as db:
                        sys_msg = models.Message(room_id=room_id, user_id=None, text=leave_text)
                        db.add(sys_msg)
                        await db.commit()
                        await db.refresh(sys_msg)
                        leave_msg = _system_message(leave_text, sys_msg.created_at)
                    await manager.broadcast(room_id, leave_msg, sender_id=user_id)
                break

            # ---------- Удаление комнаты (только хост) ----------
            if action == "delete_room":
                if my_role != "host":
                    await websocket.send_json({"action": "error", "message": "Только хост может удалить комнату"})
                    continue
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
                    room = await db.get(models.Room, room_id)
                    if room:
                        await db.delete(room)
                    await db.commit()

                await manager.broadcast(room_id, {"action": "room_deleted"}, sender_id=user_id)
                for uid, conn in list(manager.connections.get(room_id, {}).items()):
                    try:
                        await conn.close(code=1000, reason="Room deleted")
                    except Exception:
                        pass
                manager.connections.pop(room_id, None)
                break

            # ---------- Время / реклама ----------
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
                await manager.broadcast(room_id, {"action": "ad_pause"}, sender_id=user_id)
                continue

            if action == "request_sync":
                async with async_session_maker() as db:
                    room = await db.get(models.Room, room_id)
                    if room:
                        # подгружаем историю, как при подключении
                        msg_result = await db.execute(
                            select(models.Message)
                            .options(
                                joinedload(models.Message.user),
                                joinedload(models.Message.reply_to).joinedload(models.Message.user),
                            )
                            .where(models.Message.room_id == room_id)
                            .order_by(models.Message.id.desc())
                            .limit(100)
                        )
                        db_messages = list(reversed(msg_result.scalars().all()))
                        history = [_serialize_message(m, authenticated_user_id, roles_by_uid) for m in db_messages]

                        await websocket.send_json({
                            "action": "sync_state",
                            "videoId": room.video_id,
                            "platform": room.platform,
                            "playing": room.is_playing,
                            "time": room.current_time,
                            "messages": history,
                            "my_role": my_role,
                            "owner_id": room_owner_id,
                        })
                continue

            # ---------- Чат ----------
            if action == "chat":
                text = (data.get("text") or "").strip()
                if not text:
                    continue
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

                    # обновляем roles_by_uid на случай, если участник новый
                    if user_id_int not in roles_by_uid:
                        roles_by_uid[user_id_int] = my_role

                    msg_self = _serialize_message(new_msg, user_id, roles_by_uid)
                    msg_others = {**msg_self, "is_self": False}

                await manager.broadcast(room_id, msg_others, sender_id=user_id)
                await websocket.send_json(msg_self)
                continue

            # ---------- Смена видео (только хост) ----------
            if action == "change_video":
                if my_role != "host":
                    await websocket.send_json({"action": "error", "message": "Только хост может менять видео"})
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

            # ---------- Реклама: продолжение ----------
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
                await manager.broadcast(room_id, {"action": "play", "time": time_val}, sender_id=user_id)
                continue

            # ---------- Play / pause / seek ----------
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
            leave_text = f"{username} покинул."
            async with async_session_maker() as db:
                sys_msg = models.Message(room_id=room_id, user_id=None, text=leave_text)
                db.add(sys_msg)
                await db.commit()
                await db.refresh(sys_msg)
                leave_msg = _system_message(leave_text, sys_msg.created_at)
            await manager.broadcast(room_id, leave_msg, sender_id=user_id)
