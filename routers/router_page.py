import random
import re
import secrets
from pathlib import Path
from fastapi import APIRouter, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

# Импортируем базу данных и модели
from database import async_session_maker
import models

import jwt
from auth import SECRET_KEY, ALGORITHM
from fastapi import Cookie
from typing import Optional

router = APIRouter()
BASE_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def validate_room_id(room_id: str) -> str:
    if not re.match(r"^[a-zA-Z0-9_-]{1,50}$", room_id):
        raise HTTPException(status_code=400, detail="Неверный ID комнаты. Используйте буквы, цифры, _ и -")
    return room_id


def extract_youtube_id(url: str) -> str:
    regExp = r"^.*(youtu.be\/|v\/|u\/\w\/|embed\/|watch\?v=|\&v=)([^#\&\?]*).*"
    match = re.match(regExp, url)
    if match and len(match.group(2)) == 11:
        return match.group(2)
    return None


def extract_vk_id(url: str) -> str:
    match = re.search(r"video(-?\d+)_(\d+)_?([a-f0-9]*)", url)
    if match:
        if match.group(3):
            return f"{match.group(1)}_{match.group(2)}_{match.group(3)}"
        return f"{match.group(1)}_{match.group(2)}"

    oid_match = re.search(r"oid=(-?\d+)", url)
    id_match = re.search(r"id=(\d+)", url)
    if oid_match and id_match:
        hash_match = re.search(r"hash=([a-f0-9]+)", url)
        if hash_match:
            return f"{oid_match.group(1)}_{id_match.group(1)}_{hash_match.group(1)}"
        return f"{oid_match.group(1)}_{id_match.group(1)}"

    return None


def extract_rutube_id(url: str) -> str:
    match = re.search(r"([a-f0-9]{32})", url)
    if match:
        return match.group(1)
    return None


@router.get("/", response_class=HTMLResponse)
async def home_page(request: Request):
    return templates.TemplateResponse("home.html", {"request": request})


@router.post("/create_chat")
async def create_chat(
        request: Request,
        username: str = Form(...),
        video_url: str = Form(...)
):
    room_id = secrets.token_urlsafe(8)
    user_id = str(random.randint(100, 100000))

    async with async_session_maker() as db:
        # 1. Распознаем платформу и ID видео
        video_id = extract_vk_id(video_url)
        platform = "vk"

        if not video_id:
            video_id = extract_rutube_id(video_url)
            platform = "rutube"

        if not video_id:
            video_id = extract_youtube_id(video_url)
            platform = "youtube"

        if not video_id:
            return templates.TemplateResponse("home.html", {
                "request": request,
                "error": "Не удалось распознать ссылку. Поддерживаются YouTube, VK Видео и Rutube."
            })

        # 2. Создаем комнату в БД
        new_room = models.Room(
            id=room_id,
            video_id=video_id,
            platform=platform
        )
        db.add(new_room)
        await db.commit()

    # 3. Редирект на GET-страницу комнаты
    return RedirectResponse(url=f"/room/{room_id}", status_code=303)


@router.post("/join_chat")
async def join_chat(
        request: Request,
        username: str = Form(...),
        room_id: str = Form(...)
):
    # Если вставили полную ссылку, вытаскиваем ID
    if "/room/" in room_id:
        room_id = room_id.split("/room/")[-1].strip("/")

    validate_room_id(room_id)

    # Проверяем комнату в БД
    async with async_session_maker() as db:
        result = await db.execute(select(models.Room).where(models.Room.id == room_id))
        existing_room = result.scalar_one_or_none()

        if not existing_room:
            return templates.TemplateResponse("home.html", {
                "request": request,
                "error": "Комната не найдена."
            })

    # Редирект на GET-страницу комнаты
    return RedirectResponse(url=f"/room/{room_id}", status_code=303)


@router.get("/room/{room_id}", response_class=HTMLResponse)
async def room_page(
    request: Request,
    room_id: str,
    access_token: Optional[str] = Cookie(None) # <--- Читаем куку
):
    # 1. ПРОВЕРКА АВТОРИЗАЦИИ
    if not access_token:
        return RedirectResponse(url="/?error=not_authorized", status_code=303)

    try:
        payload = jwt.decode(access_token, SECRET_KEY, algorithms=[ALGORITHM])
        username = payload.get("username", "Пользователь")
        user_id = payload.get("sub")
        if not user_id:
            raise Exception("No user id")
    except Exception:
        # Если токен протух или битый — на главную
        return RedirectResponse(url="/?error=invalid_token", status_code=303)

    # 2. ПРОВЕРКА КОМНАТЫ
    validate_room_id(room_id)
    async with async_session_maker() as db:
        result = await db.execute(select(models.Room).where(models.Room.id == room_id))
        existing_room = result.scalar_one_or_none()

        if not existing_room:
            return templates.TemplateResponse("home.html", {
                "request": request,
                "error": "Комната не найдена."
            })

        video_id = existing_room.video_id
        platform = existing_room.platform

    # 3. ОТДАЕМ СТРАНИЦУ (имя и id уже берем из токена!)
    return templates.TemplateResponse("index.html", {
        "request": request,
        "room_id": room_id,
        "username": username, # <--- Настоящее имя из токена
        "user_id": user_id,   # <--- Настоящий ID из токена
        "initial_video_id": video_id,
        "platform": platform
    })