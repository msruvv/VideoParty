# routers/router_page.py
import re
import secrets
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse
from typing import Tuple

from fastapi import APIRouter, Cookie, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from auth import SECRET_KEY, ALGORITHM, get_optional_user
from database import async_session_maker
import models
import jwt
from jwt.exceptions import InvalidTokenError

router = APIRouter()
BASE_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


# ============================================================
# ВАЛИДАЦИЯ
# ============================================================

def validate_room_id(room_id: str) -> str:
    if not re.match(r"^[a-zA-Z0-9_-]{1,50}$", room_id):
        raise HTTPException(
            status_code=400,
            detail="Неверный ID комнаты. Используйте буквы, цифры, _ и -",
        )
    return room_id


def _host(url: str) -> str:
    """Возвращает lowercase hostname без www. и m. префиксов."""
    host = (urlparse(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


# ============================================================
# ЭКСТРАКТОРЫ ID (со строгой проверкой hostname)
# ============================================================

_YT_HOSTS = {"youtube.com", "youtu.be", "m.youtube.com", "music.youtube.com"}
_VK_HOSTS = {
    "vk.com", "vk.ru", "m.vk.com", "m.vk.ru", "video.vk.com",
    "vkvideo.ru", "www.vkvideo.ru", "vkvideo.com", "www.vkvideo.com",
}
_RUTUBE_HOSTS = {"rutube.ru", "m.rutube.ru"}


def extract_youtube_id(url: str) -> Optional[str]:
    if _host(url) not in _YT_HOSTS:
        return None
    # youtu.be/<id>  |  /watch?v=<id>  |  /embed/<id>  |  /v/<id>  |  /u/.../<id>
    patterns = (
        r"(?:youtu\.be/)([A-Za-z0-9_-]{11})",
        r"[?&]v=([A-Za-z0-9_-]{11})",
        r"(?:embed|v|e)/([A-Za-z0-9_-]{11})",
    )
    for pat in patterns:
        m = re.search(pat, url)
        if m:
            return m.group(1)
    return None


def extract_vk_id(url: str) -> Optional[str]:
    if _host(url) not in _VK_HOSTS:
        return None

    # video-12345_67890[_abcdef]
    m = re.search(r"video(-?\d+)_(\d+)(?:_([a-f0-9]+))?", url)
    if m:
        oid, vid, h = m.group(1), m.group(2), m.group(3)
        return f"{oid}_{vid}_{h}" if h else f"{oid}_{vid}"

    # oid=...&id=...[&hash=...]
    oid_m = re.search(r"[?&]oid=(-?\d+)", url)
    id_m = re.search(r"[?&]id=(\d+)", url)
    if oid_m and id_m:
        h_m = re.search(r"[?&]hash=([a-f0-9]+)", url)
        base = f"{oid_m.group(1)}_{id_m.group(1)}"
        return f"{base}_{h_m.group(1)}" if h_m else base

    return None


def extract_rutube_id(url: str) -> Optional[str]:
    if _host(url) not in _RUTUBE_HOSTS:
        return None
    m = re.search(r"([a-f0-9]{32})", url)
    return m.group(1) if m else None


def _parse_video_url(url: str) -> Tuple[Optional[str], Optional[str]]:
    """Возвращает (video_id, platform) или (None, None)."""
    for extractor, platform in (
        (extract_vk_id, "vk"),
        (extract_rutube_id, "rutube"),
        (extract_youtube_id, "youtube"),
    ):
        vid = extractor(url)
        if vid:
            return vid, platform
    return None, None


# ============================================================
# ХЕЛПЕР: аутентификация для страниц (редирект, не 401)
# ============================================================

def _get_user_from_cookie(access_token: Optional[str]) -> Optional[dict]:
    """
    Возвращает {'user_id': int, 'username': str} или None.
    Не ходит в БД — только проверяет подпись и срок.
    Используется только для рендера страницы; для операций с БД — Depends(get_optional_user).
    """
    if not access_token:
        return None
    try:
        payload = jwt.decode(access_token, SECRET_KEY, algorithms=[ALGORITHM])
    except InvalidTokenError:
        return None
    if payload.get("type") != "access":
        return None
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        return None
    return {"user_id": user_id, "username": payload.get("username", "Пользователь")}


# ============================================================
# РОУТЫ
# ============================================================

@router.get("/", response_class=HTMLResponse)
async def home_page(request: Request):
    return templates.TemplateResponse("home.html", {"request": request})


@router.post("/create_chat")
async def create_chat(
        request: Request,
        video_url: str = Form(...),
        room_title: str = Form(""),
        current_user: Optional[models.User] = Depends(get_optional_user),
):
    if current_user is None:
        return RedirectResponse(url="/?error=not_authorized", status_code=303)

    # 1. Парсинг видео
    video_id, platform = _parse_video_url(video_url)
    if not video_id:
        return templates.TemplateResponse("home.html", {
            "request": request,
            "error": "Не удалось распознать ссылку. Поддерживаются YouTube, VK Видео и Rutube.",
        })

    title = room_title.strip()[:100] or None

    # 2. Создание с retry на коллизию room_id
    for _ in range(3):
        room_id = secrets.token_urlsafe(8)
        try:
            async with async_session_maker() as db:
                db.add(models.Room(
                    id=room_id,
                    video_id=video_id,
                    platform=platform,
                    title=title,
                    owner_id=current_user.id,
                ))
                await db.flush()  # INSERT room гарантированно выполнен
                db.add(models.RoomMember(
                    room_id=room_id,
                    user_id=current_user.id,
                    role="host",
                ))
                await db.commit()
            break
        except IntegrityError:
            # крайне маловероятно, но возможно при одновременном создании
            continue
    else:
        raise HTTPException(status_code=500, detail="Не удалось создать комнату")

    return RedirectResponse(url=f"/room/{room_id}", status_code=303)


@router.post("/join_chat")
async def join_chat(
        request: Request,
        room_id: str = Form(...),
        current_user: Optional[models.User] = Depends(get_optional_user),
):
    if current_user is None:
        return RedirectResponse(url="/?error=not_authorized", status_code=303)

    # поддерживаем вставку полной ссылки
    if "/room/" in room_id:
        room_id = room_id.split("/room/")[-1].strip("/")

    validate_room_id(room_id)

    async with async_session_maker() as db:
        result = await db.execute(select(models.Room).where(models.Room.id == room_id))
        existing_room = result.scalar_one_or_none()

        if not existing_room:
            return templates.TemplateResponse("home.html", {
                "request": request,
                "error": "Комната не найдена.",
            })

        # upsert участника: если он ещё не в комнате — добавим как member
        member_result = await db.execute(
            select(models.RoomMember).where(
                models.RoomMember.room_id == room_id,
                models.RoomMember.user_id == current_user.id,
            )
        )
        if member_result.scalar_one_or_none() is None:
            role = "host" if (
                existing_room.owner_id is not None
                and existing_room.owner_id == current_user.id
            ) else "member"
            db.add(models.RoomMember(
                room_id=room_id,
                user_id=current_user.id,
                role=role,
            ))
            await db.commit()

    return RedirectResponse(url=f"/room/{room_id}", status_code=303)


@router.get("/room/{room_id}", response_class=HTMLResponse)
async def room_page(
        request: Request,
        room_id: str,
        access_token: Optional[str] = Cookie(None),
):
    # 1. Аутентификация (без похода в БД — только подпись/срок)
    user = _get_user_from_cookie(access_token)
    if user is None:
        return RedirectResponse(url="/?error=not_authorized", status_code=303)

    # 2. Валидация id
    validate_room_id(room_id)

    # 3. Загрузка комнаты
    async with async_session_maker() as db:
        result = await db.execute(select(models.Room).where(models.Room.id == room_id))
        existing_room = result.scalar_one_or_none()

        if not existing_room:
            return templates.TemplateResponse("home.html", {
                "request": request,
                "error": "Комната не найдена.",
            })

        # 4. Определяем роль пользователя в комнате
        member_result = await db.execute(
            select(models.RoomMember).where(
                models.RoomMember.room_id == room_id,
                models.RoomMember.user_id == user["user_id"],
            )
        )
        member = member_result.scalar_one_or_none()

        if member is None:
            # заходим впервые через прямую ссылку — регистрируем участие
            role = "host" if (
                existing_room.owner_id is not None
                and existing_room.owner_id == user["user_id"]
            ) else "member"
            member = models.RoomMember(
                room_id=room_id,
                user_id=user["user_id"],
                role=role,
            )
            db.add(member)
            await db.commit()
        else:
            role = member.role
            # нормализация: владелец всегда должен быть host
            if (
                existing_room.owner_id is not None
                and existing_room.owner_id == user["user_id"]
                and role != "host"
            ):
                member.role = "host"
                role = "host"
                await db.commit()

        video_id = existing_room.video_id
        platform = existing_room.platform
        room_title = existing_room.title

    return templates.TemplateResponse("index.html", {
        "request": request,
        "room_id": room_id,
        "room_title": room_title,
        "username": user["username"],
        "user_id": user["user_id"],
        "role": role,
        "initial_video_id": video_id,
        "platform": platform,
    })
