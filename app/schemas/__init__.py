# app/schemas/__init__.py
"""Pydantic-схемы (контракты API)."""

from .auth import UserCreate
from .room import RoomResponse

__all__ = [
    "UserCreate",
    "RoomResponse",
]