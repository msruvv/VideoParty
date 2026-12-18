# app/services/room_manager.py
"""Менеджер активных WebSocket-подключений по комнатам."""

import logging
from typing import Dict, Optional

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class RoomManager:
    """Хранит активные WebSocket-подключения по комнатам.

    Attributes:
        connections: Словарь ``room_id -> {user_id: WebSocket}``.
    """

    def __init__(self) -> None:
        """Инициализирует пустой реестр подключений."""
        self.connections: Dict[str, Dict[str, WebSocket]] = {}

    def add_connection(self, room_id: str, user_id: str, ws: WebSocket) -> None:
        """Регистрирует подключение пользователя в комнате.

        Args:
            room_id: Идентификатор комнаты.
            user_id: ID пользователя.
            ws: WebSocket-соединение.
        """
        self.connections.setdefault(room_id, {})[user_id] = ws
        logger.info("WS подключён: room=%s, user=%s", room_id, user_id)

    def remove_connection(self, room_id: str, user_id: str) -> None:
        """Удаляет подключение; чистит пустую комнату.

        Args:
            room_id: Идентификатор комнаты.
            user_id: ID пользователя (строка).
        """
        room_conns = self.connections.get(room_id)
        if room_conns and user_id in room_conns:
            del room_conns[user_id]
            if not room_conns:
                del self.connections[room_id]
        logger.info("WS отключён: room=%s, user=%s", room_id, user_id)

    async def broadcast(
        self,
        room_id: str,
        message: dict,
        sender_id: Optional[str] = None,
    ) -> None:
        """Рассылает сообщение всем участникам комнаты, кроме отправителя.

        Args:
            room_id: Идентификатор комнаты.
            message: JSON-сериализуемое сообщение.
            sender_id: ID отправителя (исключается из рассылки).
        """
        for uid, conn in list(self.connections.get(room_id, {}).items()):
            if uid == sender_id:
                continue
            try:
                await conn.send_json(message)
            except Exception:
                pass


manager = RoomManager()