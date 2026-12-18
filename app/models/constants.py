# app/models/constants.py
"""Общие константы для ORM-моделей."""

import datetime

# Длины строковых полей
USERNAME_MAX_LEN = 50
ROOM_ID_MAX_LEN = 50
ROOM_TITLE_MAX_LEN = 100
CONTROL_MODE_MAX_LEN = 10
ROLE_MAX_LEN = 20
TOKEN_MAX_LEN = 64

# Режимы управления плеером
CONTROL_MODE_ALL = "all"
CONTROL_MODE_HOST = "host"

# Роли участников
ROLE_HOST = "host"
ROLE_MEMBER = "member"


def utcnow() -> datetime.datetime:
    """Возвращает текущее UTC-время (naive).

    Returns:
        datetime.datetime: Текущее время в UTC без tzinfo.
    """
    return datetime.datetime.utcnow()