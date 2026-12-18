# app/routers/pages.py
"""HTML-роутер."""

import logging
import os
import re
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Cookie, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from app import models
from app.core.database import async_session_maker
from app.core.security import ROOM_ACCESS_EXPIRE_HOURS, get_password_hash
from app.dependencies import get_optional_user
from app.services.auth_service import get_user_from_cookie, password_matches
from app.services.room_service import (
    check_room_access,
    create_unique_room,
    issue_room_access,
    upsert_member,
)
from app.services.video_url_parser import parse_video_url

logger = logging.getLogger(__name__)

router = APIRouter()

BASE_DIR = Path(__file__).resolve().parent.parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

COOKIE_SECURE = bool(os.getenv("RENDER"))

# Ограничения
ROOM_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,50}$")
ROOM_TITLE_MAX_LEN = 100
VALID_CONTROL_MODES = ("host", "all")


# --- Валидация ---

def validate_room_id(room_id: str) -> str:
    """Проверяет корректность ID комнаты.

    Args:
        room_id: Идентификатор комнаты.

    Returns:
        str: Тот же ID, если он валиден.

    Raises:
        HTTPException: 400, если формат ID недопустим.
    """
    if not ROOM_ID_PATTERN.match(room_id):
        raise HTTPException(
            status_code=400,
            detail="Неверный ID комнаты. Используйте буквы, цифры, _ и -",
        )
    return room_id


# --- Cookie helpers ---

def _room_cookie_name(room_id: str) -> str:
    """Возвращает имя cookie для доступа к комнате.

    Args:
        room_id: Идентификатор комнаты.

    Returns:
        str: Имя cookie вида ``room_access_<room_id>``.
    """
    return f"room_access_{room_id}"


def _set_room_cookie(response, room_id: str, token: str) -> None:
    """Устанавливает room-access cookie.

    Args:
        response: Объект ответа.
        room_id: Идентификатор комнаты.
        token: Значение токена доступа.
    """
    response.set_cookie(
        key=_room_cookie_name(room_id),
        value=token,
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
        max_age=60 * 60 * ROOM_ACCESS_EXPIRE_HOURS,
        path="/",
    )


def _clear_room_cookie(response, room_id: str) -> None:
    """Удаляет room-access cookie.

    Args:
        response: Объект ответа.
        room_id: Идентификатор комнаты.
    """
    response.delete_cookie(
        key=_room_cookie_name(room_id),
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
        path="/",
    )


# --- Загрузка комнаты для страницы ---

async def _load_room_for_page(
    request: Request,
    room_id: str,
    user: dict,
    room_token: Optional[str],
):
    """Загружает данные комнаты и проверяет доступ для рендера страницы.

    Args:
        request: HTTP-запрос.
        room_id: Идентификатор комнаты.
        user: Словарь ``{"user_id", "username"}``.
        room_token: Значение room-токена из cookie.

    Returns:
        dict | RedirectResponse | HTMLResponse:
        Данные комнаты либо готовый ответ (редирект/страница пароля).
    """
    async with async_session_maker() as db:
        result = await db.execute(select(models.Room).where(models.Room.id == room_id))
        existing_room = result.scalar_one_or_none()

        if not existing_room:
            return templates.TemplateResponse("home.html", {
                "request": request,
                "error": "Комната не найдена.",
            })

        owner_id = existing_room.owner_id
        is_private = existing_room.is_private

        if is_private:
            is_owner = (owner_id is not None and owner_id == user["user_id"])
            has_access = is_owner or await check_room_access(
                room_id, user["user_id"], room_token
            )
            if not has_access:
                return templates.TemplateResponse("room_password.html", {
                    "request": request,
                    "room_id": room_id,
                    "room_title": existing_room.title,
                    "error": None,
                })

        member_result = await db.execute(
            select(models.RoomMember).where(
                models.RoomMember.room_id == room_id,
                models.RoomMember.user_id == user["user_id"],
            )
        )
        member = member_result.scalar_one_or_none()

        if member is None:
            role = "host" if (owner_id == user["user_id"]) else "member"
            db.add(models.RoomMember(
                room_id=room_id,
                user_id=user["user_id"],
                role=role,
            ))
            await db.commit()
        else:
            role = member.role
            if owner_id == user["user_id"] and role != "host":
                member.role = "host"
                role = "host"
                await db.commit()

        return {
            "video_id": existing_room.video_id,
            "platform": existing_room.platform,
            "room_title": existing_room.title,
            "is_private": is_private,
            "control_mode": existing_room.control_mode,
            "role": role,
        }


# --- Роуты ---

@router.get("/", response_class=HTMLResponse)
async def home_page(request: Request):
    """Отдаёт главную HTML-страницу.

    Args:
        request: HTTP-запрос.

    Returns:
        HTMLResponse: Отрендеренный шаблон ``home.html``.
    """
    return templates.TemplateResponse("home.html", {"request": request})


@router.post("/create_chat")
async def create_chat(
    request: Request,
    video_url: str = Form(...),
    room_title: str = Form(""),
    room_password: str = Form(""),
    control_mode: str = Form("all"),
    current_user: Optional[models.User] = Depends(get_optional_user),
):
    """Создаёт новую комнату и перенаправляет в неё владельца.

    Args:
        request: HTTP-запрос.
        video_url: Ссылка на видео.
        room_title: Название комнаты (опционально).
        room_password: Пароль комнаты (опционально).
        control_mode: Режим управления плеером.
        current_user: Текущий пользователь или ``None``.

    Returns:
        RedirectResponse | HTMLResponse: Редирект в комнату или
        страница с ошибкой.
    """
    if current_user is None:
        return RedirectResponse(url="/?error=not_authorized", status_code=303)

    video_id, platform = parse_video_url(video_url)
    if not video_id:
        return templates.TemplateResponse("home.html", {
            "request": request,
            "error": "Не удалось распознать ссылку. "
                     "Поддерживаются YouTube, VK Видео и Rutube.",
        })

    title = room_title.strip()[:ROOM_TITLE_MAX_LEN] or None
    is_private = bool(room_password.strip())
    password_hash = get_password_hash(room_password.strip()) if is_private else None
    if control_mode not in VALID_CONTROL_MODES:
        control_mode = "all"

    room_id = await create_unique_room(
        video_id=video_id,
        platform=platform,
        title=title,
        owner_id=current_user.id,
        is_private=is_private,
        password_hash=password_hash,
        control_mode=control_mode,
    )

    logger.info("Комната создана: %s (owner=%s)", room_id, current_user.username)
    redirect = RedirectResponse(url=f"/room/{room_id}", status_code=303)
    if is_private:
        token = await issue_room_access(room_id, current_user.id)
        _set_room_cookie(redirect, room_id, token)
    return redirect


@router.post("/join_chat")
async def join_chat(
    request: Request,
    room_id: str = Form(...),
    room_password: str = Form(""),
    current_user: Optional[models.User] = Depends(get_optional_user),
):
    """Присоединяет пользователя к существующей комнате.

    Args:
        request: HTTP-запрос.
        room_id: ID комнаты или ссылка на неё.
        room_password: Пароль комнаты (для приватных).
        current_user: Текущий пользователь или ``None``.

    Returns:
        RedirectResponse | HTMLResponse: Редирект в комнату или
        страница с ошибкой.
    """
    if current_user is None:
        return RedirectResponse(url="/?error=not_authorized", status_code=303)

    if "/room/" in room_id:
        room_id = room_id.split("/room/")[-1].strip("/")

    validate_room_id(room_id)

    is_private = False
    owner_id: Optional[int] = None

    async with async_session_maker() as db:
        result = await db.execute(select(models.Room).where(models.Room.id == room_id))
        existing_room = result.scalar_one_or_none()

        if not existing_room:
            return templates.TemplateResponse("home.html", {
                "request": request,
                "error": "Комната не найдена.",
            })

        is_private = existing_room.is_private
        owner_id = existing_room.owner_id

        if is_private and not password_matches(room_password, existing_room.password_hash):
            return templates.TemplateResponse("home.html", {
                "request": request,
                "error": "Неверный пароль комнаты.",
            })

    await upsert_member(room_id, current_user.id, owner_id)
    logger.info("Присоединение к комнате: %s (user=%s)", room_id, current_user.username)

    redirect = RedirectResponse(url=f"/room/{room_id}", status_code=303)
    if is_private:
        token = await issue_room_access(room_id, current_user.id)
        _set_room_cookie(redirect, room_id, token)
    return redirect


@router.post("/room/{room_id}/unlock")
async def unlock_room(
    request: Request,
    room_id: str,
    room_password: str = Form(""),
    current_user: Optional[models.User] = Depends(get_optional_user),
):
    """Проверяет пароль приватной комнаты и выдаёт доступ.

    Args:
        request: HTTP-запрос.
        room_id: Идентификатор комнаты.
        room_password: Пароль комнаты.
        current_user: Текущий пользователь или ``None``.

    Returns:
        RedirectResponse | HTMLResponse: Редирект в комнату или
        страница ввода пароля.
    """
    if current_user is None:
        return RedirectResponse(url="/?error=not_authorized", status_code=303)

    validate_room_id(room_id)

    room_title: Optional[str] = None
    is_private = False
    owner_id: Optional[int] = None

    async with async_session_maker() as db:
        result = await db.execute(select(models.Room).where(models.Room.id == room_id))
        room = result.scalar_one_or_none()

        if not room:
            return templates.TemplateResponse("home.html", {
                "request": request,
                "error": "Комната не найдена.",
            })

        room_title = room.title
        is_private = room.is_private
        owner_id = room.owner_id

        if not is_private:
            return RedirectResponse(url=f"/room/{room_id}", status_code=303)

        if not password_matches(room_password, room.password_hash):
            return templates.TemplateResponse("room_password.html", {
                "request": request,
                "room_id": room_id,
                "room_title": room_title,
                "error": "Неверный пароль комнаты.",
            }, status_code=401)

    await upsert_member(room_id, current_user.id, owner_id)

    token = await issue_room_access(room_id, current_user.id)
    redirect = RedirectResponse(url=f"/room/{room_id}", status_code=303)
    _set_room_cookie(redirect, room_id, token)
    return redirect


@router.get("/room/{room_id}", response_class=HTMLResponse)
async def room_page(
    request: Request,
    room_id: str,
    access_token: Optional[str] = Cookie(None),
):
    """Отдаёт страницу комнаты с проверкой доступа.

    Args:
        request: HTTP-запрос.
        room_id: Идентификатор комнаты.
        access_token: Access-токен из cookie.

    Returns:
        HTMLResponse | RedirectResponse: Страница комнаты,
        редирект на авторизацию или страница ввода пароля.
    """
    user = get_user_from_cookie(access_token)
    if user is None:
        return RedirectResponse(url="/?error=not_authorized", status_code=303)

    validate_room_id(room_id)

    room_token = request.cookies.get(_room_cookie_name(room_id))

    room_data = await _load_room_for_page(
        request=request,
        room_id=room_id,
        user=user,
        room_token=room_token,
    )
    if isinstance(room_data, (RedirectResponse, HTMLResponse)):
        return room_data

    return templates.TemplateResponse("index.html", {
        "request": request,
        "room_id": room_id,
        "room_title": room_data["room_title"],
        "username": user["username"],
        "user_id": user["user_id"],
        "role": room_data["role"],
        "initial_video_id": room_data["video_id"],
        "platform": room_data["platform"],
        "is_private": room_data["is_private"],
        "control_mode": room_data["control_mode"],
    })