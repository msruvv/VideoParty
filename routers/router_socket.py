import re
from typing import Dict, List, Optional
from fastapi import WebSocket, WebSocketDisconnect, APIRouter, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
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
        if room_id not in self.connections:
            self.connections[room_id] = {}
        self.connections[room_id][user_id] = ws

    def remove_connection(self, room_id: str, user_id: str):
        if room_id in self.connections and user_id in self.connections[room_id]:
            del self.connections[room_id][user_id]
            if not self.connections[room_id]:
                del self.connections[room_id]

    async def broadcast(self, room_id: str, message: dict, sender_id: Optional[str] = None):
        if room_id not in self.connections:
            return
        for uid, conn in self.connections[room_id].items():
            if uid == sender_id:
                continue
            try:
                await conn.send_json(message)
            except Exception:
                pass


manager = RoomManager()


@router.websocket("/ws/{room_id}/{user_id}")
async def websocket_endpoint(
        websocket: WebSocket,
        room_id: str,
        user_id: str,
        username: str = Query("Аноним")
):
    # 1. ДОСТАЕМ ТОКЕН ИЗ КУКИ
    token = websocket.cookies.get("access_token")

    if not token:
        await websocket.close(code=1008, reason="No token provided")
        return

    try:
        payload = jwt.decode(token, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
        authenticated_user_id = payload.get("sub")
        authenticated_username = payload.get("username", username)
        if not authenticated_user_id:
            raise InvalidTokenError
    except Exception:
        await websocket.close(code=1008, reason="Invalid token")
        return

    user_id = str(authenticated_user_id)
    username = authenticated_username

    await websocket.accept()
    manager.add_connection(room_id, user_id, websocket)

    # Флаг, чтобы не записать "покинул" дважды
    left = False

    # 2. ПРИ ПОДКЛЮЧЕНИИ: достаем историю и состояние из БД
    async with async_session_maker() as db:
        room_result = await db.execute(select(models.Room).where(models.Room.id == room_id))
        room = room_result.scalar_one_or_none()

        if not room:
            room = models.Room(id=room_id)
            db.add(room)
            await db.commit()
            await db.refresh(room)

        # Достаем ПОСЛЕДНИЕ 50 сообщений (сортируем по ID)
        msg_result = await db.execute(
            select(models.Message)
            .options(joinedload(models.Message.user))
            .where(models.Message.room_id == room_id)
            .order_by(models.Message.id.desc())
            .limit(50)
        )
        db_messages = list(reversed(msg_result.scalars().all()))

        history = []
        for m in db_messages:
            is_my = (m.user_id is not None and str(m.user_id) == str(authenticated_user_id))
            author_name = m.user.username if m.user else "Система"
            if m.user_id is None:
                author_name = "Система"

            history.append({
                "action": "chat",
                "user": author_name,
                "text": m.text,
                "is_self": is_my,
                "time": m.created_at.isoformat() + "Z" if m.created_at else None
            })

        await websocket.send_json({
            "action": "sync_state",
            "videoId": room.video_id,
            "platform": room.platform,
            "playing": room.is_playing,
            "time": room.current_time,
            "messages": history,
        })

        # 3. СИСТЕМНОЕ СООБЩЕНИЕ О ВХОДЕ
        join_text = f"{username} присоединился."
        sys_msg = models.Message(room_id=room_id, user_id=None, text=join_text)
        db.add(sys_msg)
        await db.commit()
        await db.refresh(sys_msg)

        join_msg = {
            "action": "chat",
            "user": "Система",
            "text": join_text,
            "is_self": False,
            "time": sys_msg.created_at.isoformat() + "Z" if sys_msg.created_at else None
        }
        await manager.broadcast(room_id, join_msg, sender_id=user_id)
        await websocket.send_json(join_msg)

    # 4. ОСНОВНОЙ ЦИКЛ ОБРАБОТКИ СООБЩЕНИЙ
    try:
        while True:
            data = await websocket.receive_json()
            if not isinstance(data, dict):
                continue
            action = data.get("action")

            # ЯВНЫЙ ВЫХОД (нажал Назад, закрыл вкладку)
            if action == "leave":
                if not left:
                    left = True
                    manager.remove_connection(room_id, user_id)

                    leave_text = f"{username} покинул."
                    async with async_session_maker() as db:
                        sys_msg = models.Message(room_id=room_id, user_id=None, text=leave_text)
                        db.add(sys_msg)
                        await db.commit()
                        await db.refresh(sys_msg)

                        leave_msg = {
                            "action": "chat",
                            "user": "Система",
                            "text": leave_text,
                            "is_self": False,
                            "time": sys_msg.created_at.isoformat() + "Z" if sys_msg.created_at else None
                        }
                    await manager.broadcast(room_id, leave_msg, sender_id=user_id)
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
                # Кто-то начал рекламу — ставим комнату на паузу для всех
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
                        await websocket.send_json({
                            "action": "sync_state",
                            "videoId": room.video_id,
                            "platform": room.platform,
                            "playing": room.is_playing,
                            "time": room.current_time,
                            "messages": []
                        })
                continue

            # ЧАТ
            if action == "chat":
                text = data.get("text", "")
                async with async_session_maker() as db:
                    new_msg = models.Message(
                        room_id=room_id,
                        user_id=int(user_id),
                        text=text
                    )
                    db.add(new_msg)
                    await db.commit()
                    await db.refresh(new_msg)
                    msg_time = new_msg.created_at.isoformat() + "Z" if new_msg.created_at else None

                msg = {"action": "chat", "user": username, "text": text, "is_self": False, "time": msg_time}
                await manager.broadcast(room_id, msg, sender_id=user_id)
                await websocket.send_json({**msg, "is_self": True})
                continue

            # СМЕНА ВИДЕО
            if action == "change_video":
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

            if action == "ad_pause":
                # Кто-то начал рекламу — ставим комнату на паузу
                async with async_session_maker() as db:
                    room = await db.get(models.Room, room_id)
                    if room:
                        room.is_playing = False
                        await db.commit()
                await manager.broadcast(room_id, {"action": "ad_pause"}, sender_id=user_id)
                continue

            if action == "ad_resume":
                async with async_session_maker() as db:
                    room = await db.get(models.Room, room_id)
                    if room:
                        # Если клиент прислал актуальное время — сохраняем его
                        if data.get("time") is not None:
                            room.current_time = data["time"]
                        room.is_playing = True
                        await db.commit()
                        time = room.current_time
                    else:
                        time = data.get("time", 0)
                # Рассылаем play всем, кроме отправителя
                await manager.broadcast(room_id, {
                    "action": "play",
                    "time": time
                }, sender_id=user_id)
                continue

            # PLAY, PAUSE, SEEK
            if action in ["play", "pause", "seek"]:
                async with async_session_maker() as db:
                    room = await db.get(models.Room, room_id)
                    if room:
                        if action == "play": room.is_playing = True
                        if action == "pause": room.is_playing = False
                        if data.get("time") is not None: room.current_time = data.get("time")
                        await db.commit()

                await manager.broadcast(room_id, data, sender_id=user_id)

    except WebSocketDisconnect:
        # Если сокет оборвался аварийно (без action: leave)
        if not left:
            left = True
            manager.remove_connection(room_id, user_id)

            leave_text = f"{username} покинул."
            async with async_session_maker() as db:
                sys_msg = models.Message(room_id=room_id, user_id=None, text=leave_text)
                db.add(sys_msg)
                await db.commit()
                await db.refresh(sys_msg)

                leave_msg = {
                    "action": "chat",
                    "user": "Система",
                    "text": leave_text,
                    "is_self": False,
                    "time": sys_msg.created_at.isoformat() + "Z" if sys_msg.created_at else None
                }

            await manager.broadcast(room_id, leave_msg, sender_id=user_id)
